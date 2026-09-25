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

    def __init__(self, script: dict[str, list[dict]]):
        self.script = script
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
            self.calls.append({"task": task_id, "model": model, "arguments": arguments})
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
            run_id=make_run_id(command, agent), command=command, kind="task",
            parent_run_id=parent_run_id, agent=agent, started_at=utc_now(),
            ended_at=utc_now(), outcome=outcome,
            error=step.get("error", None if outcome == "done" else "scripted failure"),
        )
        if step.get("stderr"):
            run.result = {"diagnostics": {"stderr_tail": step["stderr"]}}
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
                               {"writes": {"src/a.txt": "good\n"}}]})
    _parent, outcomes = implement_feature(
        esc, agent="claude", feature="001-x", only=["T001"], model="impl-mid", invoke=agent)

    outcome = outcomes[0]
    assert outcome.status == "done", outcome.detail
    assert [c["model"] for c in agent.calls] == ["impl-mid", "impl-premium"]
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


def test_an_unpinned_task_runs_on_its_base_lane_and_steps_exactly_one_rung(esc):
    """No `--model`, no `[model:]`: the attempt runs on the kind's base lane (the chain's
    first entry), records it, and escalates to the NEXT rung — never straight to the top."""
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "bad\n"}},
                               {"writes": {"src/a.txt": "good\n"}}]})
    _parent, outcomes = implement_feature(esc, agent="claude", feature="001-x",
                                          only=["T001"], invoke=agent)
    assert outcomes[0].status == "done"
    assert [c["model"] for c in agent.calls] == ["docs-cheap", "impl-mid"]
    prior = Ledger(esc).load(outcomes[0].prior_run_ids[0])
    assert prior["model_alias"] == "docs-cheap"


def _pin(project: Path, alias: str) -> None:
    path = project / ".dk/specs/001-x/tasks.md"
    path.write_text(path.read_text().replace("T001 [kind:code]", f"T001 [kind:code] [model:{alias}]"))
    _commit(project, f"pin T001 to {alias}")


def _add_alias(project: Path, alias: str, tier: str | None) -> None:
    import yaml
    path = project / ".dk/models.yaml"
    data = yaml.safe_load(path.read_text())
    data["models"][alias] = {"claude": "sonnet", **({"tier": tier} if tier else {})}
    path.write_text(yaml.safe_dump(data))
    _commit(project, f"alias {alias}")


def test_a_pinned_task_runs_on_its_pin_and_steps_one_rung(esc):
    _pin(esc, "docs-cheap")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "x\n"}, "outcome": "model_error"}]})
    outcome = implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                                        invoke=agent, settings=_settings())
    assert [c["model"] for c in agent.calls] == ["docs-cheap", "impl-mid"]
    assert "max_escalations (1) reached" in outcome.detail


def test_an_alias_off_the_chain_steps_to_the_first_more_capable_tier(esc):
    """`mid-alt` (tier mid) is not on the chain: the first strictly more capable entry is
    impl-premium — docs-cheap (cheap) and impl-mid (mid, the same band) are not."""
    _add_alias(esc, "mid-alt", "mid")
    _pin(esc, "mid-alt")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "x\n"}, "outcome": "model_error"}]})
    implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                              invoke=agent, settings=_settings(max_escalations=3))
    assert [c["model"] for c in agent.calls] == ["mid-alt", "impl-premium"]


def test_an_off_chain_alias_with_no_tier_steps_to_the_first_other_entry(esc):
    _add_alias(esc, "untiered", None)
    _pin(esc, "untiered")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "x\n"}, "outcome": "model_error"}]})
    implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                              invoke=agent, settings=_settings())
    assert [c["model"] for c in agent.calls] == ["untiered", "docs-cheap"]


def test_one_rung_per_escalation_with_a_higher_cap(esc):
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "x\n"}, "outcome": "model_error"}]})
    implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                              invoke=agent, settings=_settings(max_escalations=5))
    assert [c["model"] for c in agent.calls] == ["docs-cheap", "impl-mid", "impl-premium"]


def test_a_reviewer_rejection_is_rolled_back_and_its_blockers_feed_the_next_attempt(
        esc, monkeypatch):
    from dkify.pipeline.reviewer import ReviewConfig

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

    agent = Scripted({"T001": [{"writes": {"src/a.txt": "first\n"}},
                               {"writes": {"src/a.txt": "second\n"}}]})
    outcome = implement_task_escalating(
        esc, agent="claude", feature="001-x", task_id="T001", model="impl-mid",
        invoke=agent, review_invoke=reviewer, settings=_settings(),
        review_config=ReviewConfig(enabled=True, agent="codex"))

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
    """A gate that cannot import the project's OWN package (which is right there on disk)
    is a PYTHONPATH/venv fault. No model fixes that; a blocker says why."""
    _write(esc, "src/mypkg/__init__.py", "")
    _write(esc, "check.sh", "echo \"ModuleNotFoundError: No module named 'mypkg'\"\nexit 1\n")
    _gates(esc, "sh check.sh")
    _commit(esc, "a gate with a broken import path")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "good\n"}}]})
    _parent, outcomes = implement_feature(esc, agent="claude", feature="001-x",
                                          only=["T001"], model="impl-mid", invoke=agent)

    outcome = outcomes[0]
    assert len(agent.calls) == 1
    assert outcome.status == "gate_failed"
    assert "escalation stopped: environment failure (import_path)" in outcome.detail
    blockers = (esc / ".dk/specs/001-x/memory/blockers.md").read_text()
    assert "T001: environment failure (import_path)" in blockers
    assert "No module named 'mypkg'" in blockers
    record = Ledger(esc).load(outcome.run_id)
    assert record["result"]["escalation"]["environment"]["category"] == "import_path"


def test_a_missing_submodule_is_the_tasks_own_failure_and_still_escalates(esc):
    """Conservative: `pkg.sub` missing is unfinished work, not the environment."""
    _write(esc, "src/mypkg/__init__.py", "")
    _write(esc, "check.sh",
           "grep -q good src/a.txt || { echo \"No module named 'mypkg.sub'\"; exit 1; }\n")
    _gates(esc, "sh check.sh")
    _commit(esc, "a gate on a submodule")
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "bad\n"}},
                               {"writes": {"src/a.txt": "good\n"}}]})
    outcome = implement_task_escalating(esc, agent="claude", feature="001-x", task_id="T001",
                                        model="impl-mid", invoke=agent, settings=_settings())
    assert outcome.status == "done"
    assert [c["model"] for c in agent.calls] == ["impl-mid", "impl-premium"]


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


@pytest.mark.parametrize("cap, expected", [
    (0, ["docs-cheap"]),
    (1, ["docs-cheap", "impl-mid"]),
    (2, ["docs-cheap", "impl-mid", "impl-premium"]),
    (5, ["docs-cheap", "impl-mid", "impl-premium"]),  # the chain's top ends it
])
def test_the_cap_is_respected(esc, cap, expected):
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "x\n"}, "outcome": "model_error"}]})
    outcome = implement_task_escalating(
        esc, agent="claude", feature="001-x", task_id="T001", model="docs-cheap",
        invoke=agent, settings=_settings(max_escalations=cap))
    assert [c["model"] for c in agent.calls] == expected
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


def test_a_kind_with_no_chain_is_a_no_op(esc):
    agent = Scripted({"T001": [{"writes": {"src/a.txt": "bad\n"}}]})
    outcome = implement_task_escalating(
        esc, agent="claude", feature="001-x", task_id="T001", model="impl-mid",
        invoke=agent, settings=_settings(chain={"docs": ("docs-cheap", "impl-mid")}))
    assert len(agent.calls) == 1 and outcome.status == "gate_failed"


# ---------- swarm lanes ----------

def test_swarm_lanes_escalate_independently(esc):
    from dkify.pipeline.swarm import run_swarm

    _gates(esc, 'test ! -f src/a.txt || test "$(cat src/a.txt)" = good')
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
    assert [c["model"] for c in agent.by_task("T001")] == ["docs-cheap", "impl-mid"]
    assert [c["model"] for c in agent.by_task("T002")] == ["docs-cheap"]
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

@pytest.mark.parametrize("text, kwargs, category", [
    ("E   ModuleNotFoundError: No module named 'mypkg'", {"local_packages": {"mypkg"}},
     "import_path"),
    ("ModuleNotFoundError: No module named 'pytest'", {}, "import_path"),
    ("ImportError: No module named dkify.pipeline", {}, "import_path"),
    ("AssertionError: SRE module mismatch", {}, "import_path"),
    ("bash: line 1: ruff: command not found", {"tools": {"ruff"}}, "tool_missing"),
])
def test_gate_environment_signatures(text, kwargs, category):
    hit = policy().classify_environment_failure(text, source="gate", **kwargs)
    assert hit is not None and hit.category == category and not hit.retry_later


@pytest.mark.parametrize("text, kwargs", [
    ("ModuleNotFoundError: No module named 'mypkg.sub'", {"local_packages": {"mypkg"}}),
    ("ModuleNotFoundError: No module named 'requests'", {}),      # the task's dependency
    ("mytool: command not found", {"tools": {"pytest"}}),         # not the gate's tool
    ("assert resp.status == 429  # Too Many Requests", {}),       # a project's own test
    ("FAILED tests/test_auth.py - ANTHROPIC_API_KEY is not set", {}),
])
def test_gate_output_that_is_the_codes_fault_is_not_environment(text, kwargs):
    assert policy().classify_environment_failure(text, source="gate", **kwargs) is None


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
        "No module named 'dkify' at /tmp/run-1/x 2026-09-25T10:00:00Z", source="gate")
    b = P.classify_environment_failure(
        "No module named 'dkify' at /tmp/run-2/y 2026-09-26T11:00:00Z", source="gate")
    assert a.signature == b.signature
