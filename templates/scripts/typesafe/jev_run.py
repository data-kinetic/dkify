"""jev_run — the stdlib launcher for dk_jev.py's planning commands.

    python3 .dk/scripts/typesafe/jev_run.py coverage --feature <f> [--json]
    python3 .dk/scripts/typesafe/jev_run.py kinds --feature <f> [--json]

The sibling of `jev_gate.py`, for the two ADVISORY commands: `coverage` (the /dk-analyze
pre-pass) and `kinds` (task kinds for allocation). It needs only python3 and runs
`uv run --script dk_jev.py <command> …`, so uv, not the caller, resolves `typesafe-sdk`.
dkd calls it as a subprocess and never imports the SDK.

Jev being unavailable is never a failure here. Every one of these exits 0 with ONE note
(on stdout; with `--json`, as `{"skipped": <reason>, "note": …}`), and the caller falls
back to its non-Jev path:
  * mode off (DK_JEV_MODE, else `jev.mode` in .dk/config.yaml)   -> "off", no uv, no network
  * uv not on PATH                                              -> "uv_missing"
  * uv failed before the script ran (no sentinel on stderr)     -> "failed_to_start"
  * past the deadline (DK_JEV_TIMEOUT_S, default 150s)          -> "timeout"
  * the launcher itself breaking                                -> "launcher_error"
When the script ran, its own exit code is returned (0, or 2 for a usage error such as a
missing tasks.md); the script turns a missing key or a Jev error into a note and exit 0.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jev_gate  # noqa: E402  (stdlib only: the shared `jev:` parser and process helpers)

SCRIPT = Path(__file__).resolve().parent / "dk_jev.py"
COMMANDS = ("coverage", "kinds")
DEFAULT_DEADLINE_S = 150.0


def deadline_s():
    """DK_JEV_TIMEOUT_S when it is a positive number, else 150."""
    try:
        value = float(os.environ.get("DK_JEV_TIMEOUT_S", ""))
    except ValueError:
        return DEFAULT_DEADLINE_S
    return value if 0 < value < float("inf") else DEFAULT_DEADLINE_S


def _note(argv, reason, message):
    if "--json" in argv:
        print(json.dumps({"skipped": reason, "note": message}), flush=True)
    else:
        print(message, flush=True)
    return 0


def _launch(command, argv):
    cmd = ["uv", "run", "--quiet", "--script", str(SCRIPT), command] + list(argv)
    extra = {"start_new_session": True} if hasattr(os, "killpg") else {}
    # stdout is inherited untouched (it is the answer: markdown or JSON); stderr is read
    # for the sentinel and echoed.
    proc = subprocess.Popen(cmd, stderr=subprocess.PIPE, **extra)
    seen = {"ran": False, "reported": None, "first": ""}

    def pump():
        for raw in iter(proc.stderr.readline, b""):
            line = raw.decode("utf-8", errors="replace")
            text = line.strip()
            if text.startswith(jev_gate.SENTINEL):
                seen["ran"] = True
                match = jev_gate._SENTINEL_CODE.search(text)
                seen["reported"] = int(match.group(1)) if match else None
                continue
            sys.stderr.write(line if line.endswith("\n") else line + "\n")
            if text and not seen["first"]:
                seen["first"] = text

    reader = threading.Thread(target=pump, daemon=True)
    reader.start()
    limit = deadline_s()
    try:
        code = proc.wait(timeout=limit)
    except subprocess.TimeoutExpired:
        jev_gate._kill_group(proc)
        reader.join(timeout=1)
        return _note(argv, "timeout", f"jev: {command} timed out after {limit:g}s; skipped")
    except BaseException:
        jev_gate._kill_group(proc)
        raise
    reader.join(timeout=5)
    if reader.is_alive():
        jev_gate._kill_group(proc)
    if seen["ran"]:
        return code if seen["reported"] is None else seen["reported"]
    first = seen["first"] or f"exit {code}"
    return _note(argv, "failed_to_start", f"jev: {command} could not start (uv): {first}")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in COMMANDS:
        print(f"usage: jev_run.py {{{','.join(COMMANDS)}}} --feature <f> [--json]", file=sys.stderr)
        return 2
    command, rest = argv[0], argv[1:]
    try:
        root = jev_gate._arg(rest, "--root")
        # A config note goes to stderr: stdout is the answer the caller parses.
        with contextlib.redirect_stdout(sys.stderr):
            mode, _ = jev_gate.resolve(Path(root) if root else jev_gate.config_root())
        if mode == "off":
            return _note(rest, "off", f"jev: off — {command} skipped "
                         "(set jev.mode to shadow or enforce to enable)")
        if shutil.which("uv") is None:
            return _note(rest, "uv_missing", f"jev: uv not found — {command} skipped")
        return _launch(command, rest)
    except Exception as exc:  # advisory: the caller falls back, it never fails
        return _note(rest, "launcher_error",
                     f"jev: {command} launcher error ({type(exc).__name__}: {exc}); skipped")


if __name__ == "__main__":
    sys.exit(main())
