"""Compaction capture for headless Claude runs — the recorder half. [ZVAL] [LOUD] [TYPED] [PRIVY] [NOLOG]

A headless `claude -p` run can compact its context mid-task, and nothing on the record said
so. Every headless Claude run is therefore given a per-run settings file (`--settings
<run>/claude-settings.json`, B9) whose hooks append one line per compaction event to
`<run>/compaction-events.jsonl`. Contract: `.dk/specs/017-run-v3-context-mode/contracts/
compaction-events.md`.

WHY AN INLINE SCRIPT, NOT `dkify` AS THE HOOK

The hook runs under whatever interpreter and cwd Claude Code gives it, in a target repo whose
venv may not have dkify at all (FR-009). So `HOOK_SCRIPT` is stdlib only, run as
`<sys.executable> -I -c <HOOK_SCRIPT> <events_path>`. `-I` keeps the target repo's cwd off
`sys.path`, so a `json.py` sitting in that checkout is never imported by the recorder.

WHAT IT KEEPS

The event name, the trigger (PreCompact/PostCompact) or source (SessionStart), the session id,
the transcript path, and its own UTC timestamp. Everything else — `custom_instructions` first
of all, which is user-written text — is dropped at the source, so it never reaches disk.
Values are written as received: validation is the reader's job (FR-014), and a recorder that
"fixed" a value would hide the malformed line the reader must report.

WHY IT ALWAYS EXITS 0, SILENTLY

A hook that fails or exits 2 can block a compaction, and a `SessionStart` hook's stdout is
added to the model's context. The recorder must never do either, so the whole body sits in
`try/except BaseException` and writes nothing to stdout or stderr.

These hooks belong in the per-run file ONLY. Never `CLAUDE_SETTINGS` or `scaffold_extras`:
those reach every interactive session in every scaffolded project (FR-008).
"""

from __future__ import annotations

import shlex
import sys
from pathlib import Path
from typing import Any

#: The recorder. Stdlib only, no dkify import, exits 0 whatever stdin holds. argv[1] is the
#: events file. One `os.write` per event on an `O_APPEND` descriptor, so concurrent hooks
#: cannot interleave a line.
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

#: (hook event, matcher). `SessionStart` fires on startup/resume/clear too; only the
#: `compact` source marks a completed compaction, so the matcher filters the rest out.
HOOK_EVENTS: tuple[tuple[str, str], ...] = (
    ("PreCompact", ""),
    ("PostCompact", ""),
    ("SessionStart", "compact"),
)


def recorder_command(events_path: Path | str) -> str:
    """The shell command for one recorder hook. Every part is quoted: paths contain spaces."""
    return " ".join((
        shlex.quote(sys.executable), "-I", "-c", shlex.quote(HOOK_SCRIPT),
        shlex.quote(str(events_path)),
    ))


def settings_fragment(events_path: Path | str) -> dict[str, Any]:
    """The `hooks` block that records compaction events to `events_path`.

    A fresh dict each call, so a caller merging Context Mode's hooks in (C8) cannot mutate
    another run's fragment.
    """
    command = recorder_command(events_path)
    return {"hooks": {
        event: [{"matcher": matcher, "hooks": [{"type": "command", "command": command}]}]
        for event, matcher in HOOK_EVENTS
    }}
