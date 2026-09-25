"""The engine's escalation: `dkify implement run` / `dkify swarm run` retry a task that
failed for a model reason on the next alias of its kind's chain, from the policy dkd uses.

Every agent here is a fake. No model, provider or network is touched.
"""

from __future__ import annotations

import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.config import read_config, write_config
from dkify.ledger import Ledger, Run, make_run_id, utc_now
from dkify.pipeline.escalation import (
    EscalationSettings,
    escalation_settings,
    implement_task_escalating,
)
from dkify.pipeline.implement import implement_feature, latest_task_outcomes
from dkify.pipeline.retry_policy import policy
from tests.test_implement_engine import _gates

pytest_plugins = ("tests.test_implement_engine",)

runner = CliRunner()

TASKS = """## Phase 2 — Core

- [ ] T001 [kind:code] Write a — `src/a.txt`
- [ ] T002 [kind:code] Write b — `src/b.txt`
"""

CHAIN = {"code": ("docs-cheap", "impl-mid", "impl-premium")}


@dataclass
class _Completed:
    run: Run


class Scripted:
    """A fake agent that follows a per-task script, one step per call, and records what it
    was asked. A step: `outcome`, `writes`, `error`, `stderr`, or `raise_`/`stop`."""

    def __init__(self, script: dict[str, list[dict]], lane: str | None = None):
        self.script = script
        self.lane = lane
        self.calls: list[dict] = []
        self._lock = threading.Lock()

    def by_task(self, task_id: str) -> list[dict]:
        return [c for c in self.calls if c["task"] == task_id]

    def __call__(self, agent, command, *, project_root, arguments="", model=None,
                 parent_run_id=None, **kwargs):
        task_id = arguments.split()[1]
        with self._lock:
            n = len(self.by_task(task_id))
            steps = self.script[task_id]
            step = steps[min(n, len(steps) - 1)]
            run_id = kwargs.get("run_id") or make_run_id(command, agent)
            self.calls.append({"task": task_id, "model": model, "arguments": arguments,
                               "run_id": run_id})
        if step.get("stop"):
            from dkify.runtime import agent_process
            agent_process._STOPPING.set()
        if step.get("raise_"):
            raise step["raise_"]
        for rel, content in (step.get("writes") or {}).items():
            path = Path(project_root) / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        outcome = step.get("outcome", "done")
        run = Run(
            run_id=run_id, command=command, kind="task",
            parent_run_id=parent_run_id, agent=agent, started_at=utc_now(),
            ended_at=utc_now(), outcome=outcome,
            error=step.get("error", None if outcome == "done" else "scripted failure"),
        )
        if step.get("stderr"):
            run.result = {"diagnostics": {"stderr_tail": step["stderr"]}}
        if model is None and self.lane:
            run.model_alias = self.lane  # what routing / a default lane would record
        Ledger(project_root).save(run)
        return _Completed(run=run)


def _write(project: Path, rel: str, text: str) -> None:
    path = project / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _commit(project: Path, message: str) -> None:
    subprocess.run(["git", "add", "-A"], cwd=project, capture_output=True, check=False)
    subprocess.run(["git", "commit", "-qm", message], cwd=project, capture_output=True, check=False)


@pytest.fixture
def esc(project):
    """The engine fixture project, with escalation ON and a known chain for `code`."""
    from dkify.pipeline.refinement import certify_refinement

    _write(project, ".dk/specs/001-x/tasks.md", TASKS)
    certify_refinement(project, "001-x", adopted=True)
    config = read_config(project)
    config["execution"] = {**config.get("execution", {}), "escalate": "on",
                           "max_escalations": 1,
                           "escalation_chain": {k: list(v) for k, v in CHAIN.items()}}
    write_config(project, config)
    _gates(project, 'test "$(cat src/a.txt)" = good')
    _commit(project, "escalation fixture")
    return project


def _settings(**overrides) -> EscalationSettings:
    return EscalationSettings(**{"enabled": True, "max_escalations": 1, "chain": CHAIN,
                                 **overrides})


# ---------- the headline: gate_failed climbs, with feedback, linked in the ledger ----------

def test_a_gate_failed_task_escalates_to_the_next_alias_with_blockers_and_diff(esc):
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "bad\n"}},
                               {"writes": {"src/a.txt": "good\n"}}]}, lane="impl-mid")
    _parent, outcomes = implement_feature(
        esc, agent="claude", feature="001-x", only=["T001"], invoke=agent)

    outcome = outcomes[0]
    assert outcome.status == "done", outcome.detail
    assert [c["model"] for c in agent.calls] == [None, "impl-premium"]
    first, second = agent.calls
    assert "What went wrong" not in first["arguments"]
    prompt = second["arguments"]
    assert "## What went wrong on prior attempts" in prompt
    assert "### Attempt 1 — alias `impl-mid` → outcome=gate_failed" in prompt
    assert "Failed gate:" in prompt and 'cat src/a.txt' in prompt  # the blocker
    assert "+bad" in prompt                                          # the diff
    assert "refs/dkify/attempts/" in prompt                          # where it was kept
    assert (esc / "src" / "a.txt").read_text() == "good\n"

    # Both attempts are in the MAIN ledger, linked; the last one is the task's latest.
    assert len(outcome.prior_run_ids) == 1
    ledger = Ledger(esc)
    prior = ledger.load(outcome.prior_run_ids[0])
    final = ledger.load(outcome.run_id)
    assert prior["outcome"] == "gate_failed"
    assert prior["superseded_by"] == outcome.run_id
    assert (prior.get("result") or {}).get("recovery", {}).get("ref")
    assert final["escalation_attempt"] == 2
    assert final["result"]["escalation"]["aliases"] == ["impl-mid", "impl-premium"]
    assert latest_task_outcomes(esc, "001-x")["T001"] == "done"


def test_the_first_attempt_runs_exactly_as_today_and_the_default_model_does_not_escalate(esc):
    """No `--model`, no pin, no routing: the agent's own default runs (model None — never a
    chain entry substituted in), and with no known rung there is no escalation."""
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "bad\n"}}]})
    _parent, outcomes = implement_feature(esc, agent="claude", feature="001-x",
                                          only=["T001"], invoke=agent)
    assert [c["model"] for c in agent.calls] == [None]
    assert outcomes[0].status == "gate_failed"
    assert "the agent's default model" in outcomes[0].detail


def test_an_unpinned_task_on_its_lane_steps_exactly_one_rung(esc):
    """No `--model`: the lane the engine used (recorded as `model_alias`, as routing does)
    is the rung, and the retry is the NEXT entry — not the top."""
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "bad\n"}},
                               {"writes": {"src/a.txt": "good\n"}}]}, lane="docs-cheap")
    _parent, outcomes = implement_feature(esc, agent="claude", feature="001-x",
                                          only=["T001"], invoke=agent)
    assert outcomes[0].status == "done"
    assert [c["model"] for c in agent.calls] == [None, "impl-mid"]


def _mark(project: Path, alias: str, task: str = "T001") -> None:
    """A `[model:]` marker on the row, as /dk-allocate writes it: the STARTING rung (#407)."""
    path = project / ".dk/specs/001-x/tasks.md"
    path.write_text(path.read_text().replace(f"{task} [kind:code]",
                                             f"{task} [kind:code] [model:{alias}]"))
    _commit(project, f"mark {task} {alias}")


def _add_alias(project: Path, alias: str, tier: str | None) -> None:
    import yaml
    path = project / ".dk/models.yaml"
    data = yaml.safe_load(path.read_text())
    data["models"][alias] = {"claude": "sonnet", **({"tier": tier} if tier else {})}
    path.write_text(yaml.safe_dump(data))
    _commit(project, f"alias {alias}")


def test_a_marked_row_escalates_one_rung_with_the_prior_feedback(esc):
    """#407: a `[model:]` marker is where the chain starts, not a pin (dkd escalates by
    replacing it). The first attempt runs as today; the retry is the NEXT rung up."""
    _mark(esc, "docs-cheap")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "bad\n"}},
                               {"writes": {"src/a.txt": "good\n"}}]})
    _parent, outcomes = implement_feature(esc, agent="claude", feature="001-x",
                                          only=["T001"], invoke=agent)
    assert outcomes[0].status == "done", outcomes[0].detail
    assert [c["model"] for c in agent.calls] == [None, "impl-mid"]
    prompt = agent.calls[1]["arguments"]
    assert "## What went wrong on prior attempts" in prompt
    assert "Failed gate:" in prompt and "+bad" in prompt
    assert "[model:" not in prompt  # never read as a routing pin


@pytest.mark.parametrize("marked", [False, True])
def test_model_on_the_command_line_pins_the_run_and_never_escalates(esc, marked):
    """#407: only the operator's `--model` pins, marker or not."""
    if marked:
        _mark(esc, "docs-cheap")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "x\n"}, "outcome": "model_error"}]})
    outcome = implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                                        model="docs-cheap", invoke=agent, settings=_settings())
    assert [c["model"] for c in agent.calls] == ["docs-cheap"]
    assert "--model docs-cheap pins this run" in outcome.detail


def test_a_marked_row_escalates_through_real_routing_on_the_next_rung(esc, monkeypatch):
    """Bugbot on #413: the retry was dispatched on impl-mid while routing still read the
    row's ORIGINAL [model:docs-cheap] as a pin, so `project_decision` refused it and the
    escalation was recorded as undispatchable. The retry is routed as if the marker named
    its rung (dkd's `_replace_marker`); tasks.md is never rewritten. Real routing: only
    the agent process is faked (`run_headless`), `project_decision` runs for real."""
    monkeypatch.setattr("shutil.which", lambda _: "/bin/true")
    _mark(esc, "docs-cheap")
    _routing(esc, "docs-cheap", "impl-mid")
    tasks_before = (esc / ".dk/specs/001-x/tasks.md").read_text()
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "bad\n"}},
                               {"writes": {"src/a.txt": "good\n"}}]})
    monkeypatch.setattr("dkify.runtime.invoke.run_headless", agent)
    _parent, outcomes = implement_feature(esc, agent="claude", feature="001-x", only=["T001"])
    outcome = outcomes[0]
    assert outcome.status == "done", outcome.detail
    assert [c["model"] for c in agent.calls] == ["docs-cheap", "impl-mid"]
    assert "could not be dispatched" not in (outcome.detail or "")
    final = Ledger(esc).load(outcome.run_id)
    assert final["result"]["escalation"]["aliases"] == ["docs-cheap", "impl-mid"]
    assert final["result"]["escalation"]["stopped_reason"] is None
    assert "[model:docs-cheap]" in tasks_before
    assert "[model:impl-mid]" not in (esc / ".dk/specs/001-x/tasks.md").read_text()


def test_with_marker_replaces_or_adds_the_rows_marker():
    from dkify.routing import with_marker
    assert with_marker("- [ ] T001 [model:a] x", "b") == "- [ ] T001 [model:b] x"
    assert with_marker("- [ ] T001 x", "b") == "- [ ] T001 x [model:b]"


def test_a_marked_row_whose_next_rung_routing_disallows_does_not_escalate_or_abort(
        esc, monkeypatch):
    """#407 + the #405 routing fix: marked, routed, and the next rung is not a candidate —
    no escalation, the reason recorded, no RoutingError."""
    monkeypatch.setattr("shutil.which", lambda _: "/bin/true")
    _mark(esc, "docs-cheap")
    _routing(esc, "docs-cheap")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "bad\n"}},
                               {"writes": {"src/a.txt": "good\n"}}]})
    monkeypatch.setattr("dkify.runtime.invoke.run_headless", agent)
    _parent, outcomes = implement_feature(esc, agent="claude", feature="001-x", only=["T001"])
    assert [c["model"] for c in agent.calls] == ["docs-cheap"]
    assert outcomes[0].status == "gate_failed"
    assert "'impl-mid' is not a .dk/routing.yaml candidate" in outcomes[0].detail
    assert latest_task_outcomes(esc, "001-x")["T001"] == "gate_failed"


def test_an_alias_off_the_chain_steps_to_the_first_more_capable_tier(esc):
    """`mid-alt` (tier mid) is not on the chain: the first strictly more capable entry is
    impl-premium — docs-cheap (cheap) and impl-mid (mid, the same band) are not."""
    _add_alias(esc, "mid-alt", "mid")
    _mark(esc, "mid-alt")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "x\n"}, "outcome": "model_error"}]})
    implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                              invoke=agent, settings=_settings(max_escalations=3))
    assert [c["model"] for c in agent.calls] == [None, "impl-premium"]


def test_an_off_chain_alias_with_no_tier_does_not_escalate(esc):
    _add_alias(esc, "untiered", None)
    _mark(esc, "untiered")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "x\n"}, "outcome": "model_error"}]})
    outcome = implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                                        invoke=agent, settings=_settings())
    assert [c["model"] for c in agent.calls] == [None]
    assert "has no known tier" in outcome.detail


def test_one_rung_per_escalation_with_a_higher_cap(esc):
    _mark(esc, "docs-cheap")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "x\n"}, "outcome": "model_error"}]})
    implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                              invoke=agent, settings=_settings(max_escalations=5))
    assert [c["model"] for c in agent.calls] == [None, "impl-mid", "impl-premium"]


@pytest.mark.parametrize("chain, model, expected", [
    (("impl-premium", "impl-mid"), "impl-premium", ["impl-premium"]),        # descends
    (("impl-mid", "impl-premium", "impl-mid"), "impl-mid", ["impl-mid", "impl-premium"]),
    (("impl-mid", "impl-mid"), "impl-mid", ["impl-mid"]),
    (("impl-mid", "nope"), "impl-mid", ["impl-mid"]),                         # unresolvable
])
def test_a_bad_chain_never_steps_down_or_to_an_unknown_alias(esc, chain, model, expected):
    _mark(esc, model)  # the first attempt runs as today; the marker is the rung (#407)
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "x\n"}, "outcome": "model_error"}]})
    outcome = implement_task_escalating(
        esc, agent="claude", feature="001-x", task_id="T001", invoke=agent,
        settings=_settings(chain={"code": chain}, max_escalations=5))
    assert [c["model"] for c in agent.calls] == [None, *expected[1:]]
    assert "escalation stopped" in outcome.detail


def test_a_descending_or_repeating_chain_is_warned_about(esc):
    from dkify.pipeline.escalation import escalation_warnings
    warnings = escalation_warnings(esc, _settings(chain={
        "code": ("impl-premium", "impl-mid"), "test": ("impl-mid", "impl-mid")}))
    assert any("descends from 'impl-premium' to 'impl-mid'" in w for w in warnings)
    assert any("escalation_chain.test lists impl-mid more than once" in w for w in warnings)


def test_an_unresolvable_first_chain_entry_is_never_substituted_in(esc):
    """0588c54 ran an unpinned task on `chain[0]` — here an alias nothing resolves."""
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "good\n"}}]})
    outcome = implement_task_escalating(
        esc, agent="claude", feature="001-x", task_id="T001", invoke=agent,
        settings=_settings(chain={"code": ("nope", "impl-mid")}))
    assert outcome.status == "done"
    assert [c["model"] for c in agent.calls] == [None]


# ---------- routing ----------

def _routing(project: Path, *aliases: str) -> None:
    import yaml
    (project / ".dk/routing.yaml").write_text(yaml.safe_dump({
        "schema": "dk.routing.v1", "mode": "shadow", "default_alias": aliases[0],
        "candidates": [{"alias": a, "agent": "claude", "context_window": 100000}
                       for a in aliases]}))
    _commit(project, "routing")


def test_a_target_that_is_not_a_routing_candidate_does_not_escalate_or_abort(
        esc, monkeypatch):
    """0588c54 dispatched impl-mid through routing, which refused it with RoutingError and
    aborted `implement_feature`. Now: no escalation, the reason recorded, the run final."""
    monkeypatch.setattr("shutil.which", lambda _: "/bin/true")
    _routing(esc, "docs-cheap")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "bad\n"}},
                               {"writes": {"src/a.txt": "good\n"}}]})
    monkeypatch.setattr("dkify.runtime.invoke.run_headless", agent)
    _parent, outcomes = implement_feature(esc, agent="claude", feature="001-x", only=["T001"])
    assert [c["model"] for c in agent.calls] == ["docs-cheap"]
    assert outcomes[0].status == "gate_failed"
    assert "not a .dk/routing.yaml candidate" in outcomes[0].detail
    assert latest_task_outcomes(esc, "001-x")["T001"] == "gate_failed"


def test_a_retry_that_cannot_be_dispatched_never_aborts_the_batch(esc):
    from dkify.routing import RoutingError
    _mark(esc, "impl-mid")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "bad\n"}},
                               {"raise_": RoutingError("CLI model and task model pin disagree")}]})
    _parent, outcomes = implement_feature(esc, agent="claude", feature="001-x",
                                          only=["T001"], invoke=agent)
    assert len(agent.calls) == 2
    assert outcomes[0].status == "gate_failed"
    assert "could not be dispatched (RoutingError" in outcomes[0].detail
    assert latest_task_outcomes(esc, "001-x")["T001"] == "gate_failed"


@pytest.mark.parametrize("mark, lane, routed", [
    ("impl-mid", None, False),
    # 0588c54: unpinned + routed decided "no retry" before the run (no alias yet) and
    # "retry" after it, so attempt 2 started on top of the rejected work.
    (None, "docs-cheap", True),
])
def test_a_reviewer_rejection_is_rolled_back_and_its_blockers_feed_the_next_attempt(
        esc, mark, lane, routed):
    from dkify.pipeline.reviewer import ReviewConfig

    if mark:
        _mark(esc, mark)

    _gates(esc, "true")
    _commit(esc, "no gate")
    verdicts = iter([
        {"score": 2, "approved": False, "blockers": ["the empty-input case is unhandled"],
         "nits": []},
        {"score": 4, "approved": True, "blockers": [], "nits": []},
    ])

    def reviewer(agent, command, *, project_root, parent_run_id=None, **kwargs):
        from types import SimpleNamespace

        from dkify.runtime.result import Result
        run = Run(run_id=make_run_id(command, agent), command=command, agent=agent,
                  parent_run_id=parent_run_id, outcome="done", started_at=utc_now(),
                  ended_at=utc_now())
        Ledger(project_root).save(run)
        return SimpleNamespace(run=run, result=Result(ok=True, outcome="done",
                                                      payload=next(verdicts), channel="file"))

    at_start: dict[int, tuple[bool, bool]] = {}

    class Spy(Scripted):
        def __call__(self, agent, command, *, project_root, **kw):
            at_start[len(self.calls)] = ((Path(project_root) / "src/a.txt").exists(),
                                         (Path(project_root) / "src/junk.txt").exists())
            return super().__call__(agent, command, project_root=project_root, **kw)

    agent = Spy({"T001": [{"writes": {"src/a.txt": "first\n", "src/junk.txt": "junk\n"}},
                          {"writes": {"src/a.txt": "second\n"}}]}, lane=lane)
    if routed:
        _routing(esc, "docs-cheap", "impl-mid")
    outcome = implement_task_escalating(
        esc, agent="claude", feature="001-x", task_id="T001",
        invoke=agent, review_invoke=reviewer, settings=_settings(),
        review_config=ReviewConfig(enabled=True, agent="codex"))

    # The rejected attempt, the file it CREATED included, is gone when attempt 2 starts.
    assert at_start[1] == (False, False)
    head = subprocess.run(["git", "show", "--stat", "--format=", "HEAD"], cwd=esc,
                          capture_output=True, text=True, check=False).stdout
    assert "src/a.txt" in head and "junk" not in head

    assert outcome.status == "done", outcome.detail
    prompt = agent.calls[1]["arguments"]
    assert "outcome=reviewer_rejected" in prompt
    assert "Reviewer blockers:" in prompt and "the empty-input case is unhandled" in prompt
    prior = Ledger(esc).load(outcome.prior_run_ids[0])
    assert "rolled back for the next attempt" in prior["error"]
    assert prior["result"]["recovery"]["ref"]
    assert (esc / "src" / "a.txt").read_text() == "second\n"


# ---------- what does NOT escalate ----------

@pytest.mark.parametrize("outcome", ["sandbox_violation", "conflict", "budget_halt"])
def test_task_or_infrastructure_failures_do_not_escalate(esc, outcome):
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "x\n"}, "outcome": outcome}]})
    result = implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                                       model="impl-mid", invoke=agent, settings=_settings())
    assert len(agent.calls) == 1
    assert result.status == "failed" and result.cause == outcome
    assert result.prior_run_ids == []


def test_an_environment_failure_stops_with_a_blocker_and_does_not_escalate(esc):
    """The gate's own tool (`pytest`, which the gate command invokes) missing from the venv
    is an incomplete environment. No model fixes that; a blocker says why."""
    _write(esc, "check.sh",
           "echo 'Traceback (most recent call last):'\n"
           "echo '  File \"t.py\", line 1, in <module>'\n"
           "echo \"ModuleNotFoundError: No module named 'pytest'\"\nexit 1\n")
    _gates(esc, "sh check.sh pytest")
    _commit(esc, "a gate whose tool is missing")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "good\n"}}]})
    _parent, outcomes = implement_feature(esc, agent="claude", feature="001-x",
                                          only=["T001"], model="impl-mid", invoke=agent)

    outcome = outcomes[0]
    assert len(agent.calls) == 1
    assert outcome.status == "gate_failed"
    assert "escalation stopped: environment failure (import_path)" in outcome.detail
    blockers = (esc / ".dk/specs/001-x/memory/blockers.md").read_text()
    assert "T001: environment failure (import_path)" in blockers
    assert "No module named 'pytest'" in blockers
    record = Ledger(esc).load(outcome.run_id)
    assert record["result"]["escalation"]["environment"]["category"] == "import_path"


@pytest.mark.parametrize("module", ["mypkg", "requests"])
def test_any_other_missing_module_is_the_tasks_failure_and_escalates(esc, module):
    """The project's own code, or a third-party import the task added: not a named
    environment signature, so it escalates."""
    _write(esc, "src/mypkg/__init__.py", "")
    _write(esc, "check.sh",
           "grep -q good src/a.txt && exit 0\n"
           "echo 'Traceback (most recent call last):'\n"
           f"echo \"ModuleNotFoundError: No module named '{module}'\"\nexit 1\n")
    _gates(esc, "sh check.sh")
    _commit(esc, "own package")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "bad\n"}},
                               {"writes": {"src/a.txt": "good\n"}}]})
    _mark(esc, "impl-mid")
    outcome = implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                                        invoke=agent, settings=_settings())
    assert outcome.status == "done"
    assert [c["model"] for c in agent.calls] == [None, "impl-premium"]


def test_a_missing_submodule_is_the_tasks_own_failure_and_still_escalates(esc):
    """Conservative: `pkg.sub` missing is unfinished work, not the environment."""
    _write(esc, "src/mypkg/__init__.py", "")
    _write(esc, "check.sh",
           "grep -q good src/a.txt || { echo \"No module named 'mypkg.sub'\"; exit 1; }\n")
    _gates(esc, "sh check.sh")
    _commit(esc, "a gate on a submodule")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "bad\n"}},
                               {"writes": {"src/a.txt": "good\n"}}]})
    _mark(esc, "impl-mid")
    outcome = implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                                        invoke=agent, settings=_settings())
    assert outcome.status == "done"
    assert [c["model"] for c in agent.calls] == [None, "impl-premium"]


def test_a_quota_refusal_backs_off_and_retries_the_same_model_once(esc):
    sleeps: list[float] = []
    agent = Scripted({"T001": [
        {"writes": {"src/a.txt": "good\n"}, "outcome": "model_error",
         "error": "exit 1", "stderr": "API Error: 429 Too Many Requests"},
        {"writes": {"src/a.txt": "good\n"}},
    ]})
    outcome = implement_task_escalating(
        esc, agent="claude", feature="001-x", task_id="T001", model="impl-mid",
        invoke=agent, settings=_settings(), sleep=sleeps.append, backoff_s=3)
    assert outcome.status == "done"
    assert [c["model"] for c in agent.calls] == ["impl-mid", "impl-mid"]
    assert sleeps == [1.0, 1.0, 1.0]


def test_a_second_quota_refusal_stops_with_a_blocker(esc):
    agent = Scripted({"T001": [
        {"writes": {"src/a.txt": "good\n"}, "outcome": "model_error",
         "error": "HTTP 402 Payment Required"},
    ]})
    outcome = implement_task_escalating(
        esc, agent="claude", feature="001-x", task_id="T001", model="impl-mid",
        invoke=agent, settings=_settings(), sleep=lambda s: None, backoff_s=1)
    assert [c["model"] for c in agent.calls] == ["impl-mid", "impl-mid"]
    assert "environment failure (quota)" in outcome.detail
    assert "environment failure (quota)" in (
        esc / ".dk/specs/001-x/memory/blockers.md").read_text()


def test_a_quota_retry_counts_as_a_run_three_with_the_default_cap(esc):
    """The documented bound: 1 + max_escalations attempts, plus one quota retry."""
    agent = Scripted({"T001": [
        {"writes": {"src/a.txt": "bad\n"}, "outcome": "model_error",
         "error": "HTTP 429 Too Many Requests"},
        {"writes": {"src/a.txt": "bad\n"}},
        {"writes": {"src/a.txt": "good\n"}}]})
    _mark(esc, "impl-mid")
    outcome = implement_task_escalating(
        esc, agent="claude", feature="001-x", task_id="T001",
        invoke=agent, settings=_settings(), sleep=lambda s: None, backoff_s=1)
    assert outcome.status == "done"
    assert [c["model"] for c in agent.calls] == [None, None, "impl-premium"]


def test_a_ctrl_c_during_the_retry_leaves_attempt_one_in_the_main_ledger(esc):
    """0588c54 mirrored attempts only after the task returned, so an interrupt during
    attempt 2 left attempt 1 in the worktree ledger alone."""
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "bad\n"}},
                               {"raise_": KeyboardInterrupt()}]})
    _mark(esc, "impl-mid")
    with pytest.raises(KeyboardInterrupt):
        implement_feature(esc, agent="claude", feature="001-x", only=["T001"], invoke=agent)
    first = Ledger(esc).load(agent.calls[0]["run_id"])
    assert first is not None and first["outcome"] == "gate_failed"


def test_a_ctrl_c_during_the_quota_backoff_leaves_attempt_one_in_the_main_ledger(esc):
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "x\n"}, "outcome": "model_error",
                                "error": "HTTP 429 Too Many Requests"}]})

    def interrupted(_seconds):
        raise KeyboardInterrupt()

    from dkify.pipeline import escalation as esc_mod
    real = esc_mod.implement_task_escalating

    def with_sleep(*a, **k):
        return real(*a, sleep=interrupted, backoff_s=1, **k)

    import dkify.pipeline.escalation
    mp = pytest.MonkeyPatch()
    mp.setattr(dkify.pipeline.escalation, "implement_task_escalating", with_sleep)
    try:
        with pytest.raises(KeyboardInterrupt):
            implement_feature(esc, agent="claude", feature="001-x", only=["T001"],
                              model="impl-mid", invoke=agent)
    finally:
        mp.undo()
    assert len(agent.calls) == 1
    assert Ledger(esc).load(agent.calls[0]["run_id"])["outcome"] == "model_error"


@pytest.mark.parametrize("cap, expected", [
    (0, ["docs-cheap"]),
    (1, ["docs-cheap", "impl-mid"]),
    (2, ["docs-cheap", "impl-mid", "impl-premium"]),
    (5, ["docs-cheap", "impl-mid", "impl-premium"]),  # the chain's top ends it
])
def test_the_cap_is_respected(esc, cap, expected):
    _mark(esc, "docs-cheap")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "x\n"}, "outcome": "model_error"}]})
    outcome = implement_task_escalating(
        esc, agent="claude", feature="001-x", task_id="T001",
        invoke=agent, settings=_settings(max_escalations=cap))
    assert [c["model"] for c in agent.calls] == [None, *expected[1:]]
    assert len(outcome.prior_run_ids) == len(expected) - 1


def test_an_interrupt_stops_further_attempts(esc):
    from dkify.runtime import agent_process
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "x\n"}, "outcome": "model_error",
                                "stop": True}]})
    try:
        outcome = implement_task_escalating(
            esc, agent="claude", feature="001-x", task_id="T001", model="impl-mid",
            invoke=agent, settings=_settings())
    finally:
        agent_process.release()
    assert len(agent.calls) == 1
    assert "no further attempt after an interrupt" in outcome.detail


def _stop_during_rollback(monkeypatch):
    """A stop (#349, `terminate_all`) that lands while an attempt is being rolled back."""
    from dkify.pipeline import gitops
    from dkify.runtime import agent_process
    real = gitops.rollback_scoped

    def rollback(*args, **kwargs):
        agent_process._STOPPING.set()
        return real(*args, **kwargs)

    monkeypatch.setattr(gitops, "rollback_scoped", rollback)


def test_a_stop_during_a_rejected_attempts_rollback_starts_no_retry(esc, monkeypatch):
    """Bugbot on dea0df9: the reviewer-reject answer was memoised as "retry", so a stop
    that landed during the rollback it asked for still launched attempt 2."""
    from dkify.pipeline.reviewer import ReviewConfig
    from dkify.runtime import agent_process

    _gates(esc, "true")
    _commit(esc, "no gate")
    verdict = {"score": 2, "approved": False, "blockers": ["no"], "nits": []}

    def reviewer(agent, command, *, project_root, parent_run_id=None, **kwargs):
        from types import SimpleNamespace

        from dkify.runtime.result import Result
        run = Run(run_id=make_run_id(command, agent), command=command, agent=agent,
                  parent_run_id=parent_run_id, outcome="done", started_at=utc_now(),
                  ended_at=utc_now())
        Ledger(project_root).save(run)
        return SimpleNamespace(run=run, result=Result(ok=True, outcome="done",
                                                      payload=verdict, channel="file"))

    _stop_during_rollback(monkeypatch)
    _mark(esc, "impl-mid")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "first\n"}}]})
    try:
        outcome = implement_task_escalating(
            esc, agent="claude", feature="001-x", task_id="T001",
            invoke=agent, review_invoke=reviewer, settings=_settings(),
            review_config=ReviewConfig(enabled=True, agent="codex"))
    finally:
        agent_process.release()
    assert len(agent.calls) == 1
    assert outcome.cause == "interrupted"
    assert latest_task_outcomes(esc, "001-x")["T001"] == "interrupted"
    first = Ledger(esc).load(agent.calls[0]["run_id"])
    assert first["outcome"] == "reviewer_rejected"
    assert first["superseded_by"] == outcome.run_id


def test_a_stop_during_a_swarm_lanes_rollback_starts_no_retry(esc, monkeypatch):
    from dkify.pipeline.swarm import run_swarm
    from dkify.runtime import agent_process

    _gates(esc, 'test ! -f src/a.txt || test "$(cat src/a.txt)" = good')
    _mark(esc, "impl-mid")
    _commit(esc, "gate for both lanes")
    assert runner.invoke(app, ["graph", "build"]).exit_code == 0
    _commit(esc, "graph")
    _stop_during_rollback(monkeypatch)
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "bad\n"}},
                               {"writes": {"src/a.txt": "good\n"}}],
                      "T002": [{"writes": {"src/b.txt": "b\n"}}]})
    try:
        _parent, waves = run_swarm(esc, agent="claude", feature="001-x", max_workers=2,
                                   invoke=agent, no_review=True)
    finally:
        agent_process.release()
    assert [c["model"] for c in agent.by_task("T001")] == [None]
    t001 = next(w for wave in waves for w in wave.workers if w.task_id == "T001")
    assert t001.status == "failed" and "not started" in t001.detail
    record = Ledger(esc).load(t001.run_id)
    assert record["outcome"] == "interrupted"


def test_a_keyboard_interrupt_propagates_without_another_attempt(esc):
    agent = Scripted({"T001": [{"raise_": KeyboardInterrupt()}]})
    with pytest.raises(KeyboardInterrupt):
        implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                                  model="impl-mid", invoke=agent, settings=_settings())
    assert len(agent.calls) == 1


# ---------- off is today, exactly ----------

def test_off_is_one_implement_task_call_with_exactly_the_given_arguments(esc, monkeypatch):
    from dkify.pipeline import implement as implement_mod

    seen: list[dict] = []
    real = implement_mod.implement_task

    def spy(*args, **kwargs):
        seen.append(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(implement_mod, "implement_task", spy)
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "bad\n"}}]})
    outcome = implement_task_escalating(
        esc, agent="claude", feature="001-x", task_id="T001", model="impl-mid",
        invoke=agent, settings=_settings(enabled=False))
    assert outcome.status == "gate_failed"
    assert len(agent.calls) == 1 and len(seen) == 1
    assert set(seen[0]) == {"agent", "feature", "task_id", "model", "gate_root", "invoke"}


def test_off_in_config_gives_one_attempt_through_implement_feature(esc):
    assert runner.invoke(app, ["config", "set", "execution.escalate", "off"]).exit_code == 0
    _commit(esc, "escalation off")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "bad\n"}}]})
    _parent, outcomes = implement_feature(esc, agent="claude", feature="001-x",
                                          only=["T001"], model="impl-mid", invoke=agent)
    assert len(agent.calls) == 1
    assert outcomes[0].status == "gate_failed" and outcomes[0].prior_run_ids == []
    assert "escalation" not in (Ledger(esc).load(outcomes[0].run_id).get("result") or {})


def test_off_leaves_a_marked_row_at_one_attempt(esc):
    """#407 changes nothing with escalation off: a marked row still runs once."""
    assert runner.invoke(app, ["config", "set", "execution.escalate", "off"]).exit_code == 0
    _mark(esc, "docs-cheap")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "bad\n"}}]})
    _parent, outcomes = implement_feature(esc, agent="claude", feature="001-x",
                                          only=["T001"], invoke=agent)
    assert [c["model"] for c in agent.calls] == [None]
    assert outcomes[0].status == "gate_failed" and outcomes[0].prior_run_ids == []


def test_a_kind_with_no_chain_is_a_no_op(esc):
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "bad\n"}}]})
    outcome = implement_task_escalating(
        esc, agent="claude", feature="001-x", task_id="T001", model="impl-mid",
        invoke=agent, settings=_settings(chain={"docs": ("docs-cheap", "impl-mid")}))
    assert len(agent.calls) == 1 and outcome.status == "gate_failed"


# ---------- swarm lanes ----------

def test_swarm_lanes_escalate_independently(esc):
    """#407 per lane: T001's marker is its lane's starting rung; T002 is unmarked."""
    from dkify.pipeline.swarm import run_swarm

    _gates(esc, 'test ! -f src/a.txt || test "$(cat src/a.txt)" = good')
    _mark(esc, "docs-cheap")
    _commit(esc, "gate for both lanes")
    assert runner.invoke(app, ["graph", "build"]).exit_code == 0
    _commit(esc, "graph")
    agent = Scripted({
        "T001": [{"writes": {"src/a.txt": "x\n"}, "outcome": "model_error"},
                 {"writes": {"src/a.txt": "good\n"}}],
        "T002": [{"writes": {"src/b.txt": "b\n"}}],
    })
    _parent, waves = run_swarm(esc, agent="claude", feature="001-x", max_workers=2,
                               invoke=agent, no_review=True)
    statuses = {w.task_id: w.status for wave in waves for w in wave.workers}
    assert statuses == {"T001": "merged", "T002": "merged"}
    assert [c["model"] for c in agent.by_task("T001")] == [None, "impl-mid"]
    assert [c["model"] for c in agent.by_task("T002")] == [None]
    # The lane's superseded attempt reached the main ledger, linked to its successor.
    rows = [r for r in Ledger(esc).index() if r.get("task_id") == "T001"
            and r.get("command") in ("dk-implement", "dk.implement")]
    records = [Ledger(esc).load(r["run_id"]) for r in rows]
    superseded = [r for r in records if r.get("superseded_by")]
    assert len(superseded) == 1 and superseded[0]["outcome"] == "model_error"


# ---------- config: init on, upgrade off ----------

def test_init_turns_escalation_on_and_the_setting_reads_back(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q", str(tmp_path)], capture_output=True, check=False)
    assert runner.invoke(app, ["init", "p", "--ai", "claude", "--no-git",
                               "--no-interactive"]).exit_code == 0
    settings = escalation_settings(tmp_path)
    assert settings.enabled and settings.max_escalations == 1
    assert settings.chain["code"] == ("impl-mid", "impl-premium")
    assert runner.invoke(app, ["config", "validate"]).exit_code == 0


def test_upgrade_backfills_escalation_off_and_keeps_a_chosen_mode(project):
    config = read_config(project)
    config["execution"] = {"mode": "interactive"}
    write_config(project, config)
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    block = read_config(project)["execution"]
    assert block["mode"] == "interactive"
    assert block["escalate"] == "off" and block["max_escalations"] == 1
    assert block["escalation_chain"]["code"] == ["impl-mid", "impl-premium"]
    assert not escalation_settings(project).enabled


def test_a_config_without_the_key_is_off():
    assert not escalation_settings({"execution": {"mode": "headless"}}).enabled
    assert not escalation_settings({}).enabled


def test_a_bare_yaml_on_reads_as_on_and_validates(project):
    path = project / ".dk" / "config.yaml"
    text = path.read_text()
    assert "escalate: 'off'" in text or 'escalate: "off"' in text or "escalate: off" in text
    import re
    path.write_text(re.sub(r"escalate: .*", "escalate: on", text))
    assert escalation_settings(project).enabled
    assert runner.invoke(app, ["config", "validate"]).exit_code == 0


@pytest.mark.parametrize("key, value", [
    ("execution.escalate", "maybe"),
    ("execution.max_escalations", "-1"),
])
def test_bad_escalation_values_are_refused(project, key, value):
    assert runner.invoke(app, ["config", "set", key, value]).exit_code != 0


def test_an_unknown_kind_or_alias_in_the_chain_fails_validation(project):
    for chain in ({"review": ["impl-mid"]}, {"code": ["no-such-alias"]}):
        config = read_config(project)
        config["execution"] = {**config["execution"], "escalation_chain": chain}
        write_config(project, config)
        assert runner.invoke(app, ["config", "validate"]).exit_code != 0, chain


# ---------- the classifier is conservative ----------

_TB = "Traceback (most recent call last):\n  File \"t.py\", line 1, in <module>\n"
_COLLECT = "_ ERROR collecting tests/test_x.py _\nImportError while importing test module\n"


_ROOTS = {"trusted_roots": ["/proj", "/proj/.dk/.venv", "/proj/.dk/.venv/lib/python3.13"]}


@pytest.mark.parametrize("text, kwargs, category", [
    # A module the gates invoke, or the engine itself.
    (_COLLECT + "E   ModuleNotFoundError: No module named 'pytest'", {"tools": {"pytest"}},
     "import_path"),
    (_TB + "ModuleNotFoundError: No module named 'mypy'", {"tools": {"python", "mypy"}},
     "import_path"),
    ("/proj/.dk/.venv/bin/python: No module named pytest", {"tools": {"python", "pytest"}},
     "import_path"),
    (_TB + "ImportError: No module named dkify.pipeline", {}, "import_path"),
    # A leaked or foreign interpreter.
    (_TB + "AssertionError: SRE module mismatch", {}, "import_path"),
    ('Traceback (most recent call last):\n  File "/opt/engine/lib/python3.12/'
     'site-packages/attr/__init__.py", line 3, in <module>\nImportError: boom', _ROOTS,
     "import_path"),
    # Bugbot on #405: dkify's OWN interpreter (a different version) leaking into the
    # gate still stops, whatever environment dkify itself runs in.
    ('Traceback (most recent call last):\n  File "/usr/lib/python3.12/site-packages/'
     'attr/__init__.py", line 3, in <module>\nImportError: boom', _ROOTS, "import_path"),
    # The gate's own tool.
    ("bash: line 1: ruff: command not found", {"tools": {"ruff"}}, "tool_missing"),
])
def test_gate_environment_signatures(text, kwargs, category):
    hit = policy().classify_environment_failure(text, source="gate", **kwargs)
    assert hit is not None and hit.category == category and not hit.retry_later


_ANY = {"tools": {"sh", "pytest", "ruff", "mypy"}, **_ROOTS}


@pytest.mark.parametrize("text, kwargs", [
    # The reviewer's layouts: whatever the project's own code looks like, a missing
    # module of it is the task's work. So is a third-party import the task added.
    (_TB + "ModuleNotFoundError: No module named 'nspkg'", _ANY),       # namespace pkg
    (_TB + "ModuleNotFoundError: No module named 'mymod'", _ANY),       # single module
    (_TB + "ModuleNotFoundError: No module named 'core'", _ANY),        # packages/core/src
    (_TB + "ModuleNotFoundError: No module named 'app'", _ANY),         # backend/app
    (_COLLECT + "E   ModuleNotFoundError: No module named 'tests'", _ANY),  # no __init__
    (_TB + "ModuleNotFoundError: No module named 'thing'", _ANY),       # lib/thing
    (_TB + "ModuleNotFoundError: No module named 'requests'", _ANY),    # undeclared dep
    (_TB + "ModuleNotFoundError: No module named 'mypkg.sub'", _ANY),
    # A gate tool the project's gates do NOT invoke.
    (_TB + "ModuleNotFoundError: No module named 'pytest'", {"tools": {"ruff"}}),
    # #405 review: a foreign site-packages of the SAME Python version is a legitimate
    # env (poetry cache venv, conda, a `uv run --with` cache, a global site-packages),
    # and an unknown version on either side is no evidence: escalate, never stop.
    ('Traceback (most recent call last):\n  File "/home/u/.cache/pypoetry/virtualenvs/'
     'p-abc-py3.13/lib/python3.13/site-packages/attr/__init__.py", line 3, in <module>\n'
     'ImportError: boom', _ROOTS),
    ('Traceback (most recent call last):\n  File "/opt/conda/envs/x/lib/python3.13/'
     'site-packages/attr/__init__.py", line 3, in <module>\nImportError: boom', _ROOTS),
    ('Traceback (most recent call last):\n  File "/home/u/.cache/uv/archive-v0/abc/lib/'
     'python3.13/site-packages/attr/__init__.py", line 3, in <module>\nImportError: boom',
     _ROOTS),
    ('Traceback (most recent call last):\n  File "/opt/engine/lib/python3.12/'
     'site-packages/attr/__init__.py", line 3, in <module>\nImportError: boom',
     {"trusted_roots": ["/proj", "/proj/.dk/.venv"]}),
    # Frames inside the project's own venv or checkout.
    ('Traceback (most recent call last):\n  File "/proj/.dk/.venv/lib/python3.12/'
     'site-packages/attr/__init__.py", line 3, in <module>\nImportError: boom', _ROOTS),
    # Not a traceback or collection error: prose or an expectation quoting one.
    ("ModuleNotFoundError: No module named 'pytest'", {"tools": {"pytest"}}),
    (_TB + "E   assert 'ModuleNotFoundError: No module named pytest' == ''",
     {"tools": {"pytest"}}),
    # A setup task installs what is missing: never import_path.
    (_TB + "ModuleNotFoundError: No module named 'pytest'",
     {"tools": {"pytest"}, "kind": "setup"}),
    (_TB + "AssertionError: SRE module mismatch", {"kind": "setup"}),
    # Not the gate's own tool.
    ("mytool: command not found", {"tools": {"pytest"}}),
    # Quota and credential words in gate/test output are the project's business.
    ("assert resp.status == 429  # Too Many Requests", {}),
    ("E   requests.HTTPError: 429 Client Error: Too Many Requests", {}),
    ("HTTP 402 Payment Required", {}),
    ("FAILED tests/test_auth.py - ANTHROPIC_API_KEY is not set", {}),
    ("Invalid API key · Please run /login", {}),
])
def test_gate_output_that_is_the_codes_fault_is_not_environment(text, kwargs):
    assert policy().classify_environment_failure(text, source="gate", **kwargs) is None


def test_quota_words_count_only_on_the_agent_model_error_path(esc):
    """A 429 inside a TIMEOUT's error, or a gate's output, is not the agent's quota."""
    from dkify.pipeline.escalation import environment_failure
    text = "HTTP 429 Too Many Requests"
    assert environment_failure({"outcome": "model_error", "error": text}, esc) is not None
    assert environment_failure({"outcome": "timeout", "error": text}, esc) is None
    assert environment_failure({"outcome": "gate_failed", "gates": [
        {"name": "t", "command": "pytest", "exit_code": 1, "stdout_tail": text}]}, esc) is None


@pytest.mark.parametrize("text, category, later", [
    ("Error: 429 Too Many Requests", "quota", True),
    ("rate_limit_error: slow down", "quota", True),
    ("HTTP 402 Payment Required", "quota", True),
    ("Your credit balance is too low to access the API", "quota", True),
    ("Invalid API key · Please run /login", "credentials", False),
    ("OPENROUTER_API_KEY is not set", "credentials", False),
    ("claude is not on PATH", "tool_missing", False),
])
def test_agent_environment_signatures(text, category, later):
    hit = policy().classify_environment_failure(text, source="agent")
    assert hit is not None and hit.category == category and hit.retry_later is later


def test_unknown_text_is_todays_behaviour():
    P = policy()
    assert P.classify_environment_failure("AssertionError: 1 != 2", source="gate") is None
    assert P.classify_environment_failure("model gave up", source="agent") is None
    assert P.classify_environment_failure("", source="agent") is None


def test_signatures_are_normalised_like_the_streak_detector():
    P = policy()
    a = P.classify_environment_failure(
        "Error: 429 Too Many Requests at /tmp/run-1/x 2026-09-25T10:00:00Z", source="agent")
    b = P.classify_environment_failure(
        "Error: 429 Too Many Requests at /tmp/run-2/y 2026-09-26T11:00:00Z", source="agent")
    assert a.signature == b.signature


def test_trusted_roots_never_include_dkifys_own_environment(tmp_path, monkeypatch):
    # Bugbot on #405: trusting the engine's prefixes (sys.prefix, VIRTUAL_ENV, CONDA_PREFIX)
    # hid exactly the leak the frame rule exists to catch — dkify's own packages on the
    # gate's path. Only the checkout(s) and the project's gate venv are trusted.
    import sys

    from dkify.pipeline.escalation import _trusted_roots

    monkeypatch.setenv("VIRTUAL_ENV", "/opt/dkify-venv")
    monkeypatch.setenv("CONDA_PREFIX", "/opt/conda")
    roots = _trusted_roots(tmp_path, tmp_path)
    for foreign in ("/opt/dkify-venv", "/opt/conda", sys.prefix, sys.base_prefix):
        assert not any(r.rstrip("/") == foreign.rstrip("/") for r in roots), foreign
    assert str(tmp_path) in roots or str(tmp_path.resolve()) in roots
