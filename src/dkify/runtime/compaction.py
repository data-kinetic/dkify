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

THE READER HALF (B8)

`read_compactions` turns the events file and the session log into `Run.compactions` and
`result.compaction`. The transcript is authoritative for what completed: one entry per
`system`/`compact_boundary` line. The hook events count attempts, and stand in for the
transcript only when it cannot be read. `count_rereads` adds `rereads_after` through
DKOSPLAT-87's `tool_calls` and the `files_read` helper `score_run` uses, so this module has
no `tool_use` parser of its own (amendment X-2, `[NODUP]`). Paths stay in memory: only
timestamps, triggers and integers leave either function (FR-013).
"""

from __future__ import annotations

import json
import shlex
import sys
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple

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


#: The events file's name in the run dir. The settings file (`build`) and the reader at
#: close (`_await_agent`) both find it through `events_path`.
EVENTS_NAME = "compaction-events.jsonl"


def events_path(run_dir: Path) -> Path:
    """Where a run's recorder appends, given the run dir (`spec.result_path.parent`)."""
    return Path(run_dir) / EVENTS_NAME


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


# -- the reader (B8) --------------------------------------------------------------------------

TRIGGERS = frozenset({"auto", "manual"})
_EVENTS = frozenset({"PreCompact", "PostCompact", "SessionStart"})


class Dropped(NamedTuple):
    """A malformed line, by file and 1-based line number. Never its content. [NOLOG]"""

    file: str   # "events" | "transcript"
    line: int


class CompactionCapture(NamedTuple):
    """What `read_compactions` observed.

    `compactions` is `None` when nothing was observable (no valid hook event and no
    readable transcript), and `summary` is then `None` too: `result.compaction` is absent.
    `[]` means observed, and none completed. `dropped` feeds one `compaction_event_dropped`
    note per line (FR-014).
    """

    compactions: list[dict[str, Any]] | None
    summary: dict[str, Any] | None
    dropped: tuple[Dropped, ...]


def _instant(value: Any) -> datetime | None:
    """A timezone-aware ISO-8601 string, or None. A naive one is malformed (FR-014)."""
    if not isinstance(value, str):
        return None
    try:
        at = datetime.fromisoformat(value)
    except ValueError:
        return None
    return at if at.tzinfo is not None else None


def _count(value: Any) -> tuple[bool, int | None]:
    """(valid, value) for a token count: an int >= 0, or absent/null for unknown."""
    if value is None:
        return True, None
    if type(value) is int and value >= 0:
        return True, value
    return False, None


def _start(started_at: datetime | str | None) -> datetime | None:
    if isinstance(started_at, str):
        started_at = datetime.fromisoformat(started_at)
    if isinstance(started_at, datetime) and started_at.tzinfo is None:
        return started_at.replace(tzinfo=UTC)   # the ledger's clock is UTC
    return started_at


def _events(events_path: Path | str | None, dropped: list[Dropped]) -> list[dict[str, Any]]:
    """The valid hook events, in the order they were appended. Malformed lines are dropped
    with their number. A SessionStart whose source is not `compact` is not a compaction
    and is skipped without a note."""
    if events_path is None:
        return []
    try:
        text = Path(events_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    events = []
    for number, raw in enumerate(text.splitlines(), 1):
        if not raw.strip():
            continue
        try:
            line = json.loads(raw)
        except ValueError:
            line = None
        name = line.get("hook_event_name") if isinstance(line, dict) else None
        at = _instant(line.get("at")) if isinstance(line, dict) else None
        if name not in _EVENTS or at is None or any(
                key in line and not isinstance(line[key], str)
                for key in ("session_id", "transcript_path", "source")):
            dropped.append(Dropped("events", number))
            continue
        if name == "SessionStart":
            if not isinstance(line.get("source"), str):
                dropped.append(Dropped("events", number))
            elif line["source"] == "compact":
                events.append({"name": name, "at": at, "line": number,
                               "transcript_path": line.get("transcript_path")})
            continue
        if line.get("trigger") not in TRIGGERS:
            dropped.append(Dropped("events", number))
            continue
        events.append({"name": name, "at": at, "line": number, "trigger": line["trigger"],
                       "transcript_path": line.get("transcript_path")})
    return events


def _boundaries(path: Path, dropped: list[Dropped]) -> list[dict[str, Any]] | None:
    """The main conversation's `compact_boundary` lines in one session log, validated.
    None when the log cannot be read. Every other line is skipped unparsed beyond its type:
    a summary, a message or a `tool_use` never leaves this loop. [PRIVY]"""
    found = []
    try:
        with path.open(encoding="utf-8", errors="replace") as fh:
            for number, raw in enumerate(fh, 1):
                if "compact_boundary" not in raw:
                    continue
                try:
                    line = json.loads(raw)
                except ValueError:
                    dropped.append(Dropped("transcript", number))   # a truncated boundary
                    continue
                if (not isinstance(line, dict) or line.get("type") != "system"
                        or line.get("subtype") != "compact_boundary"):
                    continue
                if line.get("isSidechain"):
                    continue   # a subagent's own context, as `tool_calls` excludes it
                meta = line.get("compactMetadata")
                meta = meta if isinstance(meta, dict) else {}
                at = _instant(line.get("timestamp"))
                ok_before, before = _count(meta.get("preTokens"))
                ok_after, after = _count(meta.get("postTokens"))
                if at is None or meta.get("trigger") not in TRIGGERS or not (ok_before and ok_after):
                    dropped.append(Dropped("transcript", number))
                    continue
                found.append({"at": at, "trigger": meta["trigger"],
                              "tokens_before": before, "tokens_after": after})
    except OSError:
        return None
    return found


def _entry(at: datetime, trigger: str, before: int | None, after: int | None) -> dict[str, Any]:
    """A `Compaction` (data-model §4). `rereads_after` is null until `count_rereads` says."""
    return {"at": at.isoformat(), "trigger": trigger, "tokens_before": before,
            "tokens_after": after, "rereads_after": None}


def read_compactions(events_path: Path | str | None, transcript_paths: Iterable[Path | str],
                     started_at: datetime | str | None) -> CompactionCapture:
    """The run's completed compactions, at or after `started_at` (FR-010, FR-011, FR-014).

    The transcript is the session log a valid hook event names (`transcript_path`), else
    `transcript_paths` (the caller's `ClaudeIntegration.session_logs`, `[]` when that
    raised `Unmeasured`). A named log that cannot be read falls through to the others.
    When one is readable, its boundaries are the entries and the source is `transcript`.
    When none is, each `SessionStart(source=compact)` is one, with the trigger of the
    `PreCompact`/`PostCompact` before it and null token counts: the source is `hooks`.
    One with no trigger before it cannot be written validated, so it is dropped. With
    neither, `compactions` is None, never `[]`.

    `attempts` counts valid `PreCompact` lines. `PreCompact` fires before a compaction that
    may still bail, so it is never an entry. Never raises on content: a malformed line is
    dropped and reported by number.
    """
    start = _start(started_at)
    dropped: list[Dropped] = []
    events = [e for e in _events(events_path, dropped) if start is None or e["at"] >= start]
    attempts = sum(1 for e in events if e["name"] == "PreCompact")

    named = list(dict.fromkeys(Path(e["transcript_path"]) for e in events
                               if e["transcript_path"]))
    readable, seen = False, set()
    boundaries = []
    for group in (named, [Path(p) for p in transcript_paths]):
        for path in group:
            found = _boundaries(path, dropped)
            if found is None:
                continue
            readable = True
            for boundary in found:
                key = tuple(boundary.values())   # one session under two project dirs
                if key not in seen and (start is None or boundary["at"] >= start):
                    seen.add(key)
                    boundaries.append(boundary)
        if readable:
            break
    if readable:
        boundaries.sort(key=lambda b: b["at"])
        compactions = [_entry(b["at"], b["trigger"], b["tokens_before"], b["tokens_after"])
                       for b in boundaries]
        source = "transcript"
    elif events:
        compactions, trigger = [], None
        for event in events:
            if event["name"] != "SessionStart":
                trigger = event["trigger"]
            elif trigger is None:
                dropped.append(Dropped("events", event["line"]))
            else:
                compactions.append(_entry(event["at"], trigger, None, None))
                trigger = None
        source = "hooks"
    else:
        return CompactionCapture(None, None, tuple(dropped))
    summary = {"attempts": attempts, "completed": len(compactions), "source": source}
    return CompactionCapture(compactions, summary, tuple(dropped))


def count_rereads(integration: Any, record: dict[str, Any], project_root: Path,
                  boundaries: Sequence[str | datetime | None]) -> list[int | None]:
    """`rereads_after` per boundary (FR-012, amendment X-2).

    For a boundary at B: the distinct files read in `[run start, B]` that are read again
    in `[B, run end]`, from `integration.tool_calls` with the record's window cut at B and
    the `files_read` set `score_run` counts. A file counts once whatever its ranges.

    `Unmeasured` or `UnsupportedInvocation` from any call, or a log that cannot be opened,
    makes every entry None: unknown, never 0. A None boundary (an entry recovered from hook
    events alone) is None without a call. Only the integers leave. [PRIVY] [NODUP]
    """
    from dkify.agents.runtime import Unmeasured, UnsupportedInvocation, files_read

    counts: list[int | None] = []
    try:
        for boundary in boundaries:
            if boundary is None:
                counts.append(None)
                continue
            at = boundary.isoformat() if isinstance(boundary, datetime) else boundary
            before = files_read(integration.tool_calls({**record, "ended_at": at}, project_root))
            after = files_read(integration.tool_calls({**record, "started_at": at}, project_root))
            counts.append(len(before & after))
    except (Unmeasured, UnsupportedInvocation, OSError):
        return [None] * len(boundaries)
    return counts
