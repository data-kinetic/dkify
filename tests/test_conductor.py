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


# ---------- the conductor announces its fallback instead of hiding it (DK-OS item 19) ----------

from typer.testing import CliRunner

from dkify.cli import app
from dkify.graph import build_graph, save_graph


def _implemented(root, *, parent_run_id, **_kwargs):
    return "child-1", [TaskOutcome("T001", None, "done")]


def test_auto_strategy_announces_why_it_fell_back_to_implement(tmp_path, monkeypatch):
    _feature(tmp_path, "- [ ] T001 a — `src/a.py`\n- [ ] T002 b — `src/b.py`\n")
    monkeypatch.setattr("dkify.pipeline.conductor.implement_feature", _implemented)
    notices = []
    run_id, _ = run_conductor(tmp_path, feature="001-x", agent="codex", on_notice=notices.append)
    assert len(notices) == 1
    assert "no dependency graph" in notices[0] and "implement" in notices[0]
    result = Ledger(tmp_path).load(run_id)["result"]
    assert result["decision"] == "implement"
    assert "no dependency graph" in result["decision_reason"]


def test_the_cli_prints_the_fallback(tmp_path, monkeypatch):
    _feature(tmp_path, "- [ ] T001 a — `src/a.py`\n")
    monkeypatch.setattr("dkify.pipeline.conductor.implement_feature", _implemented)
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(app, ["conductor", "run", "--feature", "001-x", "--agent", "codex"])
    assert "warning" in result.output and "no dependency graph" in result.output


def test_auto_strategy_keeps_swarm_after_a_tick(tmp_path, monkeypatch):
    _feature(tmp_path, "- [ ] T001 a — `src/a.py`\n- [ ] T002 b — `src/b.py`\n- [ ] T003 c — `src/c.py`\n")
    save_graph(tmp_path, build_graph(tmp_path))
    path = tmp_path / ".dk/specs/001-x/tasks.md"
    path.write_text(path.read_text().replace("- [ ] T001", "- [x] T001"))
    calls = []

    def swarm(root, *, parent_run_id, **_kwargs):
        calls.append(parent_run_id)
        return "child-1", []

    monkeypatch.setattr("dkify.pipeline.conductor.run_swarm", swarm)
    notices = []
    run_conductor(tmp_path, feature="001-x", agent="codex", on_notice=notices.append)
    assert calls and notices == []


def test_the_cli_prints_a_fallback_reason_containing_markup_literally(tmp_path, monkeypatch):
    """F3(f). The notice is escaped: a reason that looks like Rich markup prints verbatim
    rather than being eaten (or raising a MarkupError on an unbalanced tag)."""
    _feature(tmp_path, "- [ ] T001 a — `src/a.py`\n")
    monkeypatch.setattr("dkify.pipeline.conductor.implement_feature", _implemented)

    def _raise(*_args, **_kwargs):
        raise RuntimeError("graph says [bold]x[/bold] and [/red]")

    monkeypatch.setattr("dkify.pipeline.conductor.plan_waves", _raise)
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(app, ["conductor", "run", "--feature", "001-x", "--agent", "codex"])
    assert "graph says [bold]x[/bold] and [/red]" in result.output, result.output
