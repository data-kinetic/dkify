"""The per-task ledger: one tick file per verification, folded once by the host (#936).

    .dk/specs/<feature>/memory/ticks/<TASK>.json
    {"schema": "dk.task-tick.v1", "ts": "2026-10-29T12:00:00+0000",
     "feature": "012-auth", "task": "T004", "attempt": 2, "lane": "mid",
     "model": "mid", "agent": "claude", "run_id": "20261029T120000-abc123",
     "files": ["src/auth.py", "tests/test_auth.py"]}

Two tasks run concurrently — one worktree + one agent each, as `dkify swarm`
does — and both call `task verify`. Each verify writing its own row into the
shared `tasks.md` made the two otherwise clean lane commits conflict on exactly
that file. A tick file is the task's own path: two lanes never write the same
file, and it travels with the lane's branch through the merge.

The fold into `tasks.md` is the host's job (`swarm merge`, `heal --apply`):
`fold()` ticks every task a tick names, and only once. A row already ticked is
left untouched, so two ticks for one task fold one row, and an older dkify that
still ticks `tasks.md` inside its lane keeps working — the merge keeps the
target's copy of the file and `fold()` takes the lane's own ids as well.

A tick cannot carry the sha of the commit that contains it: a commit cannot
name its own hash. The commit of a task is the `commit` of its
`dk.task-attempt.v1` line in `.dk/runs/tasks.jsonl` (mirrored into the host at
merge); `run_id` and `attempt` in the tick are the join keys to it. The fold
therefore only needs the ids.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Iterable

from dkify import runlog

SCHEMA = "dk.task-tick.v1"


def ticks_dir(spec_dir: Path) -> Path:
    return spec_dir / "memory" / "ticks"


def tick_path(spec_dir: Path, task_id: str) -> Path:
    return ticks_dir(spec_dir) / f"{task_id}.json"


def write_tick(spec_dir: Path, task_id: str, **fields: object) -> Path:
    """Write this task's tick (temp file, then rename). One file per task, overwritten:
    a second verify for the same task replaces the tick instead of adding one."""
    path = tick_path(spec_dir, task_id)
    doc = {"schema": SCHEMA, "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "feature": spec_dir.name, "task": task_id}
    doc.update({k: v for k, v in fields.items() if v is not None})
    runlog.write_json(path, doc)
    return path


def read(spec_dir: Path) -> list[dict]:
    """Every tick in the feature's memory, in task-id order; a torn or foreign file is skipped."""
    found = []
    for path in sorted(ticks_dir(spec_dir).glob("*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict) and isinstance(doc.get("task"), str) and doc["task"]:
            found.append(doc)
    return sorted(found, key=lambda d: (len(d["task"]), d["task"]))


def fold(spec_dir: Path, tasks_md: Path, tids: Iterable[str] = ()) -> list[str]:
    """Tick every task a tick names, plus `tids` (what an older build ticked in its lane), once.
    Returns the ids newly ticked: a row already ticked is a no-op, so folding twice folds one row."""
    from dkify import tasks

    ids = {row["task"] for row in read(spec_dir)} | {t for t in tids if t}
    ordered = sorted(ids, key=lambda t: (len(t), t))
    return [t for t in ordered if tasks.tick(tasks_md, t)]
