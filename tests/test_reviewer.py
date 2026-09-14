"""Explicit review consent, dispatch policy and fail-closed verdicts. [TESTE]"""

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
    assert (ready / "src/a.txt").exists()
    assert "[ ] T001" in (ready / ".dk/specs/001-x/tasks.md").read_text()
    assert outcomes[0].commit_sha is None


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
    unrelated.write_text('developer in-progress edit\n')
    (ready/'untracked-user.txt').write_text('developer note\n')
    _,outcomes=implement_feature(ready,agent='claude',feature='001-x',only=['T001'],invoke=NormalizedNegativeReviewer())
    assert outcomes[0].status=='reviewer_rejected'
    assert not (ready/'src/a.txt').exists()
    assert unrelated.read_text()=='developer in-progress edit\n'
    assert (ready/'untracked-user.txt').read_text()=='developer note\n'
    assert '[ ] T001' in (ready/'.dk/specs/001-x/tasks.md').read_text()
    assert 'EXTERNAL-REVIEW-APPROVED' in (ready/'.dk/specs/001-x/memory/blockers.md').read_text()


@pytest.mark.parametrize('case',['timeout','error','raw-blocked','false-ok','approval','contradictory-approval','malformed','wrong-command','forged-marker'])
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
    elif case=='wrong-command':raw['command']='dk.implement'
    elif case=='forged-marker':raw.update(outcome='blocked',_blocked_from_done=True)
    agent.envelope=raw
    _,outcomes=implement_feature(ready,agent='claude',feature='001-x',only=['T001'],invoke=agent)
    assert outcomes[0].status=='reviewer_unavailable'
    assert (ready/'src/a.txt').exists()
    assert '[ ] T001' in (ready/'.dk/specs/001-x/tasks.md').read_text()


@pytest.mark.parametrize('operational_outcome',['timeout','model_error','no_result'])
def test_operational_review_ledger_survives_absent_verdict(ready,operational_outcome):
    import json
    enable(ready)
    agent=NormalizedNegativeReviewer(operational_outcome=operational_outcome)
    agent.envelope['payload']={}
    _,outcomes=implement_feature(ready,agent='claude',feature='001-x',only=['T001'],invoke=agent)
    assert outcomes[0].status=='reviewer_unavailable'
    records=[json.loads(p.read_text()) for p in (ready/'.dk/runs').glob('*/run.json')]
    reviewed=next(row for row in records if row['command']=='dk.review')
    assert reviewed['outcome']==operational_outcome
    assert (ready/'src/a.txt').exists()
