"""project: one task attempt x one ``task.usage`` revision -> one validated ``dk.run.v3`` line.

Contract: ``contracts/run-usage-export.md`` (feature 004-context-mode-36, FR-013, FR-014, FR-016),
agreed with dkify-ops run-sync (dk-os #108). The mapping is the brief's table, summarised in the
contract's section 10; every field is selected one by one and no sub-object is copied whole, because
``dk.run.v3`` is ``additionalProperties: false`` (L039).

``export`` prints record lines only on stdout (or writes them to ``--out`` atomically); every
diagnostic and the closing summary go to stderr. It never goes through ``dkify.emit`` (which prints
to stdout and appends to ``events.jsonl``) and writes nothing under ``.dk/``. No path, gate log or
file list from an attempt reaches a record or a diagnostic. [PRIVY] [NOLOG]
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from collections.abc import Iterable
from datetime import datetime, timedelta
from pathlib import Path
from typing import TextIO

from dkify import report, runlog

from . import capture, schema_check, transcript

SCHEMA = "dk.run.v3"
#: ``dk.task-attempt.v1`` outcome -> ``dk.run.v3`` outcome. ``env_failed`` is ``blocked`` because 3.6
#: files a blocker for every one (``taskrun._env_failed``). ``merged`` is not an attempt
#: (``report.attempt_lines`` drops it) and produces no document, so it has no entry.
OUTCOME = {
    "done": "done",
    "gate_failed": "gate_failed",
    "blocked": "blocked",
    "timeout": "timeout",
    "env_failed": "blocked",
    "abandoned": "cancelled",
    "awaiting_merge": "done",
}
#: A gate recorded with ``exit: null`` never ran (``gates.run_one``: a ``changed_only`` gate whose
#: changed files git could not list); it projects as this exit code with ``passed: false`` (A-5).
NEVER_RAN_EXIT = 2

_TOKENS = ("prompt", "completion", "thinking", "cache_read", "cache_write")
_COMPACTION = ("at", "trigger", "tokens_before", "tokens_after", "rereads_after")
_EXTENSION = ("name", "version", "patch_sha")
#: dkify's ``%Y-%m-%dT%H:%M:%S%z`` time (``+0000``): RFC 3339 wants the offset as ``+00:00``.
_DKIFY_TS = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?)([+-])([0-9]{2})([0-9]{2})",
    re.ASCII,
)


def rfc3339(ts: str) -> str:
    """dkify's ``…+0000`` attempt time as RFC 3339 (``…+00:00``), the offset kept as recorded.

    Anything else is returned unchanged: an RFC 3339 time stays valid, and a malformed one is left
    for validation to reject (never repaired into a time nobody recorded).
    """
    m = _DKIFY_TS.fullmatch(ts)
    return f"{m.group(1)}{m.group(2)}{m.group(3)}:{m.group(4)}" if m else ts


def _count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _instant(moment: datetime) -> str:
    micro = moment.microsecond
    spec = "seconds" if micro == 0 else "milliseconds" if micro % 1000 == 0 else "microseconds"
    return moment.isoformat(timespec=spec)


def _times(attempt: dict) -> tuple[object, str | None]:
    """``(ended_at, started_at)``: ``ended_at`` is the attempt's ``ts``, ``started_at`` is
    ``ts - duration_ms``; null when either is missing."""
    ts = attempt.get("ts")
    if ts is None:
        return None, None
    if not isinstance(ts, str):
        return ts, None  # not a time at all: validation names /ended_at
    ended_at = rfc3339(ts)
    end = transcript.parse_ts(ended_at)
    duration = attempt.get("duration_ms")
    if end is None or not _count(duration):
        return ended_at, None
    return ended_at, _instant(end - timedelta(milliseconds=duration))


def _pick(value: object, keys: tuple[str, ...]) -> object:
    """``value`` rebuilt with exactly ``keys`` (absent -> null). A value that is not an object is
    passed through only so validation rejects it: every place this is used requires an object."""
    return {key: value.get(key) for key in keys} if isinstance(value, dict) else value


def _rebuilt(value: object, keys: tuple[str, ...]) -> object:
    """A list of objects, each rebuilt key by key; ``None`` stays ``None`` (not observable)."""
    return [_pick(item, keys) for item in value] if isinstance(value, list) else value


def _gate(entry: object) -> object:
    if not isinstance(entry, dict):
        return entry  # validation names /gates/<i>
    code = entry.get("exit")
    never_ran = code is None
    passed = entry.get("passed")
    if not isinstance(passed, bool):  # a pre-`passed` line: the rule report._gates_green applies
        passed = code == 0
    command = entry.get("command")
    return {
        "name": entry.get("name"),
        # `command` joined the gate entry in 3.6 (FR-002); an attempt recorded before it has none, and
        # dk.run.v3 requires a string here (no null), so "" says "not recorded" without inventing one.
        "command": command if isinstance(command, str) else "",
        "exit_code": NEVER_RAN_EXIT if never_ran else code,
        "elapsed_ms": entry.get("ms"),
        "passed": False if never_ran else passed,
    }


def _files_touched(files: object) -> object:
    if files is None:
        return 0
    return len(files) if isinstance(files, list) else None  # not a list: validation names it


def project_run(attempt: dict, usage: dict) -> dict:
    """The ``dk.run.v3`` document of one attempt line and one of its ``task.usage`` revisions."""
    ended_at, started_at = _times(attempt)
    gates = attempt.get("gates")
    tokens = usage.get("tokens")
    return {
        "schema": SCHEMA,
        "run_id": attempt.get("run_id"),
        "feature": attempt.get("feature"),
        "task_id": attempt.get("task"),
        "attempt": attempt.get("attempt"),
        "command": "dk-swarm" if attempt.get("swarm_run") else "dk-implement",
        "kind": "task",
        "outcome": OUTCOME.get(attempt.get("outcome")),
        "dry_run": False,
        "revision": usage.get("revision"),
        "files_touched_count": _files_touched(attempt.get("files")),
        "gates": [_gate(g) for g in gates] if isinstance(gates, list) else ([] if gates is None else gates),
        "agent": attempt.get("agent"),
        "agent_session_id": attempt.get("agent_session_id"),
        "agent_profile": None,  # always null from dkify adapters (DK-OS 012's dk-os lane filters on it)
        "model_id": usage.get("model_id"),
        "model_alias": attempt.get("model"),  # the alias the attempt ran on; the lane is not a model alias
        "commit_sha": attempt.get("commit"),
        "started_at": started_at,
        "ended_at": ended_at,
        "tokens": _pick(tokens, _TOKENS),
        "compactions": _rebuilt(usage.get("compactions"), _COMPACTION),
        "extensions": _rebuilt(usage.get("extensions"), _EXTENSION),
        "cost_actual_usd": None,  # a subscription session reports no cost
        "cost_estimate_usd": None,
        "cost_is_stale": None,
        "turns": None,
        "parent_run_id": None,
        "result_channel": None,
        "workspace_id": None,  # the transport fills both ids from its `dkify connect` binding
        "repository_id": None,
        "source_revision": None,
        "remote_hash": None,
    }


def line(document: dict) -> str:
    """One NDJSON record: compact JSON, sorted keys, ASCII (so valid UTF-8 on any stream), ``\\n``."""
    return json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n"


def _revision_key(revision: object) -> tuple:
    return (0, revision, "") if _count(revision) else (1, 0, json.dumps(revision, default=str))


def _usage_by_run(project: Path) -> dict[str, list[dict]]:
    by_run: dict[str, list[dict]] = {}
    for row in runlog.read_jsonl(runlog.runs_dir(project) / "events.jsonl"):
        rid = row.get("run_id")
        if row.get("event") == "task.usage" and isinstance(rid, str) and rid:
            by_run.setdefault(rid, []).append(row)
    return by_run


def _scope(project: Path, since: datetime | None, feature: str | None) -> Iterable[dict]:
    """Attempt lines in scope, filtered as ``capture`` filters them (``--since`` on the attempt ``ts``)."""
    for attempt in report.attempt_lines(runlog.attempts(project)):
        if feature is not None and attempt.get("feature") != feature:
            continue
        if since is not None and not ((ts := transcript.parse_ts(attempt.get("ts"))) and ts >= since):
            continue
        yield attempt


def _pointer(ptr: str) -> str:
    return ptr or "(document root)"


def export(project: Path, *, since: str | None = None, feature: str | None = None, out: Path | None = None,
           stdout: TextIO | None = None, stderr: TextIO | None = None) -> int:
    """Print one ``dk.run.v3`` line per attempt x ``task.usage`` revision; 0, 1 or 2 (contract §3)."""
    stdout = sys.stdout if stdout is None else stdout
    stderr = sys.stderr if stderr is None else stderr

    def say(text: str) -> None:
        print(text, file=stderr, flush=True)

    since_at = None
    if since is not None:
        since_at = capture.parse_since(since)
        if since_at is None:
            say(f"export: --since {since!r} is neither YYYY-MM-DD nor an RFC 3339 time")
            return 2
    if out is not None and (not out.parent.is_dir() or out.is_dir()):
        say(f"export: --out {out}: {'is a directory' if out.is_dir() else 'its directory does not exist'}")
        return 2
    try:
        schema = schema_check.load_run_v3()
        schema_check.problems({}, schema)  # checks the schema itself before any attempt is read
    except (OSError, ValueError, schema_check.UnsupportedKeyword) as exc:
        say(f"export: the vendored dk.run.v3 schema cannot be used: {exc}")
        return 2

    usage = _usage_by_run(project)
    pairs: list[tuple[tuple, dict, dict]] = []
    without = 0
    for attempt in _scope(project, since_at, feature):
        rid = attempt.get("run_id")
        if not (isinstance(rid, str) and rid):
            say(f"warning: attempt {attempt.get('task')} ({attempt.get('feature')}) has no run_id; "
                "it cannot be joined to a task.usage record")
            without += 1
            continue
        # The join key is run_id. A swarm's setup-failure lines share the swarm's run id across tasks,
        # so a revision also has to be this attempt's task, or one task's usage would land on another.
        revisions: dict[object, dict] = {}
        for row in usage.get(rid, ()):
            if row.get("task") != attempt.get("task"):
                continue
            key = json.dumps(row.get("revision"), default=str)
            if key in revisions:  # two captures raced: one line per revision, the first one recorded
                say(f"warning: {rid} revision {row.get('revision')}: more than one task.usage record; "
                    "exporting the first")
                continue
            revisions[key] = row
        if not revisions:
            without += 1
            continue
        end = transcript.parse_ts(attempt.get("ts"))
        for row in revisions.values():
            order = (end is None, end.timestamp() if end else 0.0, rid, _revision_key(row.get("revision")))
            pairs.append((order, attempt, row))
    pairs.sort(key=lambda pair: pair[0])

    lines: list[str] = []
    cohort_unknown = invalid = 0
    for _, attempt, row in pairs:
        rid, rev, task = attempt["run_id"], row.get("revision"), attempt.get("task")
        if row.get("extensions") is None:
            cohort_unknown += 1
            say(f"withheld {rid} revision {rev} ({task}): cohort-unknown; the session's main transcript "
                "cannot be read, so whether Context Mode was loaded cannot be proved")
            continue
        document = project_run(attempt, row)
        problem = schema_check.first_problem(document, schema)
        if problem is not None:
            invalid += 1
            say(f"withheld {rid} revision {rev} ({task}): invalid at {_pointer(problem[0])}: {problem[1]}")
            continue
        lines.append(line(document))

    if out is None:
        try:
            stdout.write("".join(lines))
            stdout.flush()
        except BrokenPipeError:
            pass
    else:
        code = _write_atomic(out, "".join(lines).encode("utf-8"))
        if code is not None:
            say(f"export: --out {out}: {code}")
            return 2
    withheld = cohort_unknown + invalid
    say(f"exported {len(lines)}, withheld {withheld} (cohort-unknown: {cohort_unknown}, invalid: {invalid}), "
        f"without usage {without}")
    return 1 if withheld else 0


def _write_atomic(target: Path, data: bytes) -> str | None:
    """``data`` to a temp file beside ``target``, then ``os.replace``: never half-written. The error, or None."""
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            os.fchmod(fh.fileno(), 0o644)
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
    except OSError as exc:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return str(exc)
    return None
