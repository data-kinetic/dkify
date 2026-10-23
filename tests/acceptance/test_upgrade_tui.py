"""Bounded real-terminal tests with synthetic assessment and a harmless exec boundary."""
from __future__ import annotations

import errno
import json
import os
import select
import signal
import struct
import subprocess
import sys
import time
from pathlib import Path

import pytest

pty = pytest.importorskip('pty')
termios = pytest.importorskip('termios')
fcntl = pytest.importorskip('fcntl')

# Only assessment and the mutation boundary are synthetic. Dispatch, both terminal
# adapters, common operation review/consent and actual terminal modes remain real.
DRIVER = r'''
import json, os, signal, sys, termios
# Model a fresh shell command even when the pytest worker inherited ignored signals.
# Production deliberately preserves ignored dispositions; this driver tests normal delivery.
for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
    signal.signal(sig, signal.default_int_handler if sig == signal.SIGINT else signal.SIG_DFL)
if os.environ.get('TERM') == 'missing-curses':
    sys.modules['curses'] = None
from pathlib import Path
from dkify import cli, emit, upgrade as u
def attrs(fd):
    value = termios.tcgetattr(fd)
    # macOS sets this transient kernel retype flag on raw-to-canonical transition,
    # even after tcsetattr(original); every persistent flag and control char must match.
    value[3] &= ~getattr(termios, 'PENDIN', 0)
    return value
initial = attrs(0) if sys.stdin.isatty() else None
source = {'version': '9.0', 'commit': 'a' * 40, 'repository': 'synthetic'}
receipt = {'source': source}
u.discover = lambda ref: (receipt, receipt)
u.update_available = lambda *args: False

def build(current, target, selected, *args, **kwargs):
    rows = [dict(root='/synthetic/' + name, registered=True, reachable=True,
        common_dir='/synthetic/git', format='modern-toml', worktree='main') for name in ('one', 'two')]
    rows.append(dict(rows[0], root='/synthetic/offline', reachable=False))
    digest = 'sha256:' + str(len(selected)) * 64
    plan = dict(current=current, target=target, projects=rows, selected_roots=selected,
        excluded_roots=[dict(root=r['root'], reason='Not selected') for r in rows if r['root'] not in selected],
        shared_impact={'unknown_consumers': True}, required_consents=['shared-activation'],
        actions=[dict(id='runtime', kind='install', scope='runtime', root=None, path=None,
            ownership='installed-receipt', before={}, after={}, backup_required=True,
            validation_ids=['doctor'], reason='SECRET-CONTENT-DO-NOT-RENDER')], findings=[], action_digest=digest)
    with open('selections.jsonl', 'a') as stream:
        stream.write(json.dumps(selected) + '\n')
    return plan
u.build_plan = build

def boundary(args):
    assert attrs(0) == initial, 'terminal not restored before common consent'
    print('RESTORED-BEFORE-CONSENT', flush=True)
    plan = json.loads(Path(args.apply).read_text())
    if not u.consent(u.operation_review(plan, 'apply'), args.yes):
        print('CANCELLED-CONSENT', flush=True)
        return 0
    assert attrs(0) == initial, 'terminal not restored before exec'
    # This deliberately replaces the process; a Python finally cannot rescue raw modes.
    code = "import json; print('SAFE-EXEC ' + json.dumps(" + repr(plan['selected_roots']) + "))"
    os.execve(sys.executable, [sys.executable, '-c', code], dict(os.environ))
u.mutate = boundary
raise SystemExit(cli.main(sys.argv[1:]))
'''


class Terminal:
    def __init__(self, tmp, env, args=(), term='xterm', stdin_tty=True, stdout_tty=True):
        self.master, self.slave = pty.openpty()
        self.original = termios.tcgetattr(self.slave)
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack('HHHH', 30, 140, 0, 0))
        self.output = b''
        self.proc = subprocess.Popen([sys.executable, '-c', DRIVER, *args], cwd=tmp,
            env=env | {'TERM': term, 'DKIFY_NO_EVENTS': '1'},
            stdin=self.slave if stdin_tty else subprocess.DEVNULL,
            stdout=self.slave if stdout_tty else subprocess.PIPE, stderr=self.slave,
            start_new_session=True)

    def until(self, marker, timeout=8):
        deadline = time.monotonic() + timeout
        while marker.encode() not in self.output:
            remaining = deadline - time.monotonic()
            assert remaining > 0, self.output.decode(errors='replace')
            if select.select([self.master], [], [], remaining)[0]:
                try:
                    data = os.read(self.master, 65536)
                except OSError as exc:
                    if exc.errno != errno.EIO:
                        raise
                    data = b''
                assert data, self.output.decode(errors='replace')
                self.output += data

    def send(self, data):
        os.write(self.master, data.encode())

    def finish(self, code=0):
        assert self.proc.wait(timeout=8) == code, self.output.decode(errors='replace')
        actual = termios.tcgetattr(self.slave)
        actual[3] &= ~getattr(termios, 'PENDIN', 0)
        assert actual == self.original

    def close(self):
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=5)
        if self.proc.stdout:
            self.proc.stdout.close()
        os.close(self.master)
        os.close(self.slave)


@pytest.fixture
def terminal(tmp_path, dk):
    sessions = []

    def start(*args, **kwargs):
        session = Terminal(tmp_path, dk.env, args, **kwargs)
        sessions.append(session)
        return session

    yield start
    for session in sessions:
        session.close()


def selections(tmp_path):
    return [json.loads(line) for line in (tmp_path / 'selections.jsonl').read_text().splitlines()]


@pytest.mark.parametrize('term', ['xterm', 'dumb', 'nonexistent-dkify-terminal', 'missing-curses'])
def test_select_review_back_replan_and_exec_after_restoration(terminal, tmp_path, term):
    t = terminal('upgrade', term=term)
    t.until('cancel')
    assert selections(tmp_path) == [[]]
    if term == 'xterm':
        t.send(' i')
        t.until('operation')
        t.send('j' * 100)
        t.until('Unresolved findings:')
        t.send('bri\n')
    else:
        t.send('1\ni\nb\nr\ni\ny\n')
    assert b'SECRET-CONTENT-DO-NOT-RENDER' not in t.output
    t.until('RESTORED-BEFORE-CONSENT')
    t.until('Type yes:')
    t.send('yes\n')
    t.until('SAFE-EXEC ["/synthetic/one"]')
    t.finish()
    assert selections(tmp_path) == [[], ['/synthetic/one'], ['/synthetic/one']]


@pytest.mark.parametrize('term', ['xterm', 'dumb'])
def test_all_eligible_resize_inspection_and_cancel(terminal, tmp_path, term):
    t = terminal('upgrade', term=term)
    t.until('cancel')
    t.send('a' if term == 'xterm' else 'a\n')
    t.until('2222222222')
    fcntl.ioctl(t.slave, termios.TIOCSWINSZ, struct.pack('HHHH', 8, 40, 0, 0))
    os.kill(t.proc.pid, signal.SIGWINCH)
    t.send('ijkbq' if term == 'xterm' else 'i\nb\nq\n')
    t.until('cancelled before mutation')
    t.finish()
    assert selections(tmp_path)[-1] == ['/synthetic/one', '/synthetic/two']
    assert not (tmp_path / 'dkhome/upgrades').exists()


@pytest.mark.parametrize('term', ['xterm', 'dumb'])
@pytest.mark.parametrize('sig', [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
def test_signal_restores_terminal(terminal, term, sig):
    t = terminal('upgrade', term=term)
    t.until('cancel')
    os.kill(t.proc.pid, sig)
    t.until('interrupted')
    t.finish(128 + sig)


@pytest.mark.parametrize('answer', ['no\n', 'q\n', '\x04'])
def test_final_consent_refusal_or_eof_is_cancel(terminal, answer):
    t = terminal('upgrade', term='dumb')
    t.until('cancel')
    t.send('i\ny\n')
    t.until('Type yes:')
    t.send(answer)
    t.until('CANCELLED-CONSENT')
    t.finish()


@pytest.mark.parametrize('term', ['xterm', 'dumb'])
@pytest.mark.parametrize('sig', [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
def test_signal_during_common_consent_keeps_signal_status(terminal, term, sig):
    t = terminal('upgrade', term=term)
    t.until('cancel')
    t.send('i\n' if term == 'xterm' else 'i\ny\n')
    t.until('Type yes:')
    os.kill(t.proc.pid, sig)
    t.until('interrupted')
    t.finish(128 + sig)


@pytest.mark.parametrize('term', ['xterm', 'dumb'])
def test_eof_before_selection_cancels(terminal, term):
    t = terminal('upgrade', term=term)
    t.until('cancel')
    t.send('\x04')
    t.until('cancelled before mutation')
    t.finish()


@pytest.mark.parametrize('args,stdin_tty,stdout_tty', [
    (('upgrade', '--check'), True, True),
    (('--json', 'upgrade'), True, True),
    (('upgrade',), False, True),
    (('upgrade',), True, False),
])
def test_noninteractive_and_explicit_check_never_select_or_read(terminal, tmp_path, args, stdin_tty, stdout_tty):
    t = terminal(*args, stdin_tty=stdin_tty, stdout_tty=stdout_tty)
    t.finish()
    assert not (tmp_path / 'selections.jsonl').exists()
    if not stdout_tty:
        assert b'upgrade: current' in t.proc.stdout.read()


@pytest.mark.parametrize('term', ['xterm', 'dumb'])
def test_toggle_off_then_move_to_second_project(terminal, tmp_path, term):
    t = terminal('upgrade', term=term)
    t.until('cancel')
    t.send('  j q' if term == 'xterm' else '1\n1\n2\nq\n')
    t.until('cancelled before mutation')
    t.finish()
    assert selections(tmp_path) == [[], ['/synthetic/one'], [], ['/synthetic/two']]
