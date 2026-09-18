from pathlib import Path

import pytest

from dkify.ledger import Ledger, Run, utc_now
from dkify.pipeline.conductor import ConductorError, cancel_conductor, run_conductor
from dkify.pipeline.implement import TaskOutcome


def _feature(root: Path, body: str) -> None:
    directory = root / ".dk/specs/001-x"
    directory.mkdir(parents=True)
    (directory / "tasks.md").write_text(body)


def test_conductor_closes_an_empty_queue(tmp_path):
    _feature(tmp_path, "- [x] T001 complete — `src/a.py`\n")
    run_id, outcome = run_conductor(
        tmp_path, feature="001-x", agent="codex", strategy="implement"
    )
    record = Ledger(tmp_path).load(run_id)
    assert outcome == "done"
    assert record["outcome"] == "done"
    assert record["result"]["remaining"] == 0


def test_conductor_detects_an_unclosable_queue_and_keeps_child_lineage(
    tmp_path, monkeypatch
):
    _feature(tmp_path, "- [ ] T001 pending — `src/a.py`\n")

    def stalled(root, *, parent_run_id, **_kwargs):
        child = Run(
            "child-1", "dk-implement", kind="command", parent_run_id=parent_run_id,
            agent="codex", feature="001-x", outcome="blocked",
            started_at=utc_now(), ended_at=utc_now(), cost_actual_usd=0.25,
        )
        Ledger(root).save(child)
        return child.run_id, [TaskOutcome("T001", None, "failed")]

    monkeypatch.setattr("dkify.pipeline.conductor.implement_feature", stalled)
    run_id, outcome = run_conductor(
        tmp_path, feature="001-x", agent="codex", strategy="implement"
    )
    record = Ledger(tmp_path).load(run_id)
    assert outcome == "stuck_loop"
    assert "unclosable queue" in record["error"]
    assert record["cost_actual_usd"] == 0.25
    assert Ledger(tmp_path).children(run_id)[0]["run_id"] == "child-1"


def test_cancelled_conductor_cannot_resume(tmp_path):
    _feature(tmp_path, "- [x] T001 complete — `src/a.py`\n")
    run_id, _ = run_conductor(
        tmp_path, feature="001-x", agent="codex", strategy="implement"
    )
    cancel_conductor(tmp_path, run_id, reason="operator requested stop")
    record = Ledger(tmp_path).load(run_id)
    assert record["outcome"] == "cancelled"
    assert record["result"]["cancel_reason"] == "operator requested stop"
    with pytest.raises(ConductorError, match="cancellation was requested"):
        run_conductor(
            tmp_path, feature="001-x", agent="codex", strategy="implement",
            resume_run_id=run_id,
        )
