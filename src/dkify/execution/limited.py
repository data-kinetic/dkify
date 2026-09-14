"""Set inherited hard per-file limits before invoking an ARC worker. [NOLOG]"""

import os
import resource
import sys

if __name__ == "__main__":
    limit = int(sys.argv[1])
    if limit <= 0:
        raise SystemExit("File limit must be positive")
    resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))
    os.execv(
        sys.executable, [sys.executable, "-P", "-m", "dkify.execution", *sys.argv[2:]]
    )
