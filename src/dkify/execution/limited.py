"""Set inherited hard per-file limits before invoking an ARC worker. [NOLOG]

THE LIMIT IS INHERITED, AND SO IS BYTECODE CACHING. `RLIMIT_FSIZE` applies to
every file the process and its descendants write — including the `.pyc` CPython
caches for each module it imports. A worker started here imports `dkify`,
`typer`, `rich` and their dependency trees, so without the two suppressions
below the interpreter writes a cache entry per module, each one truncated at
the limit, into the **shared** `site-packages` rather than a private directory.

The write succeeds. Nothing raises, and this launcher exits 0. The damage lands
on whatever imports one of those modules next, which dies with

    EOFError: marshal data too short

and it outlives the run: the truncated files stay on disk until somebody
deletes `__pycache__`. On a cold checkout, a single passing test
(`test_limited_launcher_resolves_installed_harness_despite_cwd_shadow`)
truncated 84 files this way, and seven unrelated tests later in the same suite
failed because of it — a defect whose cause passes and whose symptom surfaces
somewhere else entirely, in that session and every session after it.

`-B` covers the worker; `PYTHONDONTWRITEBYTECODE` covers anything the worker
spawns, which inherits the limit just as surely and would corrupt the cache in
exactly the same way. Both are needed: the flag does not propagate to
grandchildren, and the variable does not apply to an interpreter already
running.

Nothing is traded away for this. Bytecode caching is a startup optimisation for
processes that run repeatedly from the same tree; this is a short-lived
subprocess doing one job, and a cache it cannot finish writing is worse than no
cache at all.

`PYTHONPYCACHEPREFIX` is not the answer here, though it looks like one: it moves
the corruption to a private directory rather than preventing it, so the worker
would still write truncated entries and still read them back on its next run.
The limit is on the *write*, so the only correct response is not to write.
"""

import os
import resource
import sys

#: Applied to the child rather than to this process, so `os.environ` stays
#: exactly what the caller passed in. The worker reads pins and credentials out
#: of its environment, and a launcher that edits its own in place is one more
#: thing the next reader has to rule out.
_NO_BYTECODE = {"PYTHONDONTWRITEBYTECODE": "1"}

if __name__ == "__main__":
    limit = int(sys.argv[1])
    if limit <= 0:
        raise SystemExit("File limit must be positive")
    resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))
    os.execve(
        sys.executable,
        [sys.executable, "-B", "-P", "-m", "dkify.execution", *sys.argv[2:]],
        {**os.environ, **_NO_BYTECODE},
    )
