"""A process tree for the signal tests (DKOSPLAT-99): this process, its child and its grandchild.

Each level appends `<depth> <pid>` to $TREE_PIDS (the top is depth $TREE_DEPTH, default 3), then sleeps until
something ends it. SIGINT and SIGTERM end every level at once; with TREE_STUBBORN=1 the grandchild ignores both,
so only SIGKILL ends it. The same file is a gate, a plugin entry, a hook and a harness CLI: whatever arguments it
is given, it re-runs itself as `process_tree.py --tree $TREE_PIDS` (the same pid), so every level's command line
names its test's own pid file and a test never takes another test's process, behind a reused pid, for its own.
"""

import os
import signal
import subprocess
import sys
import time

ARGV = [sys.executable, __file__, "--tree", os.environ["TREE_PIDS"]]
if sys.argv[1:] != ARGV[2:]:
    os.execv(sys.executable, ARGV)
depth = int(os.environ.get("TREE_DEPTH", "3"))
stubborn = depth == 1 and os.environ.get("TREE_STUBBORN") == "1"
for sig in (signal.SIGINT, signal.SIGTERM):
    signal.signal(sig, signal.SIG_IGN if stubborn else signal.SIG_DFL)
if depth > 1:
    subprocess.Popen(ARGV, env={**os.environ, "TREE_DEPTH": str(depth - 1)}, stdin=subprocess.DEVNULL)
fd = os.open(os.environ["TREE_PIDS"], os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
os.write(fd, f"{depth} {os.getpid()}\n".encode())
os.close(fd)
while True:
    time.sleep(1)
