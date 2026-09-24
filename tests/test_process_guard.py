"""Real detached descendants must die; unrelated same-UID processes survive. [NOLOG]"""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import pytest

pytestmark = pytest.mark.skipif(sys.platform != 'linux', reason='Linux delegated ownership')


def wait_for(check, timeout=5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if value := check():
            return value
        time.sleep(.01)
    raise AssertionError('Process condition timed out')


def alive(pid):
    try:
        stat = Path(f'/proc/{pid}/stat').read_text()
        return stat[stat.rfind(')') + 2:].split()[0] != 'Z'
    except (FileNotFoundError, ProcessLookupError):
        return False


@pytest.mark.parametrize('stop', ['signal', 'eof', 'deadline', 'normal', 'owner-death'])
def test_nested_sessions_and_orphans_are_drained(tmp_path, stop):
    marker = tmp_path/'pids.json'
    child = tmp_path/'nested.py'
    child.write_text('''import os,signal,time,json,sys
from pathlib import Path
signal.signal(signal.SIGTERM, signal.SIG_IGN)
pid=os.fork()
if pid==0:
 os.setsid()
 orphan=os.fork()
 if orphan:os._exit(0)
 nested=os.fork()
 if nested==0:
  os.setsid()
  while True:time.sleep(1)
 Path(sys.argv[1]).write_text(json.dumps([os.getpid(),nested]))
 while True:time.sleep(1)
os.waitpid(pid,0)
while not Path(sys.argv[1]).exists():time.sleep(.01)
if sys.argv[2]=='normal':sys.exit(0)
while True:time.sleep(1)
''')
    read_fd, write_fd = os.pipe()
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]/'src'))
    script = '''import os,sys
from dkify.execution.process_guard import supervise
raise SystemExit(supervise([sys.executable,sys.argv[1],sys.argv[2],sys.argv[3]],watchdog_fd=int(sys.argv[4]),owner_pid=int(sys.argv[5]) or None))'''
    argv = [sys.executable, '-P', '-c', script, str(child), str(marker), stop, str(read_fd), '0']
    unrelated = subprocess.Popen([sys.executable, '-c', 'import time;time.sleep(60)'])
    owner = None
    guard_pid = None
    if stop == 'owner-death':
        guard_file = tmp_path/'guard'
        owner_code = '''import os,subprocess,sys,time,json
from pathlib import Path
argv=json.loads(sys.argv[1]);argv[-1]=str(os.getpid())
p=subprocess.Popen(argv,pass_fds=(int(sys.argv[3]),),start_new_session=True)
Path(sys.argv[2]).write_text(str(p.pid))
while True:time.sleep(1)
'''
        owner = subprocess.Popen([sys.executable, '-c', owner_code, json.dumps(argv), str(guard_file), str(read_fd)], env=env, pass_fds=(read_fd,))
        # The owner's write_text creates the file before writing the pid, so an empty
        # read is "not yet", not a value (it raised int('') on a slow runner).
        guard_pid = wait_for(lambda: int(text) if guard_file.exists()
                             and (text := guard_file.read_text().strip()) else None)
        guard = None
    else:
        guard = subprocess.Popen(argv, env=env, pass_fds=(read_fd,), start_new_session=True)
        guard_pid = guard.pid
    os.close(read_fd)
    os.write(write_fd, (str(time.monotonic()+30)+'\n').encode())
    descendants = []
    try:
        descendants = wait_for(lambda: json.loads(marker.read_text()) if marker.exists() and marker.read_text() else None)
        if stop != 'normal':
            assert all(alive(pid) for pid in descendants)
        start=time.monotonic()
        if stop == 'signal':os.kill(guard_pid, signal.SIGTERM)
        elif stop == 'eof':os.close(write_fd);write_fd=None
        elif stop == 'deadline':os.write(write_fd, (str(time.monotonic()+.1)+'\n').encode())
        elif stop == 'owner-death':owner.kill();owner.wait()
        if guard is not None:guard.wait(timeout=4)
        else:wait_for(lambda: not alive(guard_pid))
        wait_for(lambda: all(not alive(pid) for pid in descendants))
        assert time.monotonic()-start < 4
        assert unrelated.poll() is None
    finally:
        if write_fd is not None:os.close(write_fd)
        for pid in descendants+[guard_pid]:
            if alive(pid):os.kill(pid, signal.SIGKILL)
        if owner is not None and owner.poll() is None:owner.kill();owner.wait()
        unrelated.kill();unrelated.wait()


def test_unsupported_platform_fails_before_enabling_ownership(monkeypatch):
    from dkify.execution import process_guard
    monkeypatch.setattr(process_guard.sys, 'platform', 'darwin')
    with pytest.raises(RuntimeError, match='Linux subreaper and pidfd'):
        process_guard.enable_ownership()


@pytest.mark.parametrize('failure', ['slow', 'error'])
def test_guard_retains_controller_lock_during_slow_orphan_drain(tmp_path, failure):
    import fcntl
    lock=tmp_path/'owner.lock';ready=tmp_path/'ready';release=tmp_path/'release'
    owner_code='''import os,fcntl,subprocess,sys,time
from pathlib import Path
f=open(sys.argv[1],"a");fcntl.flock(f,fcntl.LOCK_EX)
code="""import sys,os,time
from pathlib import Path
from dkify.execution import process_guard as g
original=g.drain
def slow_drain():
 Path(sys.argv[2]).write_text('draining')
 if sys.argv[5]=='error' and not Path(sys.argv[3]).exists():raise OSError('simulated drainage syscall unavailable')
 while not Path(sys.argv[3]).exists():time.sleep(.01)
 original()
g.drain=slow_drain
g.supervise([sys.executable,'-c','import time;time.sleep(60)'],owner_pid=int(sys.argv[4]),ownership_fd=int(sys.argv[1]))
"""
p=subprocess.Popen([sys.executable,'-c',code,str(f.fileno()),sys.argv[2],sys.argv[3],str(os.getpid()),sys.argv[4]],pass_fds=(f.fileno(),),start_new_session=True)
Path(sys.argv[2]).write_text(str(p.pid))
while True:time.sleep(1)
'''
    env=dict(os.environ,PYTHONPATH=str(Path(__file__).resolve().parents[1]/'src'))
    owner=subprocess.Popen([sys.executable,'-c',owner_code,str(lock),str(ready),str(release),failure],env=env)
    guard_pid=wait_for(lambda: int(ready.read_text()) if ready.exists() and ready.read_text().isdigit() else None)
    try:
        time.sleep(.15)
        owner.kill();owner.wait()
        wait_for(lambda: ready.read_text()=='draining')
        with lock.open('a') as replacement:
            with pytest.raises(BlockingIOError):fcntl.flock(replacement,fcntl.LOCK_EX|fcntl.LOCK_NB)
            release.touch()
            wait_for(lambda:not alive(guard_pid))
            fcntl.flock(replacement,fcntl.LOCK_EX|fcntl.LOCK_NB)
    finally:
        release.touch()
        if owner.poll() is None:owner.kill();owner.wait()
        wait_for(lambda:not alive(guard_pid))
