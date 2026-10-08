"""A process tree for the signal tests (DKOSPLAT-99): this process, its child and its grandchild.

Each level appends `<depth> <pid>` to $TREE_PIDS (the top is depth $TREE_DEPTH, default 3), then sleeps until
something ends it. SIGINT and SIGTERM end every level at once; with TREE_STUBBORN=1 the grandchild ignores both,
so only SIGKILL ends it. Arguments are ignored: the same file is a gate, a plugin entry and a harness CLI.
"""

import os
import signal
import subprocess
import sys
import time

depth = int(os.environ.get("TREE_DEPTH", "3"))
stubborn = depth == 1 and os.environ.get("TREE_STUBBORN") == "1"
for sig in (signal.SIGINT, signal.SIGTERM):
    signal.signal(sig, signal.SIG_IGN if stubborn else signal.SIG_DFL)
if depth > 1:
    subprocess.Popen([sys.executable, __file__], env={**os.environ, "TREE_DEPTH": str(depth - 1)},
                     stdin=subprocess.DEVNULL)
fd = os.open(os.environ["TREE_PIDS"], os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
os.write(fd, f"{depth} {os.getpid()}\n".encode())
os.close(fd)
while True:
    time.sleep(1)
