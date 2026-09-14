"""Run a local delegated attempt inside the shared ownership boundary. [NOLOG]"""
import os
import sys
from dkify.execution.process_guard import supervise


def main():
    fd = int(os.environ.pop('DK_WORKER_WATCHDOG_FD'))
    ownership = int(os.environ.pop('DK_EXECUTION_OWNERSHIP_FD'))
    raise SystemExit(supervise([sys.executable, '-P', '-m', 'dkify.execution', *sys.argv[1:]], watchdog_fd=fd, ownership_fd=ownership))


if __name__ == '__main__':
    main()
