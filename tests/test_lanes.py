"""#414 (option C): one model-lane vocabulary, honoured markers, fallback lanes, clear flags.

Every agent here is a fake; no model, provider or network is touched.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.ledger import Ledger
from dkify.pipeline.escalation import implement_task_escalating
from dkify.pipeline.implement import implement_feature
from dkify.pipeline.model_choice import ModelResolutionError
from dkify.pipeline.retry_policy import lanes, packaged_dkd_path
from tests.test_engine_escalation import (  # noqa: F401 — fixtures
    Scripted,
    _commit,
    _mark,
    _routing,
    _settings,
    esc,
)
from tests.test_implement_engine import project  # noqa: F401 — the fixture `esc` needs

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "templates" / "scaffold-distributor" / "src"
if importlib.util.find_spec("dkd") is None:
    sys.path.insert(0, str(SRC))

runner = CliRunner()
L = lanes()


def _row(project_root: Path, marks: str, task: str = "T001") -> None:
    """Add markers to a row (`[model:x] [fallback:y]`), as /dk-tasks or a person writes."""
    path = project_root / ".dk/specs/001-x/tasks.md"
    path.write_text(path.read_text().replace(f"{task} [kind:code]", f"{task} [kind:code] {marks}"))
    _commit(project_root, f"mark {task}")


def _failing() -> Scripted:
    return Scripted({"T001": [{"writes": {"src/a.txt": "x\n"}, "outcome": "model_error"}]})


# ---------- the vocabulary ----------


def test_the_lane_module_is_standard_library_only_and_runs_bare():
    """What lets the engine load it without dkd's venv, and dkd run it without dkify."""
    path = packaged_dkd_path("lanes")
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert not node.level
            imported.add((node.module or "").split(".")[0])
    assert imported <= set(sys.stdlib_module_names) | {"__future__"}, imported
    code = (f"import importlib.util as u; s=u.spec_from_file_location('l', {str(path)!r}); "
            "m=u.module_from_spec(s); s.loader.exec_module(m); print(m.canonical('sonnet'))")
    out = subprocess.run([sys.executable, "-S", "-I", "-c", code], capture_output=True, text=True,
                         check=False)
    assert out.returncode == 0 and out.stdout.strip() == "mid", out.stderr


def test_the_engine_and_dkd_read_one_lane_file():
    dkd_lanes = pytest.importorskip("dkd.lanes")
    shipped = packaged_dkd_path("lanes").read_bytes()
    assert Path(dkd_lanes.__file__).read_bytes() == shipped
    assert (SRC / "dkd" / "lanes.py").read_bytes() == shipped


@pytest.mark.parametrize("old, lane", [
    ("sonnet", "mid"), ("opus", "premium"), ("flash", "fast"), ("docs", "docs"),
    ("impl-mid", "mid"), ("impl-premium", "premium"), ("docs-cheap", "docs"),
    ("bulk-mechanical", "fast"), ("judge", "judge"), ("my-own", "my-own"),
])
def test_old_names_map_to_their_lane_by_capability_tier(old, lane):
    assert L.canonical(old) == lane


def test_every_legacy_alias_keeps_its_shipped_tier():
    """Chosen by capability tier: each old alias's lane has the tier the alias had."""
    old_tiers = {"impl-premium": "premium", "impl-mid": "mid", "docs-cheap": "cheap",
                 "bulk-mechanical": "bulk"}
    for old, tier in old_tiers.items():
        assert L.LANE_TIERS[L.canonical(old)] == tier


def test_the_engine_and_dkd_ship_the_same_chains():
    from dkify.config.registry import DEFAULT_ESCALATION_CHAIN

    dist = yaml.safe_load((REPO / "templates/scaffold/distributor.yaml").read_text())
    assert DEFAULT_ESCALATION_CHAIN == L.DEFAULT_CHAINS == dist["escalation_chain"]


def test_fallback_is_one_rung_up_never_down():
    assert L.fallback_for("docs", ["docs", "mid"]) == "mid"
    assert L.fallback_for("fast", ["fast", "mid"]) == "mid"
    assert L.fallback_for("mid", ["mid", "premium"]) == "premium"
    assert L.fallback_for("premium", ["premium"]) is None
    assert L.fallback_for("sonnet", ["flash", "sonnet", "opus"]) == "premium"
    assert L.fallback_for("mid", []) == "premium"  # no chain: the next lane up


# ---------- markers: the first attempt's lane, with or without routing.yaml ----------


def test_a_marker_is_the_first_model_without_routing_yaml(esc):
    assert not (esc / ".dk/routing.yaml").exists()
    _mark(esc, "sonnet")  # a pre-3.0 marker keeps working, read as its lane
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "good\n"}}]})
    _parent, outcomes = implement_feature(esc, agent="claude", feature="001-x",
                                          only=["T001"], invoke=agent)
    assert outcomes[0].status == "done", outcomes[0].detail
    assert [c["model"] for c in agent.calls] == ["mid"]
    record = Ledger(esc).load(outcomes[0].run_id)
    assert (record["model_alias"], record["model_source"]) == ("mid", "marker")


def test_a_marker_is_the_first_model_with_routing_yaml(esc, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda _: "/bin/true")
    _mark(esc, "premium")
    _routing(esc, "mid", "premium")  # default mid; the marker must still win
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "good\n"}}]})
    monkeypatch.setattr("dkify.runtime.invoke.run_headless", agent)
    _parent, outcomes = implement_feature(esc, agent="claude", feature="001-x", only=["T001"])
    assert outcomes[0].status == "done", outcomes[0].detail
    assert [c["model"] for c in agent.calls] == ["premium"]
    assert Ledger(esc).load(outcomes[0].run_id)["model_source"] == "marker"


def test_routing_candidate_rules_still_apply_to_a_marker(esc, monkeypatch):
    from dkify.routing import RoutingError

    monkeypatch.setattr("shutil.which", lambda _: "/bin/true")
    _mark(esc, "premium")
    _routing(esc, "mid")  # premium is not a candidate: refused, loudly
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "good\n"}}]})
    monkeypatch.setattr("dkify.runtime.invoke.run_headless", agent)
    with pytest.raises(RoutingError):
        implement_feature(esc, agent="claude", feature="001-x", only=["T001"])
    assert agent.calls == []


def test_the_run_records_each_source(esc):
    """override / marker / routing (the allocation) / default / escalation."""
    from dkify.pipeline.retry_policy import packaged_dkd_module

    def source_of(**kwargs):
        agent = Scripted({"T001": [{"writes": {"src/a.txt": "good\n"}}]})
        outcome = implement_task_escalating(esc, agent="claude", feature="001-x",
                                            task_id="T001", invoke=agent,
                                            settings=_settings(enabled=False), **kwargs)
        record = Ledger(esc).load(outcome.run_id)
        subprocess.run(["git", "reset", "-q", "--hard", "HEAD~1"], cwd=esc, check=False,
                       capture_output=True) if outcome.status == "done" else None
        return record["model_alias"], record["model_source"]

    assert source_of() == (None, "default")
    assert source_of(model="premium") == ("premium", "override")
    # /dk-allocate's sidecar recommendation.
    tasks = esc / ".dk/specs/001-x/tasks.md"
    sidecar = packaged_dkd_module("tasks").recommendation_path(tasks)
    import hashlib
    sidecar.write_text(json.dumps({
        "schema": "dk.routing.recommendations.v2",
        "tasks_sha256": hashlib.sha256(tasks.read_bytes()).hexdigest(),
        "recommendations": {"T001": "fast"}}))
    _commit(esc, "allocate")
    assert source_of() == ("fast", "routing")
    _mark(esc, "docs")
    assert source_of() == ("docs", "marker")


def test_an_escalated_retry_records_escalation(esc):
    _mark(esc, "docs")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "bad\n"}},
                               {"writes": {"src/a.txt": "good\n"}}]})
    outcome = implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                                        invoke=agent, settings=_settings())
    assert outcome.status == "done"
    record = Ledger(esc).load(outcome.run_id)
    assert (record["model_alias"], record["model_source"]) == ("mid", "escalation")
    first = Ledger(esc).load(outcome.prior_run_ids[0])
    assert (first["model_alias"], first["model_source"]) == ("docs", "marker")


def test_implement_status_shows_the_lane_and_its_source(esc):
    _mark(esc, "docs")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "good\n"}}]})
    implement_feature(esc, agent="claude", feature="001-x", only=["T001"], invoke=agent)
    result = runner.invoke(app, ["implement", "status", "--feature", "001-x"])
    assert result.exit_code == 0, result.output
    flat = " ".join(result.output.split())
    assert "lane" in flat and "source" in flat
    assert "docs" in flat and "marker" in flat


def test_an_unresolvable_lane_is_a_clear_error_before_anything_runs(esc):
    _mark(esc, "nope")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "good\n"}}]})
    with pytest.raises(ModelResolutionError) as info:
        implement_feature(esc, agent="claude", feature="001-x", only=["T001"], invoke=agent)
    text = str(info.value)
    assert "T001" in text and "'nope'" in text and ".dk/models.yaml" in text
    assert agent.calls == []


def test_an_unknown_name_lists_the_valid_lanes_and_suggests_no_column(esc):
    _mark(esc, "foo")
    with pytest.raises(ModelResolutionError) as info:
        implement_feature(esc, agent="claude", feature="001-x", only=["T001"],
                          invoke=Scripted({"T001": [{}]}))
    text = str(info.value)
    assert "Valid lanes: fast, docs, mid, premium" in text
    assert "column" not in text


@pytest.mark.parametrize("marker, lane", [("deepseek-flash", "fast"),
                                          ("claude-sonnet-impl", "mid")])
def test_a_2x_dkd_alias_marker_is_ignored_on_the_engine_with_a_warning(esc, capsys, marker,
                                                                       lane):
    """#414 review 3: a feature allocated under 2.x carries dkd aliases the engine never
    ran. They must not refuse the batch: ignored, as before, with the lane to use."""
    _mark(esc, marker)
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "good\n"}}]})
    _parent, outcomes = implement_feature(esc, agent="claude", feature="001-x",
                                          only=["T001"], invoke=agent)
    assert outcomes[0].status == "done", outcomes[0].detail
    assert [c["model"] for c in agent.calls] == [None]
    err = capsys.readouterr().err
    assert f"[model:{marker}]" in err and f"[model:{lane}]" in err
    assert Ledger(esc).load(outcomes[0].run_id)["model_source"] == "default"


def test_a_projects_own_dkd_alias_is_ignored_on_the_engine(esc, capsys):
    dist = esc / ".dk/distributor.yaml"
    data = yaml.safe_load(dist.read_text()) if dist.exists() else {}
    data.setdefault("models", {})["my-extra"] = {"provider": "openrouter", "id": "x/y",
                                                 "ctx": 1000, "tags": ["family:x"]}
    dist.write_text(yaml.safe_dump(data))
    _commit(esc, "extra")
    _mark(esc, "my-extra")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "good\n"}}]})
    implement_feature(esc, agent="claude", feature="001-x", only=["T001"], invoke=agent)
    assert [c["model"] for c in agent.calls] == [None]
    assert "[model:my-extra] is a dkd alias" in capsys.readouterr().err


def test_a_lane_the_agent_has_no_mapping_for_is_a_clear_error(esc):
    """`judge` is a lane, but dkd-only: the claude agent cannot run it."""
    _mark(esc, "judge")
    with pytest.raises(ModelResolutionError, match="no `claude` mapping"):
        implement_feature(esc, agent="claude", feature="001-x", only=["T001"],
                          invoke=Scripted({"T001": [{}]}))


def test_the_cli_reports_an_unresolvable_lane_and_exits_1(esc, monkeypatch):
    _mark(esc, "nope")
    monkeypatch.setattr("dkify.runtime.invoke.run_headless", Scripted({"T001": [{}]}))
    result = runner.invoke(app, ["implement", "run", "--agent", "claude", "--headless",
                                 "--feature", "001-x", "--task", "T001"])
    assert result.exit_code == 1
    assert "nope" in result.output and "models.yaml" in " ".join(result.output.split())


# ---------- fallback: the row's lane first, then the chain; one rung, never down ----------


def test_a_rows_fallback_is_used_before_the_chain(esc):
    _row(esc, "[model:docs] [fallback:premium]")
    agent = _failing()
    implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                              invoke=agent, settings=_settings(max_escalations=5))
    # The chain (docs, mid, premium) would have gone to mid; the fallback goes straight up.
    assert [c["model"] for c in agent.calls] == ["docs", "premium"]


def test_after_the_fallback_the_chain_continues_one_rung_at_a_time(esc):
    _row(esc, "[model:docs] [fallback:mid]")
    agent = _failing()
    implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                              invoke=agent, settings=_settings(max_escalations=5))
    assert [c["model"] for c in agent.calls] == ["docs", "mid", "premium"]


def test_the_allocators_sidecar_fallback_is_used(esc):
    import hashlib

    from dkify.pipeline.retry_policy import packaged_dkd_module

    _mark(esc, "docs")
    tasks = esc / ".dk/specs/001-x/tasks.md"
    packaged_dkd_module("tasks").recommendation_path(tasks).write_text(json.dumps({
        "schema": "dk.routing.recommendations.v2",
        "tasks_sha256": hashlib.sha256(tasks.read_bytes()).hexdigest(),
        "recommendations": {}, "fallbacks": {"T001": "premium"}}))
    _commit(esc, "allocate")
    agent = _failing()
    implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                              invoke=agent, settings=_settings())
    assert [c["model"] for c in agent.calls] == ["docs", "premium"]


def test_a_fallback_below_the_first_lane_is_never_a_step_down(esc):
    _row(esc, "[model:mid] [fallback:docs]")
    agent = _failing()
    implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                              invoke=agent, settings=_settings(max_escalations=5))
    assert [c["model"] for c in agent.calls] == ["mid", "premium"]


def test_an_unusable_fallback_stops_with_the_reason_and_never_aborts(esc):
    _row(esc, "[model:docs] [fallback:nope]")
    agent = _failing()
    outcome = implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                                        invoke=agent, settings=_settings())
    assert [c["model"] for c in agent.calls] == ["docs"]
    assert "[fallback:]" in outcome.detail and "'nope' does not resolve" in outcome.detail


def test_escalation_off_ignores_the_fallback(esc):
    _row(esc, "[model:docs] [fallback:premium]")
    agent = _failing()
    implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                              invoke=agent, settings=_settings(enabled=False))
    assert [c["model"] for c in agent.calls] == ["docs"]


# ---------- flags ----------


def test_force_model_pins_every_task_over_its_marker(esc):
    _row(esc, "[model:docs] [fallback:mid]")
    agent = _failing()
    outcome = implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                                        model="premium", invoke=agent, settings=_settings())
    assert [c["model"] for c in agent.calls] == ["premium"]
    assert "--force-model premium pins this run" in outcome.detail


def test_escalate_to_overrides_the_fallback_and_the_chain(esc):
    _row(esc, "[model:docs] [fallback:mid]")
    agent = _failing()
    outcome = implement_task_escalating(
        esc, agent="claude", feature="001-x", task_id="T001", invoke=agent,
        settings=_settings(escalate_to="premium", max_escalations=5))
    assert [c["model"] for c in agent.calls] == ["docs", "premium"]
    assert "its one retry has run" in outcome.detail


def test_escalate_to_works_with_escalation_off_in_config(esc):
    _mark(esc, "docs")
    agent = _failing()
    implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                              invoke=agent, settings=_settings(enabled=False,
                                                               escalate_to="mid"))
    assert [c["model"] for c in agent.calls] == ["docs", "mid"]


def test_escalate_to_never_steps_down(esc):
    _mark(esc, "premium")
    agent = _failing()
    outcome = implement_task_escalating(
        esc, agent="claude", feature="001-x", task_id="T001", invoke=agent,
        settings=_settings(escalate_to="mid"))
    assert [c["model"] for c in agent.calls] == ["premium"]
    assert "never steps down" in outcome.detail


def test_no_escalate_gives_one_attempt(esc):
    _row(esc, "[model:docs] [fallback:mid]")
    agent = _failing()
    implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                              invoke=agent, settings=_settings(disabled=True))
    assert [c["model"] for c in agent.calls] == ["docs"]


def _cli(monkeypatch, *args):
    seen: dict = {}

    def fake(root, **kwargs):
        seen.update(kwargs)
        return "parent", []

    monkeypatch.setattr("dkify.implement_cli.implement_feature", fake)
    monkeypatch.setattr("dkify.implement_cli.pending_tasks", lambda *a, **k: [("T001", "x")])
    result = runner.invoke(app, ["implement", "run", "--agent", "claude", "--headless",
                                 "--feature", "001-x", *args])
    return result, seen


def test_the_cli_force_model_warns_that_it_overrides_the_allocation(esc, monkeypatch):
    result, seen = _cli(monkeypatch, "--force-model", "premium")
    assert result.exit_code == 0, result.output
    assert seen["model"] == "premium" and seen["escalate_to"] is None
    flat = " ".join(result.output.split())
    assert "--force-model premium overrides the allocation" in flat


def test_the_cli_model_flag_is_a_deprecated_force_model(esc, monkeypatch):
    result, seen = _cli(monkeypatch, "--model", "mid")
    assert result.exit_code == 0, result.output
    assert seen["model"] == "mid"
    assert "--model is deprecated" in " ".join(result.output.split())


def test_the_cli_passes_escalate_to_and_no_escalate(esc, monkeypatch):
    result, seen = _cli(monkeypatch, "--escalate-to", "premium")
    assert result.exit_code == 0 and seen["escalate_to"] == "premium" and seen["model"] is None
    result, seen = _cli(monkeypatch, "--no-escalate")
    assert result.exit_code == 0 and seen["no_escalate"] is True


@pytest.mark.parametrize("args", [
    ("--force-model", "mid", "--escalate-to", "premium"),
    ("--force-model", "mid", "--no-escalate"),
    ("--escalate-to", "mid", "--no-escalate"),
    ("--force-model", "mid", "--model", "premium"),
])
def test_the_cli_refuses_contradictory_flags(esc, monkeypatch, args):
    result, seen = _cli(monkeypatch, *args)
    assert result.exit_code == 2 and not seen


def test_swarm_takes_the_same_flags(esc, monkeypatch):
    seen: dict = {}
    monkeypatch.setattr("dkify.implement_cli.run_swarm",
                        lambda root, **kw: seen.update(kw) or ("p", []))
    result = runner.invoke(app, ["swarm", "run", "--agent", "claude", "--feature", "001-x",
                                 "--escalate-to", "premium"])
    assert result.exit_code == 0, result.output
    assert seen["escalate_to"] == "premium" and seen["no_escalate"] is False


# ---------- dkd: markers, fallback, flags ----------


@pytest.fixture
def dkd_project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q", str(tmp_path)], capture_output=True)
    result = runner.invoke(app, ["init", "x", "--ai", "claude", "--no-git", "--no-interactive",
                                 "--distributor", "on"])
    assert result.exit_code == 0, result.output
    return tmp_path


def _dkd_task(text: str):
    from dkd.tasks import parse_tasks_md

    return parse_tasks_md(f"## Phase 2\n\n{text}\n", feature="001-x")[0]


def test_dkd_honours_a_marker_without_routing_yaml(dkd_project):
    from dkd.config import DistributorConfig
    from dkd.router import resolve_for_project

    config = DistributorConfig.load(dkd_project / ".dk/distributor.yaml")
    task = _dkd_task("- [ ] T001 [model:opus] Build the parser — `src/p.py`")
    decision = resolve_for_project(task, config, dkd_project)
    assert (decision.alias, decision.predicate) == ("premium", "marker")


def test_dkd_honours_a_marker_with_routing_yaml(dkd_project, monkeypatch):
    from dkd.config import DistributorConfig
    from dkd.router import resolve_for_project

    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    monkeypatch.setattr("dkify.dkd_runtime.ready", lambda: dkd_project / "central-runtime")
    (dkd_project / ".dk/routing.yaml").write_text(yaml.safe_dump({
        "schema": "dk.routing.v1", "mode": "shadow", "default_alias": "mid",
        "candidates": [{"alias": a, "agent": "dkd", "context_window": 1000000,
                        "input_per_million": 1.0, "output_per_million": 1.0,
                        "retry_cost_usd": 0, "review_cost_usd": 0}
                       for a in ("mid", "premium")]}))
    config = DistributorConfig.load(dkd_project / ".dk/distributor.yaml")
    task = _dkd_task("- [ ] T001 [model:premium] Build the parser — `src/p.py`")
    decision = resolve_for_project(task, config, dkd_project)
    assert decision.alias == "premium"


def _shipped_dkd_config():
    from dkd.config import DistributorConfig

    raw = yaml.safe_load((REPO / "templates/scaffold/distributor.yaml").read_text())
    return DistributorConfig.from_dict(raw, lanes=L.DEFAULT_LANES)


def test_dkd_retry_targets_fallback_first_then_the_chain():
    from dkd.escalation import retry_targets

    config = _shipped_dkd_config()
    chain = ("docs", "mid", "premium")
    task = _dkd_task("- [ ] T001 [model:docs] [fallback:premium] Write it — `src/p.py`")
    assert retry_targets(task, config, chain, "docs")[0] == ["premium"]
    task = _dkd_task("- [ ] T001 [model:docs] [fallback:mid] Write it — `src/p.py`")
    assert retry_targets(task, config, chain, "docs")[0] == ["mid", "premium"]
    # Below the lane that failed: ignored, the chain applies.
    task = _dkd_task("- [ ] T001 [model:mid] [fallback:docs] Write it — `src/p.py`")
    assert retry_targets(task, config, chain, "mid")[0] == ["premium"]
    # --escalate-to replaces both; never down.
    assert retry_targets(task, config, chain, "docs", escalate_to="opus")[0] == ["premium"]
    targets, why = retry_targets(task, config, chain, "premium", escalate_to="mid")
    assert targets == [] and "never steps down" in why


def test_dkd_force_model_pins_and_no_escalate_is_one_attempt(tmp_path, monkeypatch):
    from dkd import escalation

    calls: list[str] = []

    class _Result:
        def __init__(self, alias):
            from types import SimpleNamespace
            self.outcome = "gate_failed"
            self.run_id = f"r-{alias}"
            self.impl_decision = SimpleNamespace(alias=alias)
            self.run = SimpleNamespace(reviewer=None, model=SimpleNamespace(alias=alias))
            self.commit_sha = None

    def fake_execute(*, task, **kwargs):
        calls.append(task.model_marker)
        return _Result(task.model_marker)

    monkeypatch.setattr(escalation, "execute_task", fake_execute)
    monkeypatch.setattr("dkd.git.rollback.capture_task_state", lambda *a, **k: None)
    config = _shipped_dkd_config()
    task = _dkd_task("- [ ] T001 [kind:code] [model:mid] Build it — `src/p.py`")
    for kwargs, expected in (({"pinned": True}, ["mid"]), ({"escalate": False}, ["mid"]),
                             ({}, ["mid", "premium"])):
        calls.clear()
        result = escalation.run_with_escalation(
            task=task, config=config, repo_root=tmp_path, runs_dir=tmp_path / "runs",
            feature="001-x", do_commit=False, **kwargs)
        assert calls == expected, kwargs
        if kwargs:
            assert result.stopped_reason


def test_dkd_run_refuses_contradictory_flags(tmp_path, monkeypatch):
    import typer
    from dkd import cli

    monkeypatch.setattr(cli, "_repo_root", lambda: tmp_path)
    monkeypatch.setattr(cli, "_load_config_and_env", lambda root: _shipped_dkd_config())
    with pytest.raises(typer.Exit) as info:
        cli.cmd_run(task_id="T001", feature="x", parallel=1, force_model="mid",
                    escalate_to="premium", no_escalate=False, model_override=None,
                    no_commit=False, allow_dirty=True, allow_self_review=False,
                    dry_run=True, plan_first=False)
    assert info.value.exit_code == 2


def test_dkify_distributor_run_passes_the_flags_through(monkeypatch, tmp_path):
    seen: list[list[str]] = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("dkify.distributor._passthrough",
                        lambda args, bootstrap=None: seen.append(args) or 0)
    monkeypatch.setattr("dkify.distributor.legacy_vendored_tree", lambda root: False)
    for flags in (["--force-model", "mid"], ["--escalate-to", "premium"], ["--no-escalate"]):
        result = runner.invoke(app, ["distributor", "run", "--feature", "f", *flags])
        assert result.exit_code == 0, result.output
        assert flags[0] in seen[-1]


def test_dkd_registry_answers_for_either_spelling(dkd_project):
    from dkd.config import DistributorConfig

    config = DistributorConfig.load(dkd_project / ".dk/distributor.yaml")
    assert config.registry.get("sonnet").alias == "mid"
    assert config.registry.get("mid").id == "anthropic/claude-sonnet-5"
    assert config.load_warnings == ()


# ---------- the allocator writes a fallback for every row ----------


def test_allocate_writes_a_fallback_per_row_including_jev_kinds(tmp_path):
    from dkd.allocator import JevKinds, allocate_feature

    config = _shipped_dkd_config()
    tasks = tmp_path / "tasks.md"
    tasks.write_text(
        "## Phase 2\n\n"
        "- [ ] T001 [kind:code] [model:mid] Build the request parser module — `src/p.py`\n"
        "- [ ] T002 Update the operator guide for the parser — `docs/guide.md`\n"
        "- [ ] T003 Handle the parser corner cases thoroughly — `src/q.py`\n"
        "- [ ] T004 [model:docs] [fallback:premium] Write the docs page carefully — `docs/x.md`\n"
    )
    # Jev calls T003 a test (confident): its fallback follows the test chain (fast -> mid).
    jev = lambda *a: JevKinds(kinds={"T003": ("test", 0.95)})
    before = tasks.read_text()
    classifications, _ = allocate_feature(tasks, config, feature="x", kinds=jev)
    by_id = {c.task_id: c for c in classifications}
    assert by_id["T001"].fallback == "premium"      # a marked row gets one too
    assert by_id["T002"].fallback == "mid"          # docs -> mid
    assert by_id["T003"].kind == "test" and by_id["T003"].fallback == "mid"
    assert by_id["T004"].fallback is None           # its own [fallback:] wins
    saved = json.loads((tmp_path / "tasks.routing.json").read_text())
    assert saved["fallbacks"] == {"T001": "premium", "T002": "mid", "T003": "mid"}
    assert tasks.read_text() == before              # tasks.md is never written


# ---------- migration ----------

LEGACY_MODELS = """\
# my models, with a comment worth keeping
models:
  impl-premium:   # the good one
    tier: premium
    claude: opus
  impl-mid:
    tier: mid
    claude: my-sonnet
  docs-cheap:
    tier: cheap
    claude: haiku
  bulk-mechanical:
    tier: bulk
    claude: haiku
"""

LEGACY_DIST = """\
providers:
  openrouter:
    api_key_env: OPENROUTER_API_KEY
models:
  flash:
    provider: openrouter
    id: deepseek/deepseek-v4.1-flash
    ctx: 1048576
    tags: [code, cheap, "family:deepseek"]
  sonnet:            # my implementer
    provider: openrouter
    id: my/custom-sonnet
    ctx: 1000000
    tags: [code, "family:anthropic"]
  opus:
    provider: openrouter
    id: anthropic/claude-opus-5.5
    ctx: 1000000
    tags: [code, "family:anthropic"]
  docs:
    provider: openrouter
    id: google/gemini-3.5-flash-lite
    ctx: 1048576
    tags: [docs, cheap, "family:google"]
  judge:
    provider: openrouter
    id: openai/gpt-6-sol
    ctx: 1050000
    tags: [review, judge, "family:openai"]
  extra:
    provider: openrouter
    id: someone/else
    ctx: 1000
    tags: [code, "family:other"]
routes:
  default: sonnet   # keep this comment
  by_task_kind:
    code: sonnet
    setup: flash
    review: judge
policy:
  max_parallel: 1
  per_task_timeout_s: 60
  auto_commit: true
  commit_identity: {author: "A <a@b.c>", trailer_lines: []}
allocator:
  rules:
    - {alias: opus, when: {complexity: high}}
    - {alias: extra, when: {kind: test}}
escalation_chain:
  code: [sonnet, opus]
  setup: [flash, sonnet]
"""


def _legacy_project(root: Path) -> dict:
    dk = root / ".dk"
    dk.mkdir(parents=True)
    (dk / "models.yaml").write_text(LEGACY_MODELS)
    (dk / "distributor.yaml").write_text(LEGACY_DIST)
    (dk / "prices.yaml").write_text("sonnet:\n  prompt_per_mtok: 2.0  # rate\n"
                                    "opus:\n  prompt_per_mtok: 4.0\n")
    (dk / "routing.yaml").write_text(yaml.safe_dump({
        "schema": "dk.routing.v1", "default_alias": "impl-mid",
        "candidates": [{"alias": "impl-mid", "agent": "claude"},
                       {"alias": "sonnet", "agent": "dkd"}]}))
    return {"execution": {"escalation_chain": {"code": ["impl-mid", "impl-premium"],
                                               "docs": ["docs-cheap", "impl-mid"]}}}


def test_the_upgrade_migration_maps_old_names_and_keeps_comments(tmp_path):
    from dkify.config.lane_migrate import migrate_lanes

    config = _legacy_project(tmp_path)
    done = migrate_lanes(tmp_path, config)
    assert done.config_changed and done.notes == []
    assert config["execution"]["escalation_chain"] == {"code": ["mid", "premium"],
                                                       "docs": ["docs", "mid"]}

    models_text = (tmp_path / ".dk/models.yaml").read_text()
    assert "# my models, with a comment worth keeping" in models_text
    assert "premium:   # the good one" in models_text
    models = yaml.safe_load(models_text)["models"]
    assert set(models) == {"premium", "mid", "docs", "fast"}
    assert models["mid"]["claude"] == "my-sonnet"
    assert models["mid"]["dkd"]["id"] == "my/custom-sonnet"       # the project's own id moved
    assert "judge" not in models  # Preserve the omitted native lane.

    assert "mid:\n    tier: mid\n    claude: my-sonnet\n    dkd:            # my implementer" \
        in models_text  # the moved block keeps its comments (#414 review, minor 5)
    dist_text = (tmp_path / ".dk/distributor.yaml").read_text()
    assert "# keep this comment" in dist_text
    dist = yaml.safe_load(dist_text)
    assert set(dist["models"]) == {"extra", "judge"}  # Own aliases and absent native lanes stay.
    assert dist["models"]["judge"]["id"] == "openai/gpt-6-sol"
    assert dist["routes"] == {"default": "mid", "by_task_kind": {
        "code": "mid", "setup": "fast", "review": "judge"}}
    assert dist["escalation_chain"] == {"code": ["mid", "premium"], "setup": ["fast", "mid"]}
    assert [r["alias"] for r in dist["allocator"]["rules"]] == ["premium", "extra"]

    prices_text = (tmp_path / ".dk/prices.yaml").read_text()
    assert "mid:\n  prompt_per_mtok: 2.0  # rate" in prices_text
    routing = yaml.safe_load((tmp_path / ".dk/routing.yaml").read_text())
    assert routing["default_alias"] == "mid"
    assert [c["alias"] for c in routing["candidates"]] == ["mid", "mid"]

    # dkd loads the migrated pair with no warning, and the engine resolves every lane.
    from dkd.config import DistributorConfig

    from dkify.agents.models import resolve

    loaded = DistributorConfig.load(tmp_path / ".dk/distributor.yaml")
    assert loaded.load_warnings == ()
    assert loaded.registry.get("sonnet").id == "my/custom-sonnet"
    assert loaded.registry.get("judge").id == "openai/gpt-6-sol"
    assert resolve("impl-mid", "claude", tmp_path) == "my-sonnet"


def test_the_upgrade_migration_is_idempotent(tmp_path):
    from dkify.config.lane_migrate import migrate_lanes

    config = _legacy_project(tmp_path)
    migrate_lanes(tmp_path, config)
    before = {p: p.read_bytes() for p in (tmp_path / ".dk").iterdir()}
    again = migrate_lanes(tmp_path, config)
    assert (again.changes, again.files, again.config_changed) == ([], [], False)
    assert {p: p.read_bytes() for p in (tmp_path / ".dk").iterdir()} == before


def test_check_mode_writes_nothing(tmp_path):
    from dkify.config.lane_migrate import migrate_lanes

    config = _legacy_project(tmp_path)
    before = {p: p.read_bytes() for p in (tmp_path / ".dk").iterdir()}
    report = migrate_lanes(tmp_path, config, apply=False)
    assert report.changes and report.files
    assert {p: p.read_bytes() for p in (tmp_path / ".dk").iterdir()} == before


def test_upgrade_check_reports_the_migration_as_drift(esc):
    from dkify.config import read_config, write_config

    config = read_config(esc)
    config["execution"]["escalation_chain"] = {"code": ["impl-mid", "impl-premium"]}
    write_config(esc, config)
    result = runner.invoke(app, ["upgrade", "--check"])
    assert result.exit_code == 1
    flat = " ".join(result.output.split())
    assert "would rename" in flat and "execution.escalation_chain.code" in flat
    assert read_config(esc)["execution"]["escalation_chain"]["code"] == [
        "impl-mid", "impl-premium"]
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert read_config(esc)["execution"]["escalation_chain"]["code"] == ["mid", "premium"]


# ---------- DK-OS-v3: a copy of the real .dk, never the original ----------

DKOS = Path(os.environ.get("DKIFY_DKOS_V3", "/nonexistent"))


@pytest.mark.skipif(not (DKOS / ".dk").is_dir(),
                    reason="set DKIFY_DKOS_V3 to a DK-OS-v3 checkout (read-only; it is copied)")
def test_a_copy_of_dk_os_v3_migrates_and_every_marker_resolves(tmp_path):
    from dkd.config import DistributorConfig
    from dkd.tasks import load_tasks_md

    from dkify.config.lane_migrate import migrate_lanes
    from dkify.pipeline.escalation import escalation_settings
    from dkify.pipeline.model_choice import row_lanes, unresolvable

    root = tmp_path / "dkos"
    root.mkdir()
    ignore = shutil.ignore_patterns("distributor", "runs", "telemetry", "store", "*.sqlite*",
                                    "graph", "packs", ".venv")
    shutil.copytree(DKOS / ".dk", root / ".dk", ignore=ignore)
    from dkify.config import read_config, write_config

    config = read_config(root)
    migrate_lanes(root, config)
    write_config(root, config)
    assert not migrate_lanes(root, read_config(root)).changes  # idempotent on the real files

    settings = escalation_settings(root)
    assert set(settings.chain) >= {"setup", "code", "test", "docs", "refactor"}
    assert all(lane in L.LANES for chain in settings.chain.values() for lane in chain)
    dist = DistributorConfig.load(root / ".dk/distributor.yaml")
    assert dist.escalation_chain and all(
        dist.registry.get(a).alias in L.LANES for c in dist.escalation_chain.values() for a in c)

    marked = 0
    for tasks in sorted((root / ".dk/specs").glob("*/tasks.md")):
        feature = tasks.parent.name
        for task in load_tasks_md(tasks, feature=feature):
            if not task.model_marker:
                continue
            marked += 1
            lane = row_lanes(root, feature, task.task_id).marker
            assert lane in L.IMPLEMENTER_LANES, (task.task_id, task.model_marker)
            assert unresolvable(lane, "claude", root) is None, task.task_id
            assert dist.registry.get(task.model_marker).alias == lane
    assert marked >= 163


# ---------- #414 round 1: allocations survive a landed task ----------


def test_allocations_survive_a_ticked_row_and_die_only_with_their_own_row(esc):
    """The sidecar used to be bound to tasks.md's whole-file hash, and `mark_done` ticks
    tasks.md: the first task to land dropped every other row's lane and fallback."""
    from dkd.allocator import allocate_feature
    from dkd.router import resolve
    from dkd.tasks import load_tasks_md

    from dkify.pipeline.implement import mark_done
    from dkify.pipeline.model_choice import row_lanes

    tasks = esc / ".dk/specs/001-x/tasks.md"
    tasks.write_text(
        "## Phase 2 — Core\n\n"
        "- [ ] T001 [kind:code] Write a — `src/a.txt`\n"
        "- [ ] T002 [kind:code] Write b — `src/b.txt`\n"
        "- [ ] T003 [kind:test] Write the tests for b carefully — `tests/test_b.py`\n")
    config = _shipped_dkd_config()
    allocate_feature(tasks, config, feature="001-x", kinds=None)
    before = {t: row_lanes(esc, "001-x", t) for t in ("T002", "T003")}
    assert before["T003"].recommendation == "fast" and before["T003"].fallback == "mid"
    assert before["T002"].fallback == "premium"

    mark_done(esc, "001-x", "T001")
    assert "- [x] T001" in tasks.read_text()
    for task_id, lanes_before in before.items():  # the engine's path
        assert row_lanes(esc, "001-x", task_id) == lanes_before, task_id
    rows = {t.task_id: t for t in load_tasks_md(tasks, feature="001-x")}  # dkd's path
    assert rows["T003"].model_recommendation == "fast"
    assert rows["T003"].fallback_marker == "mid"
    assert resolve(rows["T003"], config).predicate == "recommendation"

    # Editing ANOTHER row keeps T003's entries; editing T003 itself drops them.
    tasks.write_text(tasks.read_text().replace("Write b —", "Write b properly —"))
    assert row_lanes(esc, "001-x", "T003") == before["T003"]
    assert row_lanes(esc, "001-x", "T002").fallback is None
    tasks.write_text(tasks.read_text().replace("tests for b carefully", "tests for b"))
    assert row_lanes(esc, "001-x", "T003").recommendation is None


# ---------- #414 round 1: flag spellings, --estimate, conductor ----------


def test_model_and_force_model_naming_the_same_lane_agree(esc, monkeypatch):
    result, seen = _cli(monkeypatch, "--model", "sonnet", "--force-model", "mid")
    assert result.exit_code == 0, result.output
    assert seen["model"] == "mid"


@pytest.mark.parametrize("args", [
    ("--force-model", "mid", "--no-escalate"),
    ("--escalate-to", "mid", "--no-escalate"),
    ("--model", "mid", "--force-model", "premium"),
])
def test_distributor_estimate_refuses_contradictory_flags(monkeypatch, tmp_path, args):
    called: list = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("dkify.distributor.estimate_run",
                        lambda *a, **k: called.append(1))
    result = runner.invoke(app, ["distributor", "run", "--estimate", "--feature", "f", *args])
    assert result.exit_code == 2, result.output
    assert not called


def test_conductor_model_is_a_deprecated_force_model(monkeypatch, tmp_path):
    seen: dict = {}
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("dkify.conductor_cli.run_conductor",
                        lambda root, **kw: seen.update(kw) or ("r", "done"))
    result = runner.invoke(app, ["conductor", "run", "--feature", "f", "--agent", "claude",
                                 "--model", "mid"])
    assert result.exit_code == 0, result.output
    flat = " ".join(result.output.split())
    assert "--model is deprecated" in flat and "overrides the allocation" in flat
    assert seen["model"] == "mid"
    result = runner.invoke(app, ["conductor", "run", "--feature", "f", "--agent", "claude",
                                 "--force-model", "premium"])
    assert result.exit_code == 0 and seen["model"] == "premium"


# ---------- #414 round 2: allocation ranks by project tiers; markers keep entries ----------


def test_allocate_ranks_fallbacks_by_the_projects_tiers(tmp_path):
    """Bugbot: `with_fallback` ranked by the shipped tiers, runtime by the project's."""
    import copy

    from dkd.allocator import allocate_feature
    from dkd.config import DistributorConfig

    raw = yaml.safe_load((REPO / "templates/scaffold/distributor.yaml").read_text())
    rows = copy.deepcopy(L.DEFAULT_LANES)
    rows["mid"]["tier"] = "premium"   # this project calls mid as capable as premium
    config = DistributorConfig.from_dict(raw, lanes=rows)
    tasks = tmp_path / "tasks.md"
    tasks.write_text("## Phase 2\n\n"
                     "- [ ] T001 [kind:code] [model:mid] Build the request parser module — `src/p.py`\n"
                     "- [ ] T002 [kind:docs] [model:docs] Write the operator guide page — `docs/g.md`\n")
    by_id = {c.task_id: c for c in allocate_feature(tasks, config, feature="x", kinds=None)[0]}
    assert by_id["T001"].fallback is None      # premium is not above mid HERE
    assert by_id["T002"].fallback == "mid"


def test_a_hand_written_marker_keeps_the_rows_allocation_and_overrides_it(esc):
    from dkd.allocator import allocate_feature

    from dkify.pipeline.model_choice import row_lanes

    tasks = esc / ".dk/specs/001-x/tasks.md"
    allocate_feature(tasks, _shipped_dkd_config(), feature="001-x", kinds=None)
    before = row_lanes(esc, "001-x", "T001")
    assert before.fallback == "premium"
    tasks.write_text(tasks.read_text().replace("T001 [kind:code]", "T001 [kind:code] [model:docs]"))
    after = row_lanes(esc, "001-x", "T001")
    assert after.marker == "docs"                    # the marker overrides
    assert after.fallback == before.fallback         # the sidecar entry survived
    tasks.write_text(tasks.read_text().replace("[model:docs]", "[model:docs] [fallback:mid]"))
    assert row_lanes(esc, "001-x", "T001").fallback == "mid"


def test_estimate_force_model_errors_are_usage_errors_and_model_warns(monkeypatch, tmp_path):
    from dkify.distributor import EstimateFlagError

    monkeypatch.chdir(tmp_path)

    def estimate(*a, model=None, **k):
        if model == "nope":
            raise EstimateFlagError("--force-model: unknown alias 'nope'")
        raise SystemExit(0)

    monkeypatch.setattr("dkify.distributor.estimate_run", estimate)
    bad = runner.invoke(app, ["distributor", "run", "--estimate", "--feature", "f",
                              "--force-model", "nope"])
    assert bad.exit_code == 2, bad.output
    old = runner.invoke(app, ["distributor", "run", "--estimate", "--feature", "f",
                              "--model", "mid"])
    assert "--model is deprecated" in " ".join(old.output.split())
