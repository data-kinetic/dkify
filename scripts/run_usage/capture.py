"""capture: one ``task.usage`` record (``dk.task-usage.v1``) per attempt, appended through ``dkify.emit``.

Contract: ``contracts/task-usage.md`` (feature 004-context-mode-36, FR-009–FR-012, SC-001).
This module composes ``transcript``; it never opens ``events.jsonl`` itself (rule 11: the one
writer is ``dkify.emit.event``) and no path, command or text from a transcript enters a record
(rule 10). [PRIVY] [NOLOG]
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from datetime import date, datetime, timezone
from pathlib import Path

from dkify import emit, report, runlog

from . import transcript

SCHEMA = "dk.task-usage.v1"
USAGE_BASIS = "api-messages; compaction calls not included"
_NULL_TOKENS = {"prompt": None, "completion": None, "thinking": None, "cache_read": None, "cache_write": None}


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat()


def measure(project: Path, attempt: dict, *, root: Path, opener: Callable = open) -> dict:
    """The ``task.usage`` record body of one attempt (everything but ``ts``/``event``/``message``)."""
    sid = attempt.get("agent_session_id")
    sid = sid if isinstance(sid, str) and sid else None
    window = transcript.attempt_window(attempt)
    extensions, context_mode, warning = transcript.cohort(
        sid, root, transcript.read_request(project, sid) if sid else None, opener=opener)

    record: dict = {
        "schema": SCHEMA,
        "revision": 1,
        "run_id": attempt.get("run_id"),
        "feature": attempt.get("feature"),
        "task": attempt.get("task"),
        "attempt": attempt.get("attempt"),
        "agent": attempt.get("agent"),
        "agent_session_id": sid,
        "context": None,
        "claude_version": None,
        "window": {"started_at": _iso(window[0]), "ended_at": _iso(window[1])} if window else None,
        "model_id": None,
        "models": None,
        "messages": None,
        "tokens": dict(_NULL_TOKENS),
        "usage_source": "transcript",
        "usage_basis": USAGE_BASIS,
        "compactions": None,
        "extensions": extensions,
        "context_mode": context_mode,
        "unmeasured": None,
    }

    reason = _locate(record, sid, window, root, opener, attempt)
    if reason:
        record["unmeasured"] = reason
    record["_warning"] = warning  # stripped by the caller; never reaches the log
    return record


def _locate(record: dict, sid: str | None, window, root: Path, opener: Callable, attempt: dict) -> str | None:
    """Fill the measured fields of ``record`` in place; the reason it cannot, or None."""
    if sid is None:
        return "no-session-id"
    if window is None:
        return "transcript-missing"
    main_files, sub_files = transcript.session_files(root, sid)
    files = main_files + sub_files
    if not files:
        return "transcript-missing"
    task = attempt.get("task")
    readable = False
    for path in files:
        try:
            with opener(path, encoding="utf-8", errors="replace"):
                readable = True
                break
        except OSError:
            continue
    if not readable:
        return "transcript-missing"
    found = transcript.find_verify_file(files, task if isinstance(task, str) else "", window, opener)
    if found is None:
        return "verify-call-not-found"
    path, context = found
    try:
        lines = transcript.read_lines(path, opener)
    except OSError:
        return "transcript-missing"
    main = context == "session"
    used = transcript.usage(lines, window, main=main)
    if used["messages"] == 0:
        return "window-empty"
    record.update(
        context=context,
        claude_version=used["claude_version"],
        model_id=used["model_id"],
        models=used["models"],
        messages=used["messages"],
        tokens=used["tokens"],
        compactions=transcript.measure_compactions(lines, window, main=main),
    )
    return None


def _human(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.0f}k"
    return str(n)


def _count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _message(record: dict) -> str:
    task = record["task"]
    if record["unmeasured"]:
        return f"{task} usage: unmeasured ({record['unmeasured']})"
    t = record["tokens"]
    parts = [t["prompt"], t["cache_read"], t["cache_write"]]
    total = _human(sum(parts)) if all(_count(p) for p in parts) else "unknown"
    prompt = _human(t["prompt"]) if _count(t["prompt"]) else "unknown"
    completion = _human(t["completion"]) if _count(t["completion"]) else "unknown"
    n = len(record["compactions"])
    return (f"{task} usage: {total} input ({prompt} uncached), {completion} output, "
            f"{n} compaction{'' if n == 1 else 's'}")


def parse_since(text: str) -> datetime | None:
    """A bare ``YYYY-MM-DD`` is its UTC midnight; else an RFC 3339 instant; None when neither."""
    try:
        day = date.fromisoformat(text)
    except ValueError:
        return transcript.parse_ts(text)
    return datetime(day.year, day.month, day.day, tzinfo=timezone.utc)


def _events(project: Path) -> list[dict]:
    rows = runlog.read_jsonl(runlog.runs_dir(project) / "events.jsonl")
    return [r for r in rows if r.get("event") == "task.usage"]


def capture(project: Path, *, since: str | None = None, feature: str | None = None,
            session: str | None = None, recompute: bool = False, env: Mapping[str, str] | None = None) -> int:
    """Append a ``task.usage`` per attempt in scope (idempotent per ``run_id``); 0, 1 or 2."""
    environ = os.environ if env is None else env
    if environ.get("DKIFY_NO_EVENTS"):
        emit.warn("DKIFY_NO_EVENTS is set: emit would drop the usage records silently; unset it and run again")
        return 2
    since_at = None
    if since is not None:
        since_at = parse_since(since)
        if since_at is None:
            emit.warn(f"--since {since!r} is neither YYYY-MM-DD nor an RFC 3339 time")
            return 2

    root = transcript.projects_root(environ)
    scope = []
    for attempt in report.attempt_lines(runlog.attempts(project)):
        if feature is not None and attempt.get("feature") != feature:
            continue
        if session is not None and attempt.get("agent_session_id") != session:
            continue
        if since_at is not None and not ((ts := transcript.parse_ts(attempt.get("ts"))) and ts >= since_at):
            continue
        if not attempt.get("run_id"):
            emit.warn(f"attempt {attempt.get('task')} has no run_id; it cannot be keyed and is skipped")
            continue
        scope.append(attempt)

    revisions: dict[str, int] = {}
    for row in _events(project):
        rid, rev = row.get("run_id"), row.get("revision")
        if isinstance(rid, str) and _count(rev):
            revisions[rid] = max(revisions.get(rid, 0), rev)

    code = 0
    if session is not None and not scope:
        emit.warn(f"no attempt in this project carries session {session}")
        code = 1

    measured = 0
    unmeasured: dict[str, int] = {}
    warnings = 0
    done: set[str] = set()
    for attempt in scope:
        rid = attempt["run_id"]
        if rid in revisions and not recompute:
            continue
        record = measure(project, attempt, root=root)
        warning = record.pop("_warning")
        record["revision"] = revisions.get(rid, 0) + 1
        emit.event("task.usage", _message(record), **record)
        done.add(rid)
        if record["unmeasured"]:
            unmeasured[record["unmeasured"]] = unmeasured.get(record["unmeasured"], 0) + 1
        else:
            measured += 1
        if warning:
            warnings += 1
            emit.warn(warning, run_id=rid, session=record["agent_session_id"])
        cm = record["context_mode"]
        if cm and cm.get("requested") and not cm.get("loaded"):
            code = 1

    after = {r.get("run_id") for r in _events(project)}
    without = sum(1 for a in scope if a["run_id"] not in after)
    detail = ", ".join(f"{reason}: {n}" for reason, n in sorted(unmeasured.items()))
    emit.result(
        {"measured": measured, "unmeasured": unmeasured, "without_usage": without, "warnings": warnings},
        f"measured {measured}, unmeasured {sum(unmeasured.values())}"
        f"{f' ({detail})' if detail else ''}, without usage {without}",
    )
    return code


def show(project: Path, *, run: str | None = None) -> int:
    """The latest revision per ``run_id`` (or of one run): a human line each, or the records as JSON."""
    latest: dict[str, dict] = {}
    for row in _events(project):
        rid = row.get("run_id")
        if not isinstance(rid, str) or (run is not None and rid != run):
            continue
        if rid not in latest or (row.get("revision") or 0) >= (latest[rid].get("revision") or 0):
            latest[rid] = row
    records = list(latest.values())
    if run is not None and not records:
        emit.warn(f"no task.usage record for run {run}")
        return 1
    if emit.JSON:
        emit.result({"records": records})
    else:
        for row in records:
            emit.say(f"{row.get('run_id')} r{row.get('revision')}: {row.get('message', '')}")
    return 0
