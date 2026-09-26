"""Explicit review consent, dispatch policy and fail-closed verdicts. [TESTE]"""

from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from dkify.config import read_config, write_config
from dkify.ledger import Ledger, Run, make_run_id, utc_now
from dkify.pipeline.implement import implement_feature
from dkify.pipeline.reviewer import (
    ReviewerConfigError,
    select_reviewer,
    validate_verdict,
)
from dkify.pipeline.swarm import run_swarm
from dkify.runtime.result import Result
from tests.test_implement_engine import FakeAgent, _gates_committed

pytest_plugins = ("tests.test_implement_engine",)


@pytest.fixture
def ready(project, monkeypatch):
    cfg = read_config(project)
    cfg["ai"] = ["claude", "codex", "opencode"]
    write_config(project, cfg)
    _gates_committed(project, "true")
    monkeypatch.setattr(
        "dkify.pipeline.reviewer.shutil.which", lambda name: "/bin/" + name
    )
    return project


def enable(root, **options):
    path = root / ".dk/gates.yaml"
    data = yaml.safe_load(path.read_text())
    data["reviewer"] = {"schema": "dk.reviewer.v1", "enabled": True, **options}
    path.write_text(yaml.safe_dump(data))
    # Swarm creates a worktree from committed settings.
    from dkify.pipeline import gitops

    gitops.commit(root, "review settings", author="Test <test@example.com>")


class ReviewingAgent(FakeAgent):
    def __init__(self, verdict=None, review_outcome="done"):
        super().__init__(writes={"src/a.txt": "review me\n", "src/b.txt": "second\n"})
        self.verdict = verdict or {
            "score": 4,
            "approved": True,
            "blockers": [],
            "nits": [],
        }
        self.review_outcome = review_outcome
        self.reviews = []

    def __call__(self, agent, command, *, project_root, **kwargs):
        if command != "dk.review":
            return super().__call__(agent, command, project_root=project_root, **kwargs)
        self.reviews.append((agent, kwargs))
        run = Run(
            run_id=make_run_id(command, agent),
            command=command,
            agent=agent,
            parent_run_id=kwargs["parent_run_id"],
            outcome=self.review_outcome,
            started_at=utc_now(),
            ended_at=utc_now(),
        )
        result = Result(ok=True, outcome="done", payload=self.verdict, channel="file")
        Ledger(project_root).save(run)
        return SimpleNamespace(run=run, result=result)


def test_legacy_true_does_not_opt_in_and_no_review_overrides(ready):
    path = ready / ".dk/gates.yaml"
    path.write_text("gates: []\nreviewer:\n  enabled: true\n")
    assert not select_reviewer(ready, "claude").enabled
    enable(ready)
    assert not select_reviewer(ready, "claude", no_review=True).enabled
    agent = ReviewingAgent()
    _, outcomes = implement_feature(
        ready,
        agent="claude",
        feature="001-x",
        only=["T001"],
        invoke=agent,
        no_review=True,
    )
    assert outcomes[0].status == "done"
    assert not agent.reviews


def test_reviewer_selection_never_silently_substitutes(ready, monkeypatch):
    enable(ready)
    assert select_reviewer(ready, "claude").agent == "codex"
    with pytest.raises(ReviewerConfigError, match="configured ai"):
        select_reviewer(ready, "claude", reviewer="goose")
    with pytest.raises(ReviewerConfigError, match="Self-review"):
        select_reviewer(ready, "claude", reviewer="claude")
    assert (
        select_reviewer(
            ready, "claude", reviewer="claude", allow_self_review=True
        ).agent
        == "claude"
    )
    assert select_reviewer(ready, "claude", reviewer="opencode").unavailable
    monkeypatch.setattr("dkify.pipeline.reviewer.shutil.which", lambda name: None)
    assert select_reviewer(ready, "claude").unavailable


def test_review_approval_links_verdict_to_task_before_commit(ready):
    enable(ready)
    agent = ReviewingAgent()
    _, outcomes = implement_feature(
        ready, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    outcome = outcomes[0]
    assert outcome.status == "done" and outcome.commit_sha
    assert len(agent.reviews) == 1 and agent.reviews[0][0] == "codex"
    record = Ledger(ready).load(outcome.run_id)
    assert record["result"]["reviewer"]["verdict"]["approved"] is True
    assert agent.reviews[0][1]["parent_run_id"] == outcome.run_id
    assert agent.reviews[0][1]["timeout_s"] == 300


def test_rejection_rolls_back_task_keeps_blocker_and_does_not_tick(ready):
    enable(ready)
    agent = ReviewingAgent(
        {"score": 2, "approved": False, "blockers": ["Missing auth check"], "nits": []}
    )
    _, outcomes = implement_feature(
        ready, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    assert outcomes[0].status == "reviewer_rejected"
    assert not (ready / "src/a.txt").exists()
    assert "[ ] T001" in (ready / ".dk/specs/001-x/tasks.md").read_text()
    assert (
        "Missing auth check"
        in (ready / ".dk/specs/001-x/memory/blockers.md").read_text()
    )
    record = Ledger(ready).load(outcomes[0].run_id)
    assert (Path(record["worktree"]) / "src/a.txt").exists()
    assert record["result"]["reviewer"]["verdict"]["score"] == 2


@pytest.mark.parametrize(
    "outcome, verdict",
    [
        ("timeout", None),
        ("no_result", None),
        (
            "done",
            {"score": 5, "approved": True, "blockers": ["contradiction"], "nits": []},
        ),
        ("done", {"score": 5}),
    ],
)
def test_unavailable_or_malformed_review_preserves_work(ready, outcome, verdict):
    enable(ready)
    agent = ReviewingAgent(verdict, review_outcome=outcome)
    _, outcomes = implement_feature(
        ready, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    assert outcomes[0].status == "reviewer_unavailable"
    record = Ledger(ready).load(outcomes[0].run_id)
    assert (Path(record["worktree"]) / "src/a.txt").exists()
    assert not (ready / "src/a.txt").exists()
    assert "[ ] T001" in (ready / ".dk/specs/001-x/tasks.md").read_text()
    assert outcomes[0].commit_sha is None


class FailingReviewAgent(ReviewingAgent):
    """A reviewer whose run fails with its own error text, as a provider would."""

    def __call__(self, agent, command, *, project_root, **kwargs):
        completed = super().__call__(agent, command, project_root=project_root, **kwargs)
        if command == "dk.review":
            completed.run.error = "RateLimitError (HTTP 429): slow down"
        return completed


def test_the_implement_run_carries_the_review_run_failure(ready):
    enable(ready)
    agent = FailingReviewAgent(review_outcome="model_error")
    _, outcomes = implement_feature(
        ready, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    assert outcomes[0].status == "reviewer_unavailable"
    record = Ledger(ready).load(outcomes[0].run_id)
    reviewer = record["result"]["reviewer"]
    assert reviewer["cause"] == "model_error"
    assert "HTTP 429" in reviewer["detail"] and reviewer["run_id"] in reviewer["detail"]
    assert "HTTP 429" in record["error"]
    assert Ledger(ready).load(reviewer["run_id"])["error"].startswith("RateLimitError")


def test_a_malformed_verdict_is_a_contract_error_on_the_implement_run(ready):
    enable(ready)
    agent = ReviewingAgent({"approved": False, "blockers": [], "nits": []})
    _, outcomes = implement_feature(
        ready, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    assert outcomes[0].status == "reviewer_unavailable"
    reviewer = Ledger(ready).load(outcomes[0].run_id)["result"]["reviewer"]
    assert reviewer["cause"] == "reviewer_contract_error"
    assert "complete verdict" in reviewer["detail"]


def test_missing_reviewer_stops_before_any_dispatch(ready, monkeypatch):
    enable(ready)
    monkeypatch.setattr("dkify.pipeline.reviewer.shutil.which", lambda name: None)
    agent = ReviewingAgent()
    _, outcomes = implement_feature(
        ready, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    assert outcomes[0].status == "reviewer_unavailable"
    assert agent.calls == agent.reviews == []


def test_swarm_uses_reviewer_and_retains_unavailable_worker(ready):
    enable(ready)
    from dkify.graph import build_graph, save_graph

    save_graph(ready, build_graph(ready))
    agent = ReviewingAgent(review_outcome="timeout")
    _, waves = run_swarm(ready, agent="claude", feature="001-x", invoke=agent)
    assert waves[0].workers[0].status == "reviewer_unavailable"
    assert not (ready / "src/a.txt").exists()
    assert "[ ] T001" in (ready / ".dk/specs/001-x/tasks.md").read_text()
    assert agent.reviews


def test_verdict_rejects_boolean_score_and_extra_keys():
    with pytest.raises(ValueError):
        validate_verdict({"score": True, "approved": False, "blockers": [], "nits": []})
    with pytest.raises(ValueError):
        validate_verdict(
            {"score": 5, "approved": True, "blockers": [], "nits": [], "extra": 1}
        )


def test_reviewer_cannot_alter_code_after_gates_and_still_approve(ready):
    enable(ready)

    class EditingReviewer(ReviewingAgent):
        def __call__(self, agent, command, *, project_root, **kwargs):
            result = super().__call__(
                agent, command, project_root=project_root, **kwargs
            )
            if command == "dk.review":
                (project_root / "src/a.txt").write_text("changed after verification")
            return result

    _, outcomes = implement_feature(
        ready, agent="claude", feature="001-x", only=["T001"], invoke=EditingReviewer()
    )
    assert outcomes[0].status == "reviewer_unavailable"
    assert outcomes[0].commit_sha is None
    assert "[ ] T001" in (ready / ".dk/specs/001-x/tasks.md").read_text()


class NormalizedNegativeReviewer(ReviewingAgent):
    """Parse the real rc5 Goose envelope, rather than fabricating normalized status."""
    def __init__(self, *, envelope=None, exit_code=0, operational_outcome=None):
        super().__init__()
        import json
        from pathlib import Path
        self.envelope = envelope or json.loads((Path(__file__).parent/'fixtures/reviewer-negative-envelope.json').read_text())
        self.exit_code = exit_code
        self.operational_outcome = operational_outcome

    def __call__(self, agent, command, *, project_root, **kwargs):
        if command != 'dk.review':
            return super().__call__(agent,command,project_root=project_root,**kwargs)
        import json
        from dkify.runtime.result import read_result
        run=Run(run_id=make_run_id(command,agent),command=command,agent=agent,
                parent_run_id=kwargs['parent_run_id'],started_at=utc_now(),ended_at=utc_now())
        raw=dict(self.envelope,run_id=run.run_id)
        path=project_root/'.dk/runs'/run.run_id/'result.json';path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(raw))
        result=read_result(path,run_id=run.run_id,command=command)
        run.outcome=self.operational_outcome or result.outcome
        if self.exit_code:run.error='nonzero reviewer exit'
        Ledger(project_root).save(run)
        return SimpleNamespace(run=run,result=result,exit_code=self.exit_code)


def test_real_negative_envelope_rolls_back_task_and_preserves_unrelated_work(ready):
    from dkify.pipeline import gitops
    enable(ready)
    unrelated=ready/'unrelated.txt';unrelated.write_text('committed original\n')
    gitops.commit(ready,'unrelated baseline',author='Test <test@example.com>')
    _,outcomes=implement_feature(ready,agent='claude',feature='001-x',only=['T001'],invoke=NormalizedNegativeReviewer())
    assert outcomes[0].status=='reviewer_rejected'
    assert not (ready/'src/a.txt').exists()
    rec = Ledger(ready).load(outcomes[0].run_id)
    assert (Path(rec['worktree'])/'src/a.txt').exists()
    assert unrelated.read_text()=='committed original\n'
    assert '[ ] T001' in (ready/'.dk/specs/001-x/tasks.md').read_text()
    assert 'EXTERNAL-REVIEW-APPROVED' in (ready/'.dk/specs/001-x/memory/blockers.md').read_text()


@pytest.mark.parametrize('case',['timeout','error','approval','contradictory-approval','malformed','wrong-command'])
def test_negative_verdict_cannot_hide_operational_or_envelope_failures(ready,case):
    import copy
    enable(ready)
    agent=NormalizedNegativeReviewer();raw=copy.deepcopy(agent.envelope)
    if case=='timeout':agent.operational_outcome='timeout'
    elif case=='error':agent.exit_code=1
    elif case=='raw-blocked':raw['outcome']='blocked'
    elif case=='false-ok':raw['ok']=False
    elif case=='approval':raw['payload']={'score':5,'approved':True,'blockers':[],'nits':[]}
    elif case=='contradictory-approval':raw['payload']['approved']=True
    elif case=='malformed':raw['payload']={'score':2}
    elif case=='wrong-command':raw['command']='dk-implement'
    elif case=='forged-marker':raw.update(outcome='blocked',_blocked_from_done=True)
    agent.envelope=raw
    _,outcomes=implement_feature(ready,agent='claude',feature='001-x',only=['T001'],invoke=agent)
    assert outcomes[0].status=='reviewer_unavailable'
    rec = Ledger(ready).load(outcomes[0].run_id)
    assert (Path(rec['worktree'])/'src/a.txt').exists()
    assert not (ready/'src/a.txt').exists()
    assert '[ ] T001' in (ready/'.dk/specs/001-x/tasks.md').read_text()


@pytest.mark.parametrize('operational_outcome',['timeout','model_error','no_result'])
def test_operational_review_ledger_survives_absent_verdict(ready,operational_outcome):
    enable(ready)
    agent=NormalizedNegativeReviewer(operational_outcome=operational_outcome)
    agent.envelope['payload']={}
    _,outcomes=implement_feature(ready,agent='claude',feature='001-x',only=['T001'],invoke=agent)
    assert outcomes[0].status=='reviewer_unavailable'
    records=[Ledger(ready).load(row['run_id']) for row in Ledger(ready).index()]
    reviewed=next(row for row in records if row['command']=='dk-review')
    assert reviewed['outcome']==operational_outcome
    rec = Ledger(ready).load(outcomes[0].run_id)
    assert (Path(rec['worktree'])/'src/a.txt').exists()
    assert not (ready/'src/a.txt').exists()


@pytest.mark.parametrize('case', ['valid', 'nonzero', 'timeout', 'approval', 'malformed', 'wrong-command', 'wrong-run', 'untrusted-channel', 'failed-gate', 'missing-tool-gate'])
def test_retained_arc_explicit_negative_review(ready, case):
    """Actual rc6 ARC verdict: a clean negative review is not unavailable. [NOLOG]"""
    from pathlib import Path
    import json
    from dkify.pipeline import gitops
    raw = json.loads((Path(__file__).parent / 'fixtures/reviewer-explicit-gate-failed.json').read_text())
    enable(ready)
    unrelated = ready / 'unrelated.txt'
    unrelated.write_text('baseline\n')
    gitops.commit(ready, 'unrelated baseline', author='Test <test@example.com>')
    agent = NormalizedNegativeReviewer(envelope=raw)
    if case == 'nonzero': agent.exit_code = 1
    elif case == 'timeout': agent.operational_outcome = 'timeout'
    elif case == 'approval': raw['payload'] = {'score': 5, 'approved': True, 'blockers': [], 'nits': []}
    elif case == 'malformed': raw['payload'] = {'score': 2}
    elif case == 'wrong-command': raw['command'] = 'dk-implement'
    elif case == 'ok-true': raw['ok'] = True
    def invoke(*args, **kwargs):
        completed = agent(*args, **kwargs)
        if args[1] == 'dk.review':
            if case == 'wrong-run': completed.result.run_id = 'unrelated-review'
            if case == 'untrusted-channel': completed.result.channel = 'artifacts'
            if case in {'failed-gate', 'missing-tool-gate'}:
                from dkify.ledger.schema import GateResult
                completed.run.gates = [GateResult(name='review-check', command='review-check', exit_code=127 if case == 'missing-tool-gate' else 1)]
        return completed
    _, outcomes = implement_feature(ready, agent='claude', feature='001-x', only=['T001'], invoke=invoke)
    assert outcomes[0].status == ('reviewer_rejected' if case == 'valid' else 'reviewer_unavailable')
    assert outcomes[0].commit_sha is None
    assert not (ready / 'src/a.txt').exists()
    rec = Ledger(ready).load(outcomes[0].run_id)
    assert (Path(rec['worktree']) / 'src/a.txt').exists()
    assert '[ ] T001' in (ready / '.dk/specs/001-x/tasks.md').read_text()
    assert unrelated.read_text() == 'baseline\n'
    if case == 'valid':
        assert 'EXTERNAL-REVIEW-APPROVED' in (ready / '.dk/specs/001-x/memory/blockers.md').read_text()


@pytest.mark.parametrize('case', ['ok-true-gate-failed', 'raw-blocked', 'false-ok', 'forged-marker'])
def test_a_negative_verdict_in_a_contradictory_envelope_is_a_rejection(ready, case):
    """#253 (accepted proposal). A schema-valid `approved: false` verdict is recorded as
    `reviewer_rejected` with its blockers whatever the envelope's `ok`/`outcome` say, with
    a diagnostic naming the inconsistency. T008's goose review wrote `ok: true` beside
    `outcome: gate_failed` and was filed as `reviewer_unavailable`."""
    import copy
    import json
    enable(ready)
    if case == 'ok-true-gate-failed':
        raw = json.loads((Path(__file__).parent / 'fixtures/reviewer-explicit-gate-failed.json').read_text())
        raw['ok'] = True
        agent = NormalizedNegativeReviewer(envelope=raw)
    else:
        agent = NormalizedNegativeReviewer()
        raw = copy.deepcopy(agent.envelope)
        if case == 'raw-blocked': raw['outcome'] = 'blocked'
        elif case == 'false-ok': raw['ok'] = False
        elif case == 'forged-marker': raw.update(outcome='blocked', _blocked_from_done=True)
        agent.envelope = raw
    _, outcomes = implement_feature(ready, agent='claude', feature='001-x', only=['T001'], invoke=agent)
    assert outcomes[0].status == 'reviewer_rejected'
    assert outcomes[0].commit_sha is None
    assert not (ready / 'src/a.txt').exists()
    rec = Ledger(ready).load(outcomes[0].run_id)
    assert (Path(rec['worktree']) / 'src/a.txt').exists()
    assert rec['result']['reviewer']['outcome'] == 'reviewer_rejected'
    assert 'inconsistent' in rec['result']['reviewer']['trace']['envelope_diagnostic']
    assert 'EXTERNAL-REVIEW-APPROVED' in (ready / '.dk/specs/001-x/memory/blockers.md').read_text()
    review = Ledger(ready).load(rec['result']['reviewer']['run_id'])
    assert review['outcome'] == 'reviewer_rejected'
    assert 'inconsistent' in review['result']['envelope_diagnostic']


def test_an_approval_in_a_contradictory_envelope_is_still_refused(ready):
    """#253: only the negative side is relaxed. `approved: true` with `ok: true` beside
    `outcome: gate_failed` stays `reviewer_unavailable` and nothing commits."""
    import json
    enable(ready)
    raw = json.loads((Path(__file__).parent / 'fixtures/reviewer-explicit-gate-failed.json').read_text())
    raw['ok'] = True
    raw['payload'] = {'score': 5, 'approved': True, 'blockers': [], 'nits': []}
    _, outcomes = implement_feature(ready, agent='claude', feature='001-x', only=['T001'],
                                    invoke=NormalizedNegativeReviewer(envelope=raw))
    assert outcomes[0].status == 'reviewer_unavailable'
    assert outcomes[0].commit_sha is None


def test_interactive_verify_sends_the_review_to_a_real_reviewer(ready, monkeypatch):
    """Interactive `verify` handed the reviewer its own `_already_done` invoker. That
    invoker runs nothing and returns the TASK's run, so the "review" was the implement
    note, `validate_verdict` refused it as "no complete verdict", and the task's own
    ledger row was overwritten as reviewer_unavailable. No reviewer ever ran, for any
    agent. The review must go through the real headless transport."""
    from dkify.pipeline.interactive import begin_task, verify_task

    enable(ready)
    reviewer = ReviewingAgent()
    monkeypatch.setattr("dkify.runtime.invoke.run_headless", reviewer)
    opened = begin_task(ready, feature="001-x", task_id="T001")
    (ready / "src").mkdir(exist_ok=True)
    (ready / "src/a.txt").write_text("review me\n")

    outcome = verify_task(ready, run_id=opened.run_id, note="wrote src/a.txt")

    assert [(agent, kw["parent_run_id"]) for agent, kw in reviewer.reviews] == [
        ("codex", opened.run_id)
    ]
    assert outcome.status == "done" and outcome.commit_sha, outcome.detail
    record = Ledger(ready).load(opened.run_id)
    assert record["command"] == "dk-implement" and record["outcome"] == "done"
    review = record["result"]["reviewer"]
    assert review["run_id"] != opened.run_id, "the review is its own run, not the task's"
    assert review["verdict"]["approved"] is True


# ---------- #310: an evidenced empty done is judged, not hard-rejected ----------

CLAIM = {"by": "T013", "evidence": ["uv run pytest tests/test_stats.py -k json: 3 passed"]}


class AlreadySatisfiedAgent(ReviewingAgent):
    """T016's agent: the row was already built by a sibling, so it changes nothing and says
    why, with evidence, in `payload.already_satisfied`."""

    def __init__(self, claim=CLAIM, **kwargs):
        super().__init__(**kwargs)
        self.writes = {}
        self.claim = claim

    def __call__(self, agent, command, *, project_root, **kwargs):
        completed = super().__call__(agent, command, project_root=project_root, **kwargs)
        if command != "dk.review":
            completed.run.result = {**(completed.run.result or {}),
                                    "payload": {"already_satisfied": self.claim}}
            Ledger(project_root).save(completed.run)
        return completed


def test_an_already_satisfied_row_goes_to_review_and_lands_on_approval(ready):
    """#310. An empty `done` with evidence that the row already exists was hard-rejected
    ("no changes outside pipeline files") and halted the walk. It now runs the gates and
    goes to the reviewer with the evidence; an approval lands the row."""
    enable(ready)
    agent = AlreadySatisfiedAgent()
    _, outcomes = implement_feature(ready, agent="claude", feature="001-x", only=["T001"],
                                    invoke=agent)
    assert outcomes[0].status == "done", outcomes[0].detail
    assert len(agent.reviews) == 1
    body = agent.reviews[0][1]["body"]
    assert "ALREADY satisfied" in body and "3 passed" in body and "T013" in body
    record = Ledger(ready).load(outcomes[0].run_id)
    assert record["result"]["already_satisfied"]
    assert "- [x] T001" in (ready / ".dk/specs/001-x/tasks.md").read_text()


def test_an_already_satisfied_claim_the_reviewer_rejects_does_not_land(ready):
    enable(ready)
    agent = AlreadySatisfiedAgent(verdict={"score": 1, "approved": False,
                                           "blockers": ["--json is not implemented"],
                                           "nits": []})
    _, outcomes = implement_feature(ready, agent="claude", feature="001-x", only=["T001"],
                                    invoke=agent)
    assert outcomes[0].status == "reviewer_rejected"
    assert "- [ ] T001" in (ready / ".dk/specs/001-x/tasks.md").read_text()


@pytest.mark.parametrize("claim", [None, "", [], {}, True])
def test_an_empty_done_without_evidence_is_still_rejected(ready, claim):
    """#55 defect 2 stands: no evidence (or an empty one) is the false done, and it never
    reaches the reviewer."""
    enable(ready)
    agent = AlreadySatisfiedAgent(claim=claim)
    _, outcomes = implement_feature(ready, agent="claude", feature="001-x", only=["T001"],
                                    invoke=agent)
    assert outcomes[0].status == "rejected"
    assert "no changes outside pipeline files" in outcomes[0].detail
    assert agent.reviews == []


def test_an_already_satisfied_claim_without_a_reviewer_is_rejected_and_says_why(ready):
    agent = AlreadySatisfiedAgent()
    _, outcomes = implement_feature(ready, agent="claude", feature="001-x", only=["T001"],
                                    invoke=agent)
    assert outcomes[0].status == "rejected"
    assert "already satisfied" in outcomes[0].detail
    assert "no reviewer" in outcomes[0].detail


def test_three_approving_already_satisfied_lanes_land_in_swarm(ready):
    """#310 in swarm lanes (#427 review). Lanes run with tick=False, so an approved
    already-satisfied `done` had no commit; swarm reported it failed and never ticked it.
    An approved no-commit `done` is a landing: every lane is ticked on the target."""
    from dkify.pipeline.implement import task_view
    from dkify.pipeline.swarm import run_swarm
    from tests.test_implement_engine import LANE_FILES, TASKS_MD, _pipeline_wave

    _pipeline_wave(ready)
    enable(ready)
    agent = AlreadySatisfiedAgent()
    parent, waves = run_swarm(ready, agent="claude", feature="001-x", max_workers=4,
                              invoke=agent)
    assert [w.status for w in waves[0].workers] == ["merged"] * 3, waves[0].workers
    assert len(agent.reviews) == 3
    assert Ledger(ready).load(parent)["outcome"] == "done"
    tasks = (ready / TASKS_MD).read_text()
    for tid in LANE_FILES:
        assert f"- [x] {tid}" in tasks
    assert task_view(ready, "001-x").runnable == []


def test_recover_does_not_list_or_discard_a_no_commit_landed_lane(ready):
    """Bugbot Medium on 491217b. Swarm's no-commit landing (an approved already-satisfied
    lane) sets no commit sha, so `recover <swarm-id>` still listed the landed lane and
    `--discard` would have deleted its branch. A `done` lane whose row is ticked on the
    target is landed: not listed, and `--discard` skips it."""
    from typer.testing import CliRunner
    from dkify.cli import app
    from dkify.pipeline import gitops
    from dkify.pipeline.swarm import run_swarm
    from tests.test_implement_engine import _pipeline_wave

    _pipeline_wave(ready)
    enable(ready)
    parent, waves = run_swarm(ready, agent="claude", feature="001-x", max_workers=4,
                              invoke=AlreadySatisfiedAgent())
    assert [w.status for w in waves[0].workers] == ["merged"] * 3
    branches = [w.branch for w in waves[0].workers]
    runner = CliRunner()
    listed = runner.invoke(app, ["implement", "recover", parent], env={"COLUMNS": "300"})
    assert listed.exit_code == 0, listed.output
    assert not [line for line in listed.output.splitlines() if " T00" in line], listed.output
    gone = runner.invoke(app, ["implement", "recover", parent, "--discard", "T001"])
    assert gone.exit_code == 0, gone.output
    assert "already landed" in gone.output
    assert gitops.branch_exists(ready, branches[0])
