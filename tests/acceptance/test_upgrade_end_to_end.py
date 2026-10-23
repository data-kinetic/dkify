"""Real installed CLI + local upstream + bounded PTY; no substituted upgrade engine.

Semantic skill execution is independently recorded in T017/T018 forward reviews;
this suite proves rendering, handoff and source preservation, not an LLM audit.
"""
from __future__ import annotations

import errno
import hashlib
import json
import os
import select
import signal
import struct
import sys
import subprocess
import time
from pathlib import Path

import pytest

from conftest import git, snapshot
from dkify import render, upgrade_bootstrap as bootstrap
from test_upgrade_cli import actual_cli, upstream, read  # noqa: F401

pty = pytest.importorskip('pty')
termios = pytest.importorskip('termios')
fcntl = pytest.importorskip('fcntl')


class InstalledTerminal:
    """Drain output while waiting, bound every interaction, always reap the child."""

    def __init__(self, dk, args, term):
        self.master, self.slave = pty.openpty()
        self.original = self.attributes()
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack('HHHH', 35, 160, 0, 0))
        self.output = b''
        self.offset = 0
        # Keep a terminal owner alive after the CLI exits: Darwin can revoke the
        # slave on session-leader exit, before the parent can inspect attributes.
        supervisor = ('import subprocess,sys; code=subprocess.call(sys.argv[1:]); '
                      'print("CLI-EXIT " + str(code), flush=True); input(); sys.exit(code)')
        self.proc = subprocess.Popen(
            [sys.executable, '-B', '-c', supervisor,
             str(Path(dk.env['UV_TOOL_BIN_DIR']) / 'dkify'), *args],
            cwd=dk.user_home, env=dk.env | {'TERM': term},
            stdin=self.slave, stdout=self.slave, stderr=self.slave, start_new_session=True)

    def attributes(self):
        attrs = termios.tcgetattr(self.slave)
        attrs[3] &= ~getattr(termios, 'PENDIN', 0)  # Darwin transient retype flag
        return attrs

    def drain(self, timeout):
        if select.select([self.master], [], [], timeout)[0]:
            try:
                self.output += os.read(self.master, 65536)
            except OSError as exc:
                if exc.errno != errno.EIO:
                    raise

    def until(self, marker, timeout=40):
        deadline = time.monotonic() + timeout
        while marker.encode() not in self.output[self.offset:]:
            assert time.monotonic() < deadline, self.output.decode(errors='replace')
            self.drain(min(0.1, max(0, deadline - time.monotonic())))
            assert self.proc.poll() is None or marker.encode() in self.output[self.offset:], self.output.decode(errors='replace')
        self.offset = self.output.index(marker.encode(), self.offset) + len(marker.encode())

    def send(self, value):
        os.write(self.master, value.encode())

    def consent(self, operation, answer='yes'):
        self.until(operation.capitalize() + ' this exact shared-machine scope? Type yes:')
        assert self.attributes() == self.original  # restored BEFORE real exec handoff
        self.send(answer + '\n')

    def finish(self, expected):
        self.until('CLI-EXIT ', timeout=180)
        self.until(str(expected), timeout=2)
        assert self.attributes() == self.original
        self.send('\n')
        assert self.proc.wait(timeout=10) == expected, self.output.decode(errors='replace')
        return self.output.decode(errors='replace').split('CLI-EXIT ')[0]

    def close(self):
        if self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGKILL)
            self.proc.wait(timeout=10)
        os.close(self.master)
        os.close(self.slave)


@pytest.fixture
def terminal(dk):
    sessions = []

    def start(*args, term='dumb'):
        session = InstalledTerminal(dk, args, term)
        sessions.append(session)
        return session

    yield start
    for session in sessions:
        session.close()


def result(completed, code):
    assert completed.returncode == code, completed.stdout + completed.stderr
    return json.loads(completed.stdout.splitlines()[-1])


def preserved_files(root):
    """Include ops, memory, user files, permissions and Git index/HEAD explicitly."""
    names = ['.dk/config.toml', '.dk/config.local.toml', '.dk/memory/principles.md', '.dk/memory/decisions.md',
             '.dk/runs/ops/connection.json', '.dk/user-private', 'unrelated-dirty.txt',
             '.git/HEAD', '.git/index']
    return {name: ((root / name).read_bytes(), (root / name).stat().st_mode)
            for name in names if (root / name).is_file()}


def file_image(path):
    return path.read_bytes(), path.stat().st_mode & 0o7777


def shared_image(home):
    share, shim = home / 'share', home / 'bin/dkify'
    return (snapshot(share, skip=()) if share.exists() else None,
            file_image(shim) if shim.exists() else None)


def assert_preview_machine_writes(before, after, home, commit):
    # No blanket cache exclusion: every changed path must be a new artifact in
    # the explicitly requested immutable-target cache; existing bytes stay exact.
    assert all(after.get(name) == value for name, value in before.items())
    added = set(after) - set(before)
    assert added and all(name == 'cache/' or name.startswith('cache/upgrade/') for name in added)
    index = home / 'cache/upgrade' / (commit + '.json')
    assert index.is_file() and index.stat().st_mode & 0o777 == 0o600
    cached = read(index)
    assert Path(cached['environment']).is_relative_to(home / 'cache/upgrade')
    assert cached['source']['commit'] == commit


def assert_agents_exterior(roots, selected):
    for root in roots.values():
        if str(root) in selected:
            text = (root / 'AGENTS.md').read_text()
            assert text.startswith('User-owned preface.\n')
            assert text.endswith('User-owned tail.\n')


def assert_action_accounting(plan, outcome, journal):
    reviewed = {a['id']: a for a in plan['actions']}
    assert len(reviewed) == len(plan['actions'])
    records = {a['action_id']: a for a in outcome['actions']}
    assert len(records) == len(outcome['actions'])
    assert all(a['state'] in ('applied', 'verified') for a in records.values())
    publication = read(journal / 'publication.json')
    assert all(a['state'] == 'applied' for a in publication.values())
    runtime = {a['id'] for a in reviewed.values() if a['scope'] == 'runtime'}
    assert runtime == {'shared-runtime'} and outcome['runtime_status'] == 'verified'
    assert read(journal / 'recovery/runtime-state.json')['status'] == 'verified'
    deferred = {a['id'] for a in reviewed.values() if a['kind'] == 'manual' and a['id'] not in records}
    # Terminal output summarizes manual outcomes by project; the noninteractive
    # repeat exposes their exact action IDs from the same completion engine.
    if 'deferred_actions' in outcome:
        assert len(outcome['deferred_actions']) == len(deferred)
        assert set(outcome['deferred_actions']) == deferred
    for identity in deferred:
        action = reviewed[identity]
        assert action['scope'] == 'project'
        row = next(r for r in outcome['projects'] if r['root'] == action['root'])
        assert row['status'] in ('blocked', 'deferred')
        assert any(a['kind'] == 'manual' and a['reference'] == action['root'] for a in outcome['next_actions'])
    groups = [set(records), set(publication), runtime, deferred]
    assert sum(map(len, groups)) == len(set().union(*groups))
    assert set().union(*groups) == set(reviewed)
    for row in outcome['projects']:
        assert set(row['completed_actions']) == {identity for identity in records if reviewed[identity]['root'] == row['root']}


def assert_layered_settings(plan, roots):
    action = next(a for a in plan['actions'] if a['migration_id'] == 'settings.review.v1')
    review = json.loads(action['reason'])
    machine_agents = next(r for r in review['settings'] if r['key'] == 'agents')
    assert machine_agents['layer'] == 'machine' and machine_agents['classification'] == 'unchanged'
    inherited = next(r for r in review['settings'] if r['key'] == 'gates.preset')
    assert inherited['layer'] == 'packaged' and inherited['classification'] == 'unchanged'
    assert set(review['project_layers']) == {str(root) for root in roots.values()}
    for root in roots.values():
        rows = review['project_layers'][str(root)]
        assert {r['layer'] for r in rows if r['key'] == 'agents'} == {'machine', 'project'}
        local = next(r for r in rows if r['key'] == 'nudge.openrouter_model')
        assert local['layer'] == 'local' and local['classification'] == 'unchanged' and local['redacted']
    unknown = next(r for r in review['project_layers'][str(roots['blocked'])] if r['key'] == 'unknown_setting')
    assert unknown['layer'] == 'project' and unknown['classification'] == 'unknown-review'
    blocked = next(r for r in plan['projects'] if r['root'] == str(roots['blocked']))
    assert any(f['code'] == 'doctor.config-unknown' and f['key'] == 'unknown_setting' for f in blocked['findings'])


def assert_rendered_skills(plan, root, environment, dk):
    expected = {}
    for name in ('dk-upgrade', 'dk-memory-audit'):
        source = Path(plan['target']['environment']) / 'src/dkify/share/commands' / (name + '.md')
        meta, body = render.split_frontmatter(source.read_text())
        data = render.skill(render.Source(name, 'packaged', source, meta, body), 'codex').encode()
        relative = '.agents/skills/' + name + '/SKILL.md'
        expected[name] = data
        assert file_image(root / relative) == (data, 0o644)
        action = next(a for a in plan['actions'] if a['root'] == str(root) and a['path'] == relative)
        assert action['after']['digest'] == 'sha256:' + hashlib.sha256(data).hexdigest()
        assert action['after']['mode'] == '0644'
    # Resolve/render again with the actual installed target and its published
    # share, exactly as normal sync does. No agent or provider is launched.
    code = ('from dkify import render; import json,sys; from pathlib import Path; '
            'root=Path(sys.argv[1]); print(json.dumps({s.name: render.skill(s,"codex") '
            'for s in render.load_sources("commands",root) if s.name in '
            '("dk-upgrade","dk-memory-audit")}))')
    fresh = subprocess.run([str(environment / 'bin/python'), '-I', '-B', '-c', code, str(root)],
        cwd=dk.user_home, env=dk.env, capture_output=True, text=True, timeout=30)
    assert fresh.returncode == 0, fresh.stderr
    assert {name: data.encode() for name, data in json.loads(fresh.stdout).items()} == expected


@pytest.fixture
def fleet(actual_cli, upstream, dk, make_repo, tmp_path):
    invoke, _, environment = actual_cli
    roots = {name: make_repo('empty', name=name) for name in
             ('clean', 'trust', 'blocked', 'excluded', 'legacy')}
    for name, root in roots.items():
        dk.init(root, agents='codex')
        if name != 'trust':
            (root / '.dk/config.toml').write_text('# Keep user comments.\nagents = []\n')
            dk.ok('sync', cwd=root)
        for relative, content in {
            '.dk/memory/principles.md': '# Policy\nUser retains provider and model choices.\n',
            '.dk/memory/decisions.md': '# Decisions\nHistorical decisions remain evidence.\n',
            '.dk/runs/ops/connection.json': '{"private":"read-only connection"}\n',
            '.dk/user-private': 'Unknown user file\n',
            '.dk/config.local.toml': '# Keep selected model and reviewed gate.\n'
                '[nudge]\nopenrouter_model = "private-model-choice"\n'
                '[gates]\nextra = [{name="sentinel", run="codex"}]\n',
        }.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
            path.chmod(0o600)
        agents = root / 'AGENTS.md'
        agents.write_text('User-owned preface.\n' + agents.read_text() + '\nUser-owned tail.\n')
        git(root, 'add', 'AGENTS.md')
        git(root, 'commit', '-qm', 'user instructions')
        (root / 'unrelated-dirty.txt').write_text('Do not stash or erase this work.\n')
    blocked = roots['blocked'] / 'AGENTS.md'
    blocked.write_text(blocked.read_text().replace('<!-- dk:generated:start -->',
        '<!-- dk:generated:start -->\nUser edit inside owned block'))
    (roots['blocked'] / '.dk/config.toml').write_text('agents = []\nunknown_setting = "private-canary"\n')
    (roots['legacy'] / '.dk/manifest.json').write_text('{"dkify_version":"3.0.0","entries":{}}')
    # A similarly named, unrelated application manifest must not imply legacy.
    (roots['clean'] / '.dk/manifest.json').write_text('{"application":"unrelated"}')
    record = roots['trust'] / '.dk/.sync.json'
    owned = read(record)
    owned['extension'] = {'user-metadata': True}
    owned['files']['.agents/skills/dk-upgrade/SKILL.md']['extension'] = {'keep': 'entry'}
    stale = roots['trust'] / '.agents/skills/obsolete/SKILL.md'
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b'Old owned skill\n')
    owned['files'][str(stale.relative_to(roots['trust']))] = {
        'sha256': hashlib.sha256(stale.read_bytes()).hexdigest(), 'extension': 'old'}
    record.write_text(json.dumps(owned))
    provider = tmp_path / 'bin/codex'
    marker = tmp_path / 'provider-executed'
    provider.write_text('#!/bin/sh\nprintf executed > "' + str(marker) + '"\nexit 91\n')
    provider.chmod(0o755)
    (dk.home / 'config.toml').write_text('# Keep inherited defaults.\nagents = []\n')
    (dk.home / 'bin/dkify').unlink(missing_ok=True)
    offline = tmp_path / 'unreachable'
    registry = dk.home / 'projects.txt'
    registry.write_text(registry.read_text() + str(offline) + '\n')
    source, _ = upstream
    # A real same-version target change causes supported rendered-file migration.
    for name in ('dk-upgrade', 'dk-memory-audit'):
        skill = source / 'src/dkify/share/commands' / (name + '.md')
        skill.write_text(skill.read_text() + '\nRetain this synthetic target marker: T020.\n')
    git(source, 'add', '.')
    git(source, 'commit', '-qm', 'same-version target skill update')
    commit = git(source, 'rev-parse', 'HEAD').strip()
    return invoke, environment, roots, offline, commit, marker, stale


@pytest.mark.parametrize('term', ['xterm', 'dumb'])
def test_actual_terminal_selected_fleet_partial_resume_and_rollback(fleet, dk, tmp_path, terminal, term):
    invoke, environment, roots, offline, commit, marker, stale = fleet
    before = {name: snapshot(root) for name, root in roots.items()}
    private = {name: preserved_files(root) for name, root in roots.items()}
    assert not list(environment.rglob('*.pyc'))
    runtime = snapshot(environment, skip=())
    machine = snapshot(dk.home, skip=())
    settings_before = file_image(dk.home / 'config.toml')
    shared_before = shared_image(dk.home)
    destination = tmp_path / 'review/preview.json'
    planned = invoke('--plan', str(destination), '--all')
    assert destination.exists(), planned.stdout + planned.stderr
    plan = read(destination)
    assert plan['current']['source']['commit'] == 'a' * 40
    assert plan['target']['source']['commit'] == commit
    assert plan['current']['source']['version'] == plan['target']['source']['version']
    assert snapshot(environment, skip=()) == runtime
    assert_preview_machine_writes(machine, snapshot(dk.home, skip=()), dk.home, commit)
    assert {name: snapshot(root) for name, root in roots.items()} == before
    assert next(r for r in plan['projects'] if r['root'] == str(roots['clean']))['format'] == 'modern-toml'
    assert any('UPGRADING.md' in f['what'] for f in plan['findings'])
    selected = sorted(str(roots[name]) for name in ('clean', 'trust', 'blocked'))

    # UI cancellation, then final common-consent refusal: neither creates a run.
    for cancel_at_review in (True, False):
        t = terminal('upgrade', term=term)
        t.until('cancel')
        if cancel_at_review:
            t.send('q' if term == 'xterm' else 'q\n')
        else:
            t.send('i\n' if term == 'xterm' else 'i\ny\n')
            t.consent('apply', 'no')
        assert 'cancelled before mutation' in t.finish(0)
        assert not list((dk.home / 'upgrades').glob('upgrade-*'))
        assert snapshot(environment, skip=()) == runtime
        assert {name: snapshot(root) for name, root in roots.items()} == before

    # Use independently produced plan digests to observe curses updates: ncurses
    # sends changed cells only, so an unchanged footer is not a progress marker.
    toggles, selection = [], []
    for index, row in enumerate(plan['projects']):
        if row['root'] in selected:
            selection.append(row['root'])
            path = tmp_path / 'review' / ('toggle-' + str(index) + '.json')
            selectors = [arg for root in selection for arg in ('--project', root)]
            invoke('--plan', str(path), *selectors)
            toggles.append((index + 1, read(path)['action_digest'].split(':')[1]))
    t = terminal('upgrade', term=term)
    t.until('cancel')
    # Select through the actual UI inventory, leaving a reachable root excluded.
    for index, digest in toggles:
        t.send(str(index) + ('' if term == 'xterm' else '\n'))
        t.until(digest[8:24] if term == 'xterm' else 'cancel')
    t.send('i\n' if term == 'xterm' else 'i\ny\n')
    t.consent('apply')
    transcript = t.finish(1)
    assert 'Upgrade partial' in transcript and 'optional: dk-memory-audit' in transcript
    runs = list((dk.home / 'upgrades').glob('upgrade-*/run.json'))
    assert len(runs) == 1
    journal = runs[0].parent
    applied = read(runs[0])
    reviewed = read(journal / 'plan.json')
    assert reviewed['selected_roots'] == selected
    assert reviewed['target']['source']['commit'] == commit
    assert applied['consent']['action_digest'] == reviewed['action_digest']
    assert set(applied['consent']['granted']) == set(reviewed['required_consents'])
    assert applied['state'] == 'partial' and applied['runtime_status'] == 'verified'
    assert_action_accounting(reviewed, applied, journal)
    assert_layered_settings(reviewed, roots)
    assert file_image(dk.home / 'config.toml') == settings_before
    assert {r['root']: r['status'] for r in applied['projects']} == {
        str(roots['clean']): 'verified', str(roots['trust']): 'awaiting-trust', str(roots['blocked']): 'blocked'}
    inventory = [r['root'] for r in applied['projects'] + reviewed['excluded_roots']]
    assert sorted(inventory) == sorted([str(r) for r in roots.values()] + [str(offline)])
    clean = next(r for r in applied['projects'] if r['root'] == str(roots['clean']))
    assert {v['id'] for v in clean['validations'] if v['status'] == 'passed'} == {'doctor', 'sync'}
    assert 'doctor.ci-missing' in {f['code'] for f in clean['findings']}
    assert {a['reference'] for a in applied['next_actions'] if a['kind'].endswith('-skill')} == {'dk-upgrade', 'dk-memory-audit'}
    for name in ('blocked', 'excluded', 'legacy'):
        assert snapshot(roots[name]) == before[name]
    assert {name: preserved_files(root) for name, root in roots.items()} == private
    assert not stale.exists() and not marker.exists()
    owned = read(roots['trust'] / '.dk/.sync.json')
    assert owned['extension'] == {'user-metadata': True}
    assert owned['files']['.agents/skills/dk-upgrade/SKILL.md']['extension'] == {'keep': 'entry'}
    assert_rendered_skills(reviewed, roots['trust'], environment, dk)
    assert_agents_exterior(roots, selected)
    delete = next(a for a in reviewed['actions'] if a['path'] == str(stale.relative_to(roots['trust'])))
    saved = next(a for a in applied['actions'] if a['action_id'] == delete['id'])
    assert delete['kind'] == 'quarantine' and delete['backup_required']
    assert (journal / saved['backup_path']).read_bytes() == b'Old owned skill\n'
    assert applied['recovery']['available']
    assert 'private-canary' not in transcript + (journal / 'run.json').read_text() + (journal / 'events.jsonl').read_text()

    after = {name: snapshot(root) for name, root in roots.items()}
    # JSON mode with a real terminal must exit without reading or prompting.
    noninteractive = terminal('--json', 'upgrade', '--resume', applied['run_id'])
    output = noninteractive.finish(2)
    assert 'Type yes:' not in output
    assert json.loads(output.splitlines()[-1])['changed'] is False
    for operation in ('resume', 'rollback'):
        refused = terminal('upgrade', '--' + operation, applied['run_id'])
        refused.consent(operation, 'no')
        refused.finish(0)
        assert read(runs[0]) == applied
        assert {name: snapshot(root) for name, root in roots.items()} == after
    resumed = terminal('upgrade', '--resume', applied['run_id'])
    resumed.consent('resume')
    assert 'Upgrade partial' in resumed.finish(1)
    assert {name: snapshot(root) for name, root in roots.items()} == after
    assert file_image(dk.home / 'config.toml') == settings_before
    assert_agents_exterior(roots, selected)
    repeated = result(invoke('--apply', str(journal / 'plan.json'), '--yes'), 1)
    assert repeated['changed'] is False and repeated['projects'] == applied['projects']
    assert_action_accounting(reviewed, repeated, journal)

    # Real terminal rollback refuses a later editor change, retaining recovery proof.
    generated = roots['trust'] / '.agents/skills/dk-upgrade/SKILL.md'
    target_bytes = generated.read_bytes()
    generated.write_bytes(target_bytes + b'\nLater user edit\n')
    conflict = terminal('upgrade', '--rollback', applied['run_id'])
    conflict.consent('rollback')
    conflict.finish(1)
    failed = read(runs[0])
    assert failed['state'] == 'recovery-required'
    assert {r['status'] for r in failed['projects']} == {'failed'}
    assert all(v['status'] == 'not-run' for r in failed['projects'] for v in r['validations'])
    assert generated.read_bytes() == target_bytes + b'\nLater user edit\n'
    assert failed['recovery'] == applied['recovery']
    # Explicit fixture owner removes their own later edit, then approves recovery.
    generated.write_bytes(target_bytes)
    restored = terminal('upgrade', '--rollback', applied['run_id'])
    restored.consent('rollback')
    assert 'Upgrade restored' in restored.finish(0)
    assert {name: snapshot(root) for name, root in roots.items()} == before
    recovered = read(runs[0])
    assert recovered['state'] == recovered['runtime_status'] == 'restored'
    assert {r['status'] for r in recovered['projects']} == {'deferred'}
    assert file_image(dk.home / 'config.toml') == settings_before
    assert_agents_exterior(roots, selected)
    assert shared_image(dk.home) == shared_before
    evidence = bootstrap.load_evidence(journal / 'recovery/evidence.json')
    # This is the exact offline reconstruction image proven before activation,
    # including its uv/PEP610/RECORD metadata, launcher, links and modes.
    assert not list(environment.rglob('*.pyc'))
    assert bootstrap.environment_image(environment, Path(dk.env['UV_TOOL_BIN_DIR'])) == evidence['environment_images'][0]
    assert read(journal / 'recovery/runtime-state.json')['status'] == 'verified'
    assert read(journal / 'recovery/recover.json')['action'] == 'recover'
    assert all(row['state'] == 'restored' for row in read(journal / 'publication.json').values())
    checked = result(invoke('--check', '--ref', commit), 1)
    assert checked['current']['source']['commit'] == 'a' * 40
    assert not marker.exists() and not dk.socket_log.exists()


def test_actual_automation_stale_activity_and_complete_controls(actual_cli, dk, make_repo, tmp_path):
    invoke, commit, environment = actual_cli
    root = make_repo('empty')
    dk.init(root, agents='codex')
    config = root / '.dk/config.toml'
    config.write_text('# Preserve choices.\nagents = []\n')
    dk.ok('sync', cwd=root)
    git(root, 'add', 'AGENTS.md')
    git(root, 'commit', '-qm', 'reviewed instructions')
    scratch = root / '.dk/runs/worker'
    git(root, 'worktree', 'add', '--detach', str(scratch))
    (dk.home / 'config.toml').write_text('agents = []\n')
    (dk.home / 'bin/dkify').unlink(missing_ok=True)
    destination = tmp_path / 'review/selected.json'
    assert not list(environment.rglob('*.pyc'))
    runtime = snapshot(environment, skip=())
    machine = snapshot(dk.home, skip=())
    settings_before = file_image(dk.home / 'config.toml')
    invoke('--plan', str(destination), '--project', str(root))
    plan = read(destination)
    assert plan['selected_roots'] == [str(root)]
    assert str(scratch) in {r['root'] for r in plan['excluded_roots']}
    assert next(r for r in plan['projects'] if r['root'] == str(scratch))['worktree'] == 'scratch'
    assert snapshot(environment, skip=()) == runtime
    assert_preview_machine_writes(machine, snapshot(dk.home, skip=()), dk.home, commit)
    refused = result(invoke('--apply', str(destination)), 2)
    assert refused['changed'] is False
    original = config.read_bytes()
    config.write_bytes(original + b'\n# Changed since review\n')
    refused = result(invoke('--apply', str(destination), '--yes'), 2)
    assert refused['code'] == 'upgrade.stale-plan' and refused['changed'] is False
    assert config.read_bytes() == original + b'\n# Changed since review\n'
    config.write_bytes(original)
    active = scratch / '.dk/runs/current/T999.json'
    active.parent.mkdir(parents=True)
    active.write_text('{}')
    refused = result(invoke('--apply', str(destination), '--yes'), 2)
    assert refused['code'] == 'upgrade.active-work' and refused['changed'] is False
    assert snapshot(environment, skip=()) == runtime
    assert not list((dk.home / 'upgrades').glob('upgrade-*'))
    active.unlink()
    applied = result(invoke('--apply', str(destination), '--yes'), 0)
    assert applied['state'] == 'complete' and applied['runtime_status'] == 'verified'
    assert applied['deferred_actions'] == []
    assert_action_accounting(plan, applied, dk.home / 'upgrades' / applied['run_id'])
    assert file_image(dk.home / 'config.toml') == settings_before
    assert applied['projects'][0]['status'] == 'verified'
    assert {v['id'] for v in applied['projects'][0]['validations'] if v['status'] == 'passed'} == {'doctor', 'sync'}
    checked = result(invoke('--check', '--ref', commit), 0)
    assert checked['status'] == 'current' and checked['current']['source']['commit'] == commit
    before = snapshot(root)
    for operation, target in [('--resume', applied['run_id']), ('--apply', str(destination))]:
        repeated = result(invoke(operation, target, '--yes'), 0)
        assert repeated['state'] == 'complete' and repeated['changed'] is False
        assert repeated['projects'] == applied['projects']
        assert snapshot(root) == before
        assert file_image(dk.home / 'config.toml') == settings_before
    assert config.read_bytes() == original and not dk.socket_log.exists()
