"""The Feature section of run sync, and the `dk.graph.v1` / `dk.stage-status.v1` schemas
DK-OS pins for it (#400). [NOLOG]

Every document validated here is built by the real builders from a fixture feature — the
same way `tests/test_routing_schema.py` holds `dk.routing.v1` to its loader — so a schema
that rejects what dkify actually sends is a red build, not a surprise at DK-OS.
"""

import json
import re
from pathlib import Path
from uuid import NAMESPACE_URL, uuid4, uuid5

import jsonschema
import pytest

from dkify import feature_sync as fs
from dkify.graph import build_graph
from dkify.pipeline.stage import read_stage_status
from dkify.run_sync import _validate, content_hash, envelope, project_sync_run, sync_schema
from dkify.schemas import build_all

SCHEMAS = Path(__file__).resolve().parents[1] / "schemas"
SLUG = "007-demo"

TASKS = """# Tasks

## Phase 1 — Setup

- [x] T001 [model:small] Scaffold the package — `src/demo/__init__.py`
- [ ] T002 [P] [kind:docs] Write the guide — `docs/demo.md`

## Phase 2 — Build

- [ ] T003 [needs:T001] Add the model — `src/demo/model.py`
- [ ] T004 [needs:T003] [intent:verify] Check the model
- [ ] ⏸ T005 Later work — `src/demo/later.py`
"""

STAGES = """# Feature 007-demo — Stage Status (as of 2026-09-01)

**Pipeline state**: in-progress
**Current stage pointer**: Stage 2
**Last updated by**: /dk-stage close at 2026-09-20T10:15:00Z

## Stage 1 — Setup ✅

**Entry gate**: feature branch created and tasks.md generated
**Exit gate type**: runtime-green
**Exit gate**: all tests pass + PR merged
**Task range**: T001-T002

- ✅ T001 — scaffold
- ✅ T002 — guide

## Stage 2 — Build ⏳

**Entry gate**: Stage 1 merged + post-merge validation passed
**Exit gate type**: code-only-safe
**Exit gate**: code compiles + unit tests pass + fallback-safe + PR merged
**Task range**: T003-T005

- ⏳ T003 — model
- ⏳ T004 — check
- ⏸ T005 — later

## Stage 3 — Polish ⏳

**Entry gate**: Stage 2 merged
**Gate**: docs reviewed

## Next action

Run `/dk-stage exec` to continue Stage 2.
"""


def _feature(root: Path, *, stages: bool = True, tasks: bool = True) -> Path:
    d = root / ".dk" / "specs" / SLUG
    d.mkdir(parents=True)
    (d / "spec.md").write_text("# Spec\n")
    if tasks:
        (d / "tasks.md").write_text(TASKS)
    if stages:
        (d / "stage-status.md").write_text(STAGES)
    return d


def _validator(name):
    return jsonschema.Draft202012Validator(json.loads((SCHEMAS / f"{name}.json").read_text()))


def _run_v2():
    return project_sync_run({"run_id": "r1", "command": "dk-implement", "kind": "command",
                             "outcome": "done", "feature": SLUG, "gates": []}, version=2)


# ---------- exported, committed, and the Python definitions ----------

@pytest.mark.parametrize("name", ["dk.graph.v1", "dk.stage-status.v1", "dk.run.sync.v2"])
def test_the_schema_is_exported_and_committed(name):
    built = build_all()[name]
    assert json.loads((SCHEMAS / f"{name}.json").read_text()) == built
    jsonschema.Draft202012Validator.check_schema(built)


# ---------- dk.graph.v1 is the document .dk/graph/graph.json holds ----------

def _graph_json(root: Path, *args: str) -> dict:
    """What an existing `dkify graph build` writes, run as a user would run it."""
    from typer.testing import CliRunner

    from dkify.cli import app

    import os
    cwd = os.getcwd()
    os.chdir(root)
    try:
        result = CliRunner().invoke(app, ["graph", "build", *args])
    finally:
        os.chdir(cwd)
    assert result.exit_code == 0, result.output
    return json.loads((root / ".dk/graph/graph.json").read_text())


@pytest.mark.parametrize("args", [(), ("--feature", SLUG)])
def test_the_graph_file_dkify_writes_validates(tmp_path, args):
    _feature(tmp_path)
    written = _graph_json(tmp_path, *args)
    assert written["schema"] == "dk.graph.v1"
    assert not list(_validator("dk.graph.v1").iter_errors(written))


def test_this_repositorys_committed_graph_validates():
    committed = Path(__file__).resolve().parents[1] / ".dk/graph/graph.json"
    if not committed.is_file():
        pytest.skip("no committed graph")
    assert not list(_validator("dk.graph.v1").iter_errors(json.loads(committed.read_text())))


def test_the_sync_graph_is_that_file_plus_the_derived_fields(tmp_path):
    _feature(tmp_path)
    written = _graph_json(tmp_path, "--feature", SLUG)
    graph = fs.feature_graph(tmp_path, SLUG)
    derived = ("form", "waves", "critical_path", "summary")
    assert {k: v for k, v in graph.items() if k not in derived} == written
    assert not list(_validator("dk.graph.v1").iter_errors(graph))
    assert graph["form"] == "full"
    # Phase 2 waits for ALL of phase 1 (inferred), so the pending T002 goes first; the
    # held T005 is never scheduled.
    t = lambda n: f"task:{SLUG}/{n}"  # noqa: E731
    assert graph["waves"] == [[t("T002")], [t("T003")], [t("T004")]]
    assert graph["critical_path"] == [t("T004"), t("T003"), t("T001")]
    assert graph["summary"]["tasks"] == 5 and graph["summary"]["deferred"] == 1
    assert graph["summary"]["done"] == 1 and graph["summary"]["files"] == 4


def test_existing_readers_ignore_the_derived_fields(tmp_path):
    from dkify.graph import Graph

    _feature(tmp_path)
    graph = fs.feature_graph(tmp_path, SLUG)
    assert Graph.from_dict(graph).to_dict() == build_graph(tmp_path, feature=SLUG).to_dict()


def test_a_large_graph_goes_as_the_summary_form(tmp_path):
    _feature(tmp_path)
    graph = fs.feature_graph(tmp_path, SLUG, max_nodes=2)
    assert graph["form"] == "summary" and "nodes" not in graph and "waves" not in graph
    assert graph["max_nodes"] == 2 and graph["summary"]["tasks"] == 5
    assert not list(_validator("dk.graph.v1").iter_errors(graph))


def test_a_malformed_graph_is_refused():
    base = {"schema": "dk.graph.v1", "scope": "project", "built_from": {}, "nodes": [],
            "edges": [], "diagnostics": []}
    assert not list(_validator("dk.graph.v1").iter_errors(base))
    for bad in ({**base, "form": "partial"}, {**base, "extra": 1},
                {**base, "edges": [{"from": "a", "to": "b", "type": "needs", "source": "declared"}]},
                {k: v for k, v in base.items() if k != "nodes"}):
        assert list(_validator("dk.graph.v1").iter_errors(bad))


# ---------- dk.stage-status.v1 is what the reader returns ----------

def test_a_real_stage_status_validates_with_derived_gates(tmp_path):
    d = _feature(tmp_path)
    doc = read_stage_status(d).to_dict(SLUG)
    assert not list(_validator("dk.stage-status.v1").iter_errors(doc))
    assert doc["pointer"] == 2 and doc["pipeline_state"] == "in-progress"
    assert doc["updated_at"] == "2026-09-20T10:15:00Z"
    one, two, three = doc["stages"]
    assert one["state"] == "closed" and one["exit_gates"][0] == {
        "type": "runtime-green", "condition": "all tests pass + PR merged", "state": "met"}
    assert two["state"] == "open" and two["task_ids"] == ["T003", "T004"]
    assert two["deferred_task_ids"] == ["T005"]
    assert two["entry_gates"][0]["state"] == "met"
    assert two["exit_gates"][0]["type"] == "code-only-safe" and two["exit_gates"][0]["state"] == "pending"
    assert three["entry_gates"][0]["state"] == "pending"
    assert three["exit_gates"] == [{"type": "unspecified", "condition": "docs reviewed", "state": "pending"}]
    assert doc["next_action"].startswith("Run `/dk-stage exec`")


TEMPLATES = Path(__file__).resolve().parents[1] / "templates/scaffold"


@pytest.mark.parametrize("name", ["example-stage-status.md", "stage-status-template.md"])
def test_the_shipped_stage_status_files_read_into_valid_documents(tmp_path, name):
    (tmp_path / "stage-status.md").write_text((TEMPLATES / name).read_text())
    doc = read_stage_status(tmp_path).to_dict(SLUG)
    assert not list(_validator("dk.stage-status.v1").iter_errors(doc))


@pytest.mark.parametrize("name", ["example-stage-status.md", "stage-status-template.md"])
def test_the_shipped_stage_status_files_validate_as_v2(tmp_path, name):
    (tmp_path / "stage-status.md").write_text((TEMPLATES / name).read_text())
    doc = read_stage_status(tmp_path).to_dict_v2(SLUG, root=tmp_path)
    assert not list(_validator("dk.stage-status.v2").iter_errors(doc))


# ---------- the templates show `**Closed by**:` as dkify writes it (030 FR-026) ----------

def test_the_example_closes_its_stages_with_evidence_except_the_claimed_one(tmp_path):
    (tmp_path / "stage-status.md").write_text((TEMPLATES / "example-stage-status.md").read_text())
    stages = {s.number: s for s in read_stage_status(tmp_path).stages}
    assert {n for n, s in stages.items() if s.evidence} == {1, 2, 5}
    assert stages[3].closed and stages[3].evidence is None  # closed with --no-evidence
    assert [stages[n].evidence.source for n in (1, 2, 5)] == ["gh", "gh", "manual"]
    assert all(stages[n].evidence.ci_conclusion == "success" for n in (1, 2, 5))


def test_the_examples_closed_by_lines_are_the_ones_the_writer_puts_there(tmp_path):
    """Strip every `**Closed by**:` line from the example and record the same evidence with
    `write_evidence`: the file comes back byte for byte, so the example shows the line in
    the format and the place `dkify feature evidence` writes it."""
    from dkify.pipeline.stage import write_evidence

    shipped = (TEMPLATES / "example-stage-status.md").read_text()
    (tmp_path / "stage-status.md").write_text(shipped)
    recorded = {s.number: s.evidence for s in read_stage_status(tmp_path).stages if s.evidence}
    (tmp_path / "stage-status.md").write_text(
        re.sub(r"(?m)^\*\*Closed by\*\*:.*\n", "", shipped))
    for n, evidence in recorded.items():
        assert write_evidence(tmp_path, n, evidence) == ("recorded", [])
    assert (tmp_path / "stage-status.md").read_text() == shipped


def test_the_template_shows_the_line_without_recording_any(tmp_path):
    text = (TEMPLATES / "stage-status-template.md").read_text()
    assert "**Closed by**: <40-hex sha> · CI <run url> · <conclusion> · recorded" in text
    assert "dkify feature evidence" in text and "--no-evidence" in text
    (tmp_path / "stage-status.md").write_text(text)
    assert all(s.evidence is None for s in read_stage_status(tmp_path).stages)


COMMANDS = Path(__file__).resolve().parents[1] / "templates/commands"


def test_stage_close_records_evidence_before_it_writes_the_mark():
    body = (COMMANDS / "dk-stage.md").read_text()
    assert "dkify feature evidence" in body and "--no-evidence" in body
    modes = (COMMANDS / "reference/dk-stage/modes.md").read_text()
    close = modes[modes.index("### `close"):modes.index("### `replan`")]
    record = close.index("dkify feature evidence <feature> --stage <N> --pr <PR>")
    assert record < close.index("Mark the current stage `✅`")
    assert "Do **not** write ✅" in close and "`--no-evidence`" in close and "claimed" in close


def test_an_undated_stage_status_falls_back_to_its_title_date(tmp_path):
    d = _feature(tmp_path)
    (d / "stage-status.md").write_text(STAGES.replace("**Last updated by**", "**Updated**"))
    assert read_stage_status(d).to_dict(SLUG)["updated_at"] == "2026-09-01T00:00:00Z"


# ---------- dk.stage-status.v1 is byte-for-byte frozen (FR-024) [FROZN] ----------
#
# Every stage-status.md that existed when 030 Stage 2 began, copied beside the v1 document
# the reader produced from it before stage closure was parsed. The inputs are frozen copies,
# not the live files, so a spec closing a stage does not move the pin — only a parser change
# can. Closure is reported alongside v1, never substituted: if this goes red, the change
# belongs in `dk.stage-status.v2`, and the `.json` files here are never regenerated.

PINNED_V1 = Path(__file__).resolve().parent / "fixtures" / "stage-status-v1"


def test_the_pinned_set_is_the_fixtures_that_existed_before_closure():
    assert sorted(p.stem for p in PINNED_V1.glob("*.md")) == [
        "001-phase7-telemetry", "007-demo", "015-app-harness", "016-marketplace-plugins",
        "030-dkv3-fortnight", "example-stage-status", "stage-status-template"]
    assert (PINNED_V1 / "007-demo.md").read_text() == STAGES


@pytest.mark.parametrize("name", sorted(p.stem for p in PINNED_V1.glob("*.md")))
def test_v1_output_is_byte_identical_to_its_pin(tmp_path, name):
    (tmp_path / "stage-status.md").write_bytes((PINNED_V1 / f"{name}.md").read_bytes())
    doc = read_stage_status(tmp_path).to_dict(name)
    pinned = (PINNED_V1 / f"{name}.json").read_bytes()
    assert (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode() == pinned
    assert content_hash(doc) == content_hash(json.loads(pinned))
    assert not list(_validator("dk.stage-status.v1").iter_errors(doc))


@pytest.mark.parametrize("name", sorted(p.stem for p in PINNED_V1.glob("*.md")))
def test_v1_output_ignores_a_closed_by_line_in_every_stage(tmp_path, name):
    """Evidence parses into `Stage.evidence` and nowhere else: a `**Closed by**:` line under
    every stage heading leaves the v1 document on its pin (FR-024)."""
    line = ("**Closed by**: " + "a" * 40 + " · CI https://github.com/acme/demo/actions/runs/1"
            " · failure · recorded 2026-09-28T20:00:00Z · source: manual")
    text = (PINNED_V1 / f"{name}.md").read_text()
    stamped = re.sub(r"(?m)^(##\s+Stage\s+\d+.*)$", lambda m: f"{m.group(1)}\n\n{line}", text)
    (tmp_path / "stage-status.md").write_text(stamped)
    status = read_stage_status(tmp_path)
    assert all(s.evidence is not None for s in status.stages)
    doc = status.to_dict(name)
    assert (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode() == (
        PINNED_V1 / f"{name}.json").read_bytes()


# ---------- the sync contract: dk.run.sync.v2, additive ----------

def test_a_v2_payload_without_feature_still_validates():
    old = envelope(_run_v2(), binding="b", version=2)
    assert "feature" not in old
    assert not list(_validator("dk.run.sync.v2").iter_errors(old))


def test_a_v2_payload_with_feature_validates_and_the_run_hash_is_unchanged(tmp_path):
    _feature(tmp_path)
    run = _run_v2()
    section = fs.feature_section(tmp_path, SLUG)
    new = envelope(run, binding="b", version=2, feature=section)
    assert not list(_validator("dk.run.sync.v2").iter_errors(new))
    old = envelope(run, binding="b", version=2)
    # content_hash is still the RFC 8785 digest of `run` alone. The mutation id covers the
    # section too (#480): one key never names two envelopes. Without one it is unchanged.
    assert new["content_hash"] == old["content_hash"] == content_hash(run)
    assert new["mutation_id"] != old["mutation_id"]
    assert new["mutation_id"] == str(uuid5(NAMESPACE_URL, "b" + content_hash([run, section])))
    assert old["mutation_id"] == str(uuid5(NAMESPACE_URL, "b" + content_hash(run)))
    body = {k: v for k, v in section.items() if k != "content_hash"}
    assert section["content_hash"] == content_hash(body)
    assert section["number"] == 7 and section["hashes"]["plan"] is None
    assert section["hashes"]["tasks"].startswith("sha256:")


def test_the_feature_section_degrades_rather_than_invents(tmp_path):
    assert fs.feature_section(tmp_path, SLUG) is None          # no such spec directory
    assert fs.feature_section(tmp_path, None) is None
    assert fs.feature_section(tmp_path, "../escape") is None
    _feature(tmp_path, stages=False, tasks=False)
    section = fs.feature_section(tmp_path, SLUG)
    assert section["graph"] is None and section["stage_status"] is None
    assert not list(_validator("dk.run.sync.v2").iter_errors(
        envelope(_run_v2(), version=2, feature=section)))


def test_v1_is_frozen_and_refuses_a_feature(tmp_path):
    _feature(tmp_path)
    run = project_sync_run({"run_id": "r1", "command": "dk-plan", "kind": "command",
                            "outcome": "done", "gates": []})
    with pytest.raises(ValueError, match="v1 is frozen"):
        envelope(run, feature=fs.feature_section(tmp_path, SLUG))


def test_the_inline_validator_and_jsonschema_agree_on_a_bad_feature(tmp_path):
    _feature(tmp_path)
    good = envelope(_run_v2(), version=2, feature=fs.feature_section(tmp_path, SLUG))
    bad = json.loads(json.dumps(good))
    bad["feature"]["graph"]["form"] = "partial"
    for doc, ok in ((good, True), (bad, False)):
        assert (not _validate(doc, sync_schema(2), "envelope")) is ok
        assert (not list(_validator("dk.run.sync.v2").iter_errors(doc))) is ok


# ---------- the sender ----------

def _binding(run_sync=None):
    value = {"repository_id": str(uuid4()), "workspace_id": str(uuid4()), "org_id": "org_x",
             "api_base": "https://api.datakinetic.com", "profile": "default"}
    return {**value, **({"run_sync": run_sync} if run_sync else {})}


def _queued(root):
    from dkify.store.db import open_store
    with open_store(root) as connection:
        return [json.loads(r["payload"]) for r in
                connection.execute("SELECT payload FROM operational_run_sync")]


@pytest.mark.parametrize("run_sync,feature,expect", [
    ("dk.run.sync.v2", SLUG, "feature"),
    ("dk.run.sync.v2", "999-missing", "v2-bare"),
    # DK-OS's /v1/run-sync accepts only v2 (#480): a destination that did not advertise
    # the feature section gets a bare v2 envelope, never v1.
    (None, SLUG, "v2-bare"),
])
def test_enqueue_fills_feature_only_for_a_destination_that_accepts_it(
        tmp_path, monkeypatch, run_sync, feature, expect):
    from dkify import operational_sync as s
    from dkify.ledger.schema import Run, utc_now

    _feature(tmp_path)
    monkeypatch.setattr(s, "load_binding", lambda root: _binding(run_sync))
    run = Run(run_id="run-f", command="dk-implement", feature=feature,
              started_at=utc_now(), ended_at=utc_now(), outcome="done")
    assert s.enqueue(tmp_path, run, detach=False)
    [payload] = _queued(tmp_path)
    assert payload["schema"] == "dk.run.sync.v2"
    assert not list(_validator("dk.run.sync.v2").iter_errors(payload))
    if expect == "feature":
        assert payload["feature"] == fs.feature_section(tmp_path, SLUG)
    else:
        assert "feature" not in payload


@pytest.mark.parametrize("fault", ["invalid", "raises"])
def test_a_broken_feature_section_never_costs_the_run_its_sync(tmp_path, monkeypatch, capsys, fault):
    """#402 review: building OR validating the section may fail in any way; the run
    still goes out, as a bare v2 envelope, and the omission is said out loud."""
    from dkify import operational_sync as s
    from dkify.ledger.schema import Run, utc_now

    def broken(root, slug):
        if fault == "raises":
            raise TypeError("builder bug")
        return {"slug": slug, "unexpected": True}   # fails envelope validation

    _feature(tmp_path)
    monkeypatch.setattr(s, "load_binding", lambda root: _binding("dk.run.sync.v2"))
    monkeypatch.setattr(fs, "feature_section", broken)
    run = Run(run_id="run-b", command="dk-implement", feature=SLUG,
              started_at=utc_now(), ended_at=utc_now(), outcome="done")
    assert s.enqueue(tmp_path, run, detach=False)
    [payload] = _queued(tmp_path)
    assert payload["schema"] == "dk.run.sync.v2" and "feature" not in payload
    assert not list(_validator("dk.run.sync.v2").iter_errors(payload))
    assert "feature section omitted" in capsys.readouterr().err


def test_a_long_dependency_chain_does_not_recurse():
    """critical_path and cycles walked the chain recursively; 3000 tasks in a line hit
    Python's recursion limit, which then took the run's sync with it (#402 review)."""
    from dkify.graph import Edge, Graph, Node

    n = 3000
    graph = Graph(nodes=[Node(f"task:f/T{i}", "task") for i in range(n)],
                  edges=[Edge(f"task:f/T{i}", f"task:f/T{i - 1}", "depends-on") for i in range(1, n)])
    assert graph.cycles() == []
    path = graph.critical_path()
    assert len(path) == n and path[0] == f"task:f/T{n - 1}" and path[-1] == "task:f/T0"
    graph.edges.append(Edge("task:f/T0", f"task:f/T{n - 1}", "depends-on"))
    assert len(graph.cycles()) == 1


def test_a_deferred_task_keeps_its_stage(tmp_path):
    """#402 review, against 610f427: a ⏸ row moves from `task_ids` to
    `deferred_task_ids`, so a join over `task_ids` alone lost its stage. The section no
    longer copies stages onto graph nodes; the join is the receiver's, over both lists."""
    _feature(tmp_path)
    section = fs.feature_section(tmp_path, SLUG)
    stage_of = {tid: s["id"] for s in section["stage_status"]["stages"]
                for tid in s["task_ids"] + s["deferred_task_ids"]}
    assert stage_of["T005"] == 2
    assert f"task:{SLUG}/T005" in {n["id"] for n in section["graph"]["nodes"]}
    assert all("stage" not in (n.get("attrs") or {}) for n in section["graph"]["nodes"])
