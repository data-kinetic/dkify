"""The Context Mode replay harness (built by T026) and its compaction recorder (002-context-mode-36 T025; AD-5).

The recorder is a port of 3.0's `dkify.runtime.compaction` recorder half. A headless Claude run can compact
its context mid-task; the replay appends one line per compaction event to `<run>/compaction-events.jsonl`
so the matrix can report `bailed_attempts` (a PreCompact that never reached a `SessionStart` with source
`compact`).

The recorder lives ONLY in the replay's per-run settings file, merged in through
`wiring.settings(..., extra_hooks=...)`. It is never written to a project file: every interactive session
in a project loads those (AD-5).

`HOOK_SCRIPT` is stdlib only and runs as `<sys.executable> -I -c <HOOK_SCRIPT> <events_path>`; `-I` keeps the
target repo's cwd off `sys.path`. It keeps the event name, trigger, source, session id, transcript path and
its own UTC timestamp, and drops everything else at the source (`custom_instructions` is user-written text).
Values are written as received. It always exits 0 and writes nothing to stdout or stderr: a failing hook can
block a compaction, and a `SessionStart` hook's stdout is added to the model's context.
"""

from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path
from typing import Any

#: Stdlib only, no dkify import, exits 0 whatever stdin holds. argv[1] is the events file. One `os.write`
#: per event on an `O_APPEND` descriptor, so concurrent hooks cannot interleave a line.
HOOK_SCRIPT = """\
import sys
try:
    import json, os
    from datetime import datetime, timezone
    payload = json.loads(sys.stdin.read())
    if isinstance(payload, dict):
        line = {k: payload[k] for k in ("hook_event_name", "trigger", "source",
                                         "session_id", "transcript_path") if k in payload}
        line["at"] = datetime.now(timezone.utc).isoformat()
        data = (json.dumps(line, ensure_ascii=True) + "\\n").encode("ascii")
        fd = os.open(sys.argv[1], os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, data)
        finally:
            os.close(fd)
except BaseException:
    pass
sys.exit(0)
"""

#: (hook event, matcher). `SessionStart` fires on startup/resume/clear too; only the `compact` source marks a
#: completed compaction, so the matcher filters the rest out.
HOOK_EVENTS: tuple[tuple[str, str], ...] = (
    ("PreCompact", ""),
    ("PostCompact", ""),
    ("SessionStart", "compact"),
)

EVENTS_NAME = "compaction-events.jsonl"


def events_path(run_dir: Path | str) -> Path:
    """Where a run's recorder appends, given the run dir."""
    return Path(run_dir) / EVENTS_NAME


def recorder_command(events_path: Path | str) -> str:
    """The shell command for one recorder hook. Every part is quoted: paths contain spaces."""
    return " ".join((
        shlex.quote(sys.executable), "-I", "-c", shlex.quote(HOOK_SCRIPT),
        shlex.quote(str(events_path)),
    ))


def settings_fragment(events_path: Path | str) -> dict[str, Any]:
    """The `hooks` block that records compaction events to `events_path`; a fresh dict each call."""
    command = recorder_command(events_path)
    return {"hooks": {
        event: [{"matcher": matcher, "hooks": [{"type": "command", "command": command}]}]
        for event, matcher in HOOK_EVENTS
    }}


def read_events(path: Path | str) -> dict[str, int]:
    """Count a run's compaction events: `attempts` (PreCompact), `completed` (SessionStart, source compact),
    `bailed` (attempts without a completion, never negative). Torn or malformed lines are dropped."""
    attempts = completed = 0
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    for raw in text.splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(line, dict):
            continue
        name = line.get("hook_event_name")
        if name == "PreCompact":
            attempts += 1
        elif name == "SessionStart" and line.get("source") == "compact":
            completed += 1
    return {"attempts": attempts, "completed": completed, "bailed": max(attempts - completed, 0)}
