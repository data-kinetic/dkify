"""Kill the delegated process group if its supervisor dies or loses its lease. [NOLOG]"""
import os
import select
import signal
import threading
import time


def watchdog(fd):
    # Parent writes only after an acknowledged lease renewal. This also covers
    # parent SIGKILL, blocked HTTP, and a supervisor crash while the agent is quiet.
    deadline = time.monotonic() + 5
    pending = b''
    while True:
        ready, _, _ = select.select([fd], [], [], max(0, deadline - time.monotonic()))
        chunk = os.read(fd, 4096) if ready else b''
        if not chunk:
            os.killpg(os.getpgrp(), signal.SIGKILL)
            return
        pending += chunk
        while b'\n' in pending:
            value, pending = pending.split(b'\n', 1)
            deadline = float(value)


def main():
    fd = int(os.environ.pop('DK_WORKER_WATCHDOG_FD'))
    os.set_inheritable(fd, False)
    threading.Thread(target=watchdog, args=(fd,), daemon=True).start()
    from dkify.execution.cli import app
    app()


if __name__ == '__main__':
    main()
