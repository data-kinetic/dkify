"""Linux ownership boundary for one delegated attempt, across nested sessions. [NOLOG]

A process group is insufficient: agent tools may call setsid() or double-fork.
A dedicated subreaper adopts their orphans. It exits only after killing/reaping
its children, using pidfds so a recycled PID cannot target an unrelated process.
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
import select
import signal
import subprocess
from functools import cache as _cache
import sys
import time


def enable_ownership():
    if sys.platform != 'linux' or not hasattr(os, 'pidfd_open') or not hasattr(signal, 'pidfd_send_signal'):
        raise RuntimeError('Delegated execution requires Linux subreaper and pidfd support')
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(36, 1, 0, 0, 0) != 0:  # PR_SET_CHILD_SUBREAPER
        raise OSError(ctypes.get_errno(), 'Cannot establish attempt process ownership')
    fd = os.pidfd_open(os.getpid())
    try:
        signal.pidfd_send_signal(fd, 0)
    finally:
        os.close(fd)


def check_support():
    probe = subprocess.run([sys.executable, '-P', '-m', __name__, '--check'],
                           env={**os.environ, 'PYTHONPATH': str(Path(__file__).resolve().parents[2])},
                           capture_output=True, timeout=5)
    if probe.returncode:
        raise RuntimeError('Delegated execution requires Linux subreaper and pidfd support')


def supported() -> bool:
    """Whether delegated execution can run on this host.

    `check_support()` raises, which is correct on the execution path and wrong as a
    test-collection predicate. Memoized because it spawns a probe subprocess and the
    answer cannot change within a process.
    """
    return _supported_cached()


@_cache
def _supported_cached() -> bool:
    try:
        check_support()
    except (RuntimeError, OSError, subprocess.SubprocessError):
        return False
    return True


def children():
    return [int(pid) for pid in Path(f'/proc/self/task/{os.getpid()}/children').read_text().split()]


def drain():
    # Kill direct children first; their detached descendants are adopted here.
    # Do not exit while an owned child could reparent to an unrelated supervisor.
    while True:
        for pid in children():
            try:
                fd = os.pidfd_open(pid)
            except ProcessLookupError:
                continue
            try:
                stat = Path(f'/proc/{pid}/stat').read_text()
                parent = int(stat[stat.rfind(')') + 2:].split()[1])
                if parent == os.getpid():
                    signal.pidfd_send_signal(fd, signal.SIGKILL)
            except (FileNotFoundError, ProcessLookupError):
                pass
            finally:
                os.close(fd)
        while True:
            try:
                if os.waitpid(-1, os.WNOHANG)[0] == 0:
                    break
            except ChildProcessError:
                return
        time.sleep(.01)


def supervise(argv, *, watchdog_fd=None, owner_pid=None, ownership_fd=None):
    enable_ownership()
    if ownership_fd is not None:
        os.set_inheritable(ownership_fd, False)
    cancelled = False
    def stop(*_):
        nonlocal cancelled
        cancelled = True
    previous = {sig: signal.signal(sig, stop) for sig in (signal.SIGTERM, signal.SIGINT)}
    if owner_pid is not None:
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.prctl(1, signal.SIGTERM, 0, 0, 0) != 0:  # PR_SET_PDEATHSIG
            raise OSError(ctypes.get_errno(), 'Cannot watch attempt controller')
        if os.getppid() != owner_pid:
            cancelled = True
    deadline = time.monotonic() + 5
    pending = b''
    if watchdog_fd is not None:
        os.set_inheritable(watchdog_fd, False)
    try:
        if watchdog_fd is not None:
            ready, _, _ = select.select([watchdog_fd], [], [], 5)
            chunk = os.read(watchdog_fd, 4096) if ready else b''
            if not chunk or b'\n' not in chunk:
                return 125
            lines = chunk.split(b'\n')
            pending = lines.pop()
            deadline = float(lines[-1])
            if time.monotonic() >= deadline:
                return 125
        if cancelled:
            return 125
        child = subprocess.Popen(argv, start_new_session=True)
        while not cancelled:
            code = child.poll()
            if code is not None:
                return code
            if watchdog_fd is None:
                time.sleep(.025)
                continue
            timeout = max(0, min(.025, deadline - time.monotonic()))
            ready, _, _ = select.select([watchdog_fd], [], [], timeout)
            if ready:
                chunk = os.read(watchdog_fd, 4096)
                if not chunk:
                    break
                pending += chunk
                if len(pending) > 4096:
                    raise ValueError('Invalid watchdog renewal')
                while b'\n' in pending:
                    line, pending = pending.split(b'\n', 1)
                    deadline = float(line)
            if time.monotonic() >= deadline:
                break
        return 125
    finally:
        while True:
            try:
                drain()
                break
            except (OSError, RuntimeError):
                # Uncertain containment must retain the kernel ownership lock.
                # Never let a cleanup error release live work to another attempt.
                time.sleep(.1)
        if watchdog_fd is not None:
            os.close(watchdog_fd)
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def main():
    if sys.argv[1:] == ['--check']:
        enable_ownership()
        return
    module, *args = sys.argv[1:]
    if module not in ('dkify.execution', 'dkify.execution.limited'):
        raise ValueError('Unsupported delegated entrypoint')
    fd = os.environ.pop('DK_WORKER_WATCHDOG_FD', None)
    owner = os.environ.pop('DK_EXECUTION_OWNER_PID', None)
    ownership = os.environ.pop('DK_EXECUTION_OWNERSHIP_FD', None)
    raise SystemExit(supervise([sys.executable, '-P', '-m', module, *args],
                              watchdog_fd=int(fd) if fd is not None else None,
                              owner_pid=int(owner) if owner is not None else None,
                              ownership_fd=int(ownership) if ownership is not None else None))


if __name__ == '__main__':
    main()
