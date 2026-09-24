"""Intent cannot execute, stale evidence fails closed, imports retain provenance. [TESTE]"""

from types import SimpleNamespace

import pytest
import yaml

from dkify.graph import build_graph, staleness
from dkify.graph.model import Edge, Graph, Node
from dkify.graph.triage import TriageError, import_triage, parse_triage, triage_waves
from dkify.ledger import Ledger, Run, make_run_id, utc_now
from dkify.pipeline.implement import implement_feature, implement_task, mark_done
from dkify.pipeline.refinement import (
    RefinementRequired,
    certify_refinement,
    require_refinement,
)
from dkify.pipeline.swarm import run_swarm
from dkify.pipeline.triage import refine_intent
from tests.test_implement_engine import FakeAgent

pytest_plugins = ("tests.test_implement_engine",)


def triage_data():
    return {
        "schema": "dk.triage.v1",
        "id": "audit",
        "source_revision": "abc123",
        "verified_by": "reviewer",
        "intents": [
            {
                "id": "api",
                "kind": "issue",
                "repository": "data-kinetic/carbon",
                "number": 12,
                "title": "Add endpoint",
                "source": "https://github.com/data-kinetic/carbon/issues/12",
            },
            {
                "id": "client",
                "kind": "issue",
                "repository": "data-kinetic/dkify",
                "number": 13,
                "title": "Use endpoint",
                "source": "https://github.com/data-kinetic/dkify/issues/13",
                "needs": ["api"],
            },
        ],
        "batches": [
            {"id": "api", "intents": ["api"]},
            {"id": "client", "intents": ["client"]},
        ],
    }


def imported(root, data=None):
    source = root / "input.yaml"
    source.write_text(yaml.safe_dump(data or triage_data()))
    return import_triage(root, source)


def test_triage_is_idempotent_and_never_emits_execution_tasks(tmp_path):
    path = imported(tmp_path)
    before = path.read_bytes()
    assert imported(tmp_path) == path and path.read_bytes() == before
    graph = build_graph(tmp_path)
    assert len(graph.of_type("issue")) == 2
    assert graph.waves() == []
    assert triage_waves(graph) == [["batch:audit/api"], ["batch:audit/client"]]
    issue = graph.node("issue:data-kinetic/carbon#12")
    assert issue.attrs["executable"] is False
    assert issue.attrs["provenance"][0]["source_revision"] == "abc123"
    data = triage_data()
    data["intents"][0]["title"] = "Conflicting version"
    with pytest.raises(TriageError, match="different content"):
        imported(tmp_path, data)


def test_reimport_same_issue_deduplicates_across_artifacts_and_detects_conflicts(
    tmp_path,
):
    imported(tmp_path)
    data = triage_data()
    data["id"] = "second-review"
    data["verified_by"] = "second reviewer"
    imported(tmp_path, data)
    graph = build_graph(tmp_path)
    assert len(graph.of_type("issue")) == 2
    assert len(graph.node("issue:data-kinetic/carbon#12").attrs["provenance"]) == 2
    data["id"] = "conflict"
    data["intents"][0]["title"] = "Changed requirement"
    imported(tmp_path, data)
    with pytest.raises(TriageError, match="conflicting"):
        triage_waves(build_graph(tmp_path))


def test_triage_rejects_task_intent_unknown_dependency_and_cycle(tmp_path):
    data = triage_data()
    data["intents"][0]["kind"] = "task"
    with pytest.raises(TriageError, match="cannot be task"):
        parse_triage(yaml.safe_dump(data))
    data = triage_data()
    data["intents"][0]["needs"] = ["missing"]
    with pytest.raises(TriageError, match="unknown intent"):
        parse_triage(yaml.safe_dump(data))
    data = triage_data()
    data["intents"][0]["needs"] = ["client"]
    with pytest.raises(TriageError, match="cycle"):
        imported(tmp_path, data)
    assert not (tmp_path / ".dk/triage/audit.yaml").exists()


def test_severity_requires_verified_provenance():
    data = triage_data()
    data["intents"][0]["severity"] = {"level": "P0"}
    with pytest.raises(TriageError, match="severity"):
        parse_triage(yaml.safe_dump(data))


def test_new_and_changed_triage_is_graph_staleness(tmp_path):
    original = build_graph(tmp_path)
    path = imported(tmp_path)
    assert ".dk/triage/audit.yaml" in staleness(tmp_path, original)
    graph = build_graph(tmp_path)
    path.write_text(path.read_text() + "\n# source reviewed\n")
    assert ".dk/triage/audit.yaml" in staleness(tmp_path, graph)


def test_unknown_or_intent_dependency_never_becomes_executable_final_wave():
    graph = Graph(
        nodes=[Node("task:f/T001", "task"), Node("issue:repo#1", "issue")],
        edges=[Edge("task:f/T001", "issue:repo#1", "depends-on")],
    )
    assert graph.waves() == []


@pytest.mark.parametrize("engine", ["task", "feature", "swarm"])
def test_tasks_only_input_cannot_dispatch(project, engine):
    (project / ".dk/specs/001-x/spec.md").unlink()
    agent = FakeAgent(writes={"src/a.txt": "must not execute"})
    with pytest.raises(RefinementRequired, match="missing spec.md"):
        if engine == "task":
            implement_task(
                project, agent="claude", feature="001-x", task_id="T001", invoke=agent
            )
        elif engine == "feature":
            implement_feature(project, agent="claude", feature="001-x", invoke=agent)
        else:
            run_swarm(project, agent="claude", feature="001-x", invoke=agent)
    assert not agent.calls


def test_adoption_is_explicit_and_hashes_content_not_completion_marks(project):
    require_refinement(project, "001-x")
    mark_done(project, "001-x", "T001")
    require_refinement(project, "001-x")
    path = project / ".dk/specs/001-x/plan.md"
    path.write_text("New unreviewed approach")
    with pytest.raises(RefinementRequired, match="stale"):
        require_refinement(project, "001-x")
    certify_refinement(project, "001-x", adopted=True)
    require_refinement(project, "001-x")


def test_adoption_requires_clarification_and_confined_feature_paths(project):
    spec = project / ".dk/specs/001-x/spec.md"
    spec.write_text("# Feature without decisions\n")
    with pytest.raises(RefinementRequired, match="clarification"):
        certify_refinement(project, "001-x", adopted=True)
    decisions = project / ".dk/specs/001-x/decisions.md"
    decisions.write_text("Accepted: existing API behavior is preserved.\n")
    certify_refinement(
        project, "001-x", adopted=True, clarify_evidence=".dk/specs/001-x/decisions.md"
    )
    require_refinement(project, "001-x")
    with pytest.raises(RefinementRequired, match="inside"):
        certify_refinement(project, "001-x", adopted=True, clarify_evidence="README.md")
    with pytest.raises(RefinementRequired, match="one directory"):
        require_refinement(project, "../outside")


class RefiningAgent:
    def __init__(self, blocked=None):
        self.calls = []
        self.blocked = blocked

    def __call__(self, agent, command, *, project_root, parent_run_id, **kwargs):
        self.calls.append(command)
        directory = project_root / ".dk/specs/009-intent"
        directory.mkdir(parents=True, exist_ok=True)
        outputs = {
            "dk-specify": ("spec.md", "# Endpoint\n"),
            "dk-clarify": (
                "spec.md",
                "# Endpoint\n## Clarifications\nAccepted authentication contract.\n",
            ),
            "dk-plan": ("plan.md", "Build and verify the endpoint.\n"),
            "dk-tasks": (
                "tasks.md",
                "- [ ] T001 Implement endpoint — `src/endpoint.py`\n",
            ),
        }
        touched = []
        if command in outputs:
            name, text = outputs[command]
            (directory / name).write_text(text)
            touched = [f".dk/specs/009-intent/{name}"]
        run = Run(
            run_id=make_run_id(command, agent),
            command=command,
            kind="phase",
            agent=agent,
            parent_run_id=parent_run_id,
            outcome="blocked" if command == self.blocked else "done",
            started_at=utc_now(),
            ended_at=utc_now(),
            files_touched=touched,
        )
        if command == "dk-clarify" and command != self.blocked:
            from dkify.pipeline.clarification import unresolved
            pending = unresolved(Ledger(project_root), parent_run_id)
            if pending:
                run.result["payload"] = {"questions_resolved": 1, "resolved_blockers": [pending["run_id"]]}
                with (directory / "spec.md").open("a") as spec:
                    spec.write("\nQ: Which authentication contract?\nA: The reviewed project contract.\n")
        if command == "dk-analyze":
            # `loop_until: no_high` needs an explicit dk.findings.v1 all-clear; an absent
            # report fails closed (DK-OS item 20).
            run.result["payload"] = {"findings": []}
        Ledger(project_root).save(run)
        return SimpleNamespace(run=run)


def test_conductor_refines_before_tasks_and_reimport_resumes_same_feature(project):
    imported(project)
    agent = RefiningAgent()
    identity = "issue:data-kinetic/carbon#12"
    rid, _outcomes = refine_intent(project, identity, agent="claude", invoke=agent)
    assert agent.calls[:4] == ["dk-specify", "dk-clarify", "dk-plan", "dk-tasks"]
    assert require_refinement(project, "009-intent")["mode"] == "pipeline"
    record = Ledger(project).load(rid)
    assert record["result"]["intent"]["id"] == identity
    assert record["outcome"] == "done"
    count = len(agent.calls)
    assert refine_intent(project, identity, agent="claude", invoke=agent) == (rid, [])
    assert len(agent.calls) == count
    assert not any("implement" in call for call in agent.calls)


def test_conductor_blocked_clarification_never_creates_tasks_or_success(project):
    imported(project)
    agent = RefiningAgent(blocked="dk-clarify")
    rid, _outcomes = refine_intent(
        project, "issue:data-kinetic/carbon#12", agent="claude", invoke=agent
    )
    assert agent.calls == ["dk-specify", "dk-clarify"]
    assert Ledger(project).load(rid)["outcome"] == "blocked"
    assert not (project / ".dk/specs/009-intent/tasks.md").exists()
    with pytest.raises(RefinementRequired):
        require_refinement(project, "009-intent")


def test_conductor_cannot_refine_a_dependent_intent_before_its_prerequisite(project):
    imported(project)
    agent = RefiningAgent()
    with pytest.raises(TriageError, match="prerequisite"):
        refine_intent(
            project, "issue:data-kinetic/dkify#13", agent="claude", invoke=agent
        )
    assert agent.calls == []


def test_blocked_refinement_resume_retries_clarification_before_later_phases(project):
    imported(project)
    first = RefiningAgent(blocked="dk-clarify")
    identity = "issue:data-kinetic/carbon#12"
    rid, _ = refine_intent(project, identity, agent="claude", invoke=first)
    resumed = RefiningAgent()
    next_rid, _ = refine_intent(project, identity, agent="claude", invoke=resumed)
    assert next_rid == rid
    assert resumed.calls[:3] == ["dk-clarify", "dk-plan", "dk-tasks"]
    assert Ledger(project).load(rid)["outcome"] == "done"


def test_arbitrary_task_id_cannot_bypass_a_valid_feature_certificate(project):
    agent = FakeAgent(writes={"src/a.txt": "must not execute"})
    with pytest.raises(RefinementRequired, match="not a pending row"):
        implement_task(project, agent="claude", feature="001-x", task_id="issue#12", invoke=agent)
    assert not agent.calls
