"""The local record of work: `.dk/runs/tasks.jsonl` (one line per task attempt, success or
failure) and `.dk/runs/<run_id>/` (logs and the capture bundle).

Two readers: `dkify report review` (what failed, vs what Jev said) and the dashboard.
dkify-ops syncs the same lines to DK-OS. The line shape is `dk.task-attempt.v1`, pinned
by tests/fixtures/task-attempt.v1.json — add fields, never rename or remove them.
"""

from __future__ import annotations

import json
import os
import secrets
import time
from pathlib import Path

SCHEMA = "dk.task-attempt.v1"
OUTCOMES = ("done", "gate_failed", "blocked", "env_failed", "timeout", "abandoned", "awaiting_merge", "merged")


def runs_dir(project: Path) -> Path:
    return project / ".dk" / "runs"


def new_run_id() -> str:
    return time.strftime("%Y%m%dT%H%M%S") + "-" + secrets.token_hex(3)


def run_dir(project: Path, run_id: str) -> Path:
    path = runs_dir(project) / run_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def record_attempt(project: Path, **fields: object) -> dict:
    """Append one attempt. Required: feature, task, outcome. Everything else is optional."""
    missing = [k for k in ("feature", "task", "outcome") if k not in fields]
    if missing:
        raise ValueError(f"task attempt missing {missing}")
    if fields["outcome"] not in OUTCOMES:
        raise ValueError(f"unknown outcome {fields['outcome']!r}")
    line = {"schema": SCHEMA, "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **fields}
    path = runs_dir(project) / "tasks.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(line, default=str, ensure_ascii=False) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    return line


def attempts(project: Path, feature: str | None = None) -> list[dict]:
    path = runs_dir(project) / "tasks.jsonl"
    if not path.is_file():
        return []
    found = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            continue  # a torn last line after a crash; never fatal
        if feature is None or line.get("feature") == feature:
            found.append(line)
    return found


def latest_by_task(project: Path, feature: str) -> dict[str, dict]:
    latest: dict[str, dict] = {}
    for line in attempts(project, feature):
        latest[line["task"]] = line
    return latest
