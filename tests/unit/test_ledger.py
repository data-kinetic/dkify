"""#936: a verification writes one tick file for its own task, and the host folds the ticks into
`tasks.md` once. The fold reproduces exactly the row the old in-lane tick wrote."""

from __future__ import annotations

import json
from pathlib import Path

from dkify import ledger, runlog

FEATURE = "001-demo"
TASKS = "# Tasks\n\n## Phase 1 — Core\n\n- [ ] T001 Add a — `a.py`\n- [ ] T002 Add b — `b.py`\n"


def make_feature(tmp_path: Path) -> Path:
    spec = tmp_path / ".dk" / "specs" / FEATURE
    spec.mkdir(parents=True)
    (spec / "tasks.md").write_text(TASKS, encoding="utf-8")
    return spec


def test_a_tick_is_one_file_per_task_and_never_the_ledger(tmp_path: Path) -> None:
    spec = make_feature(tmp_path)
    tasks_md = spec / "tasks.md"
    before = tasks_md.read_bytes()
    path = ledger.write_tick(spec, "T001", attempt=2, run_id="20261029T120000-abc123", base="a" * 40,
                             lane="mid", model="premium", agent="claude", files=["a.py"])
    assert path == spec / "memory" / "ticks" / "T001.json"
    doc = json.loads(path.read_text())
    assert doc["schema"] == ledger.SCHEMA and doc["feature"] == FEATURE and doc["task"] == "T001"
    assert (doc["attempt"], doc["run_id"], doc["lane"], doc["model"], doc["agent"]) == (
        2, "20261029T120000-abc123", "mid", "premium", "claude")
    assert doc["files"] == ["a.py"] and doc["base"] == "a" * 40 and doc["ts"]
    ledger.write_tick(spec, "T001", attempt=3)  # a retry replaces the task's tick, never adds a second
    assert [row["attempt"] for row in ledger.read(spec)] == [3]
    assert tasks_md.read_bytes() == before


def test_a_broken_tick_is_skipped_not_fatal(tmp_path: Path) -> None:
    spec = make_feature(tmp_path)
    ledger.write_tick(spec, "T001", attempt=1)
    (ledger.ticks_dir(spec) / "T002.json").write_text("{not json")
    assert [row["task"] for row in ledger.read(spec)] == ["T001"]
    assert ledger.fold(spec, spec / "tasks.md") == ["T001"]


def test_the_fold_writes_the_row_the_old_path_wrote(tmp_path: Path) -> None:
    """Byte for byte the ledger the pre-#936 tick produced: the checkbox and nothing else."""
    spec = make_feature(tmp_path)
    tasks_md = spec / "tasks.md"
    ledger.write_tick(spec, "T001", attempt=1)
    assert ledger.fold(spec, tasks_md) == ["T001"]
    assert tasks_md.read_text() == TASKS.replace("- [ ] T001", "- [x] T001")


def test_a_stale_duplicate_tick_folds_one_row(tmp_path: Path) -> None:
    spec = make_feature(tmp_path)
    tasks_md = spec / "tasks.md"
    ledger.write_tick(spec, "T001", attempt=1)
    ledger.fold(spec, tasks_md)
    folded = tasks_md.read_bytes()
    runlog.write_json(ledger.ticks_dir(spec) / "T001-stale.json",  # a lane's older attempt, still on disk
                      {"schema": ledger.SCHEMA, "task": "T001", "attempt": 0})
    assert ledger.fold(spec, tasks_md) == []
    assert ledger.fold(spec, tasks_md, ["T001", "T001"]) == []  # an older build's own tick: still one row
    assert tasks_md.read_bytes() == folded


def test_the_fold_takes_ids_an_older_build_ticked_itself(tmp_path: Path) -> None:
    """Backward compatibility: a lane on an older dkify ticks tasks.md in its worktree. The merge keeps
    the target's copy, so the lane's ids reach the fold directly instead."""
    spec = make_feature(tmp_path)
    tasks_md = spec / "tasks.md"
    assert ledger.fold(spec, tasks_md, ["T002"]) == ["T002"]
    assert tasks_md.read_text() == TASKS.replace("- [ ] T002", "- [x] T002")
    assert ledger.fold(spec, tasks_md, ["T002"]) == []
