"""Everything dkify prints goes through here: human lines, or NDJSON with --json.

Principle 2: the CLI emits, it never hides. Every event is also appended to
`.dk/runs/events.jsonl` when the command runs inside a dkify project.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

JSON = False  # set once by the CLI from --json
_project: Path | None = None
_warned = False  # one warning per process when events.jsonl cannot be appended


def configure(*, json_mode: bool, project: Path | None) -> None:
    global JSON, _project
    JSON = json_mode
    _project = project


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def event(kind: str, message: str = "", /, *, log: bool = True, **data: object) -> None:
    """One state change. Printed as a human line (or NDJSON) and logged to events.jsonl."""
    record = {"ts": _now(), "event": kind, **data}
    if message:
        record["message"] = message
    if JSON:
        print(json.dumps(record, default=str), flush=True)
    elif message:
        print(message, flush=True)
    if log:
        _append_event(record)


def say(message: str) -> None:
    """Human-only line (suppressed in --json mode)."""
    if not JSON:
        print(message, flush=True)


def warn(message: str, **data: object) -> None:
    if JSON:
        print(json.dumps({"ts": _now(), "event": "warning", "message": message, **data}), flush=True)
    else:
        print(f"warning: {message}", file=sys.stderr, flush=True)


def result(payload: dict, human: str | None = None) -> None:
    """The final answer of a command. JSON mode prints the payload; human mode prints `human`."""
    if JSON:
        print(json.dumps({"event": "result", **payload}, default=str), flush=True)
    elif human is not None:
        print(human, flush=True)


def append_line(path: Path, text: str, sync: bool = False) -> None:
    """ONE write of `text` + newline on an O_APPEND fd: concurrent writers never tear a line."""
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        if (n := os.write(fd, data := (text + "\n").encode("utf-8"))) != len(data):  # a short write is a torn line: loud
            raise OSError(f"short write to {path}: {n} of {len(data)} bytes")
        os.fsync(fd) if sync else None
    finally:
        os.close(fd)


def _append_event(record: dict) -> None:
    if _project is None or os.environ.get("DKIFY_NO_EVENTS"):
        return
    runs = _project / ".dk" / "runs"
    if not (_project / ".dk").is_dir():
        return
    try:
        runs.mkdir(parents=True, exist_ok=True)
        append_line(runs / "events.jsonl", json.dumps(record, default=str))
    except OSError as exc:  # never break the command, never lose lines silently (#484's failure class)
        global _warned
        if not _warned:
            _warned = True
            print(f"warning: could not append to {runs / 'events.jsonl'} ({exc.strerror or exc}): events after "
                  "this are not recorded; fix the path's permissions", file=sys.stderr, flush=True)
