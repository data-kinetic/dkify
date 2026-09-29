"""DKOSPLAT-77 S7 core half (3.5 port): one pinned stage view for the Plane plugin and DK-OS.

v1 is release/3.0's frozen schema, byte for byte; v2 is generated from it by `schema_v2` below
and must not drift; real `stage verify` output validates against both."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from _schema import errors
from test_stage_evidence import STATUS, URL, git, project, run  # noqa: F401 (fixture)

from dkify import stage

SCHEMAS = Path(__file__).resolve().parents[2] / "schemas"


def schema_v2(v1: dict) -> dict:
    """dk.stage-status.v2, generated from the frozen v1 schema: a strict superset. The generator lives
    here, not in core: the schema is data, and this test is what keeps it from drifting."""
    import copy

    doc = copy.deepcopy(v1)
    doc["$id"] = doc["$id"].replace("dk.stage-status.v1", "dk.stage-status.v2")
    doc["title"] = "dkify stage status with closure (stage-status.md)"
    doc["description"] = ("dkify.stage.view(..., version=2): every dk.stage-status.v1 field, plus each stage's "
                          "closure derived from its **Closed by** evidence and the default branch.")
    doc["properties"]["schema"] = {"const": "dk.stage-status.v2"}
    doc["properties"]["default_branch"] = {"type": ["string", "null"],
                                           "description": "The ref ancestry was judged against; null without one."}
    doc["required"] = [*doc["required"], "default_branch"]
    item = doc["properties"]["stages"]["items"]
    evidence = {"sha": {"type": "string", "pattern": "^[0-9a-f]{40}$"}, "ci_url": {"type": "string", "pattern": "^https://"},
                "ci_conclusion": {"type": "string", "minLength": 1}, "recorded_at": {"type": "string", "format": "date-time"},
                "source": {"enum": ["gh", "actions", "manual"]}}
    item["properties"].update(
        closure={"enum": list(stage.CLOSURES), "description": "Derived; `state` still comes from the mark alone."},
        closure_reason={"type": ["string", "null"], "maxLength": 200},
        evidence={"type": ["object", "null"], "additionalProperties": False, "required": list(evidence),
                  "properties": evidence})
    item["required"] = [*item["required"], "closure", "closure_reason", "evidence"]
    return doc


def load(name: str) -> dict:
    return json.loads((SCHEMAS / name).read_text(encoding="utf-8"))

def serialize(doc: dict) -> str:
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"

def test_v1_is_the_frozen_release_3_0_copy():
    text = (SCHEMAS / "dk.stage-status.v1.json").read_text(encoding="utf-8")
    assert serialize(json.loads(text)) == text
    blob = b"blob %d\0" % len(text.encode()) + text.encode()
    assert hashlib.sha1(blob).hexdigest().startswith("49517b69b8c5")  # git blob id on release/3.0

def test_v2_is_generated_and_has_not_drifted():
    assert (SCHEMAS / "dk.stage-status.v2.json").read_text(encoding="utf-8") == serialize(schema_v2(load("dk.stage-status.v1.json")))

def test_v2_is_a_strict_superset_of_v1():
    v1, v2 = load("dk.stage-status.v1.json"), load("dk.stage-status.v2.json")
    assert set(v1["required"]) < set(v2["required"])
    item1, item2 = v1["properties"]["stages"]["items"], v2["properties"]["stages"]["items"]
    assert all(item2["properties"][k] == item1["properties"][k] for k in item1["properties"])
    assert set(item2["required"]) - set(item1["required"]) == {"closure", "closure_reason", "evidence"}

def test_real_output_validates_against_v2_and_its_v1_projection(project):
    sha = git(project, "rev-parse", "HEAD")
    assert run(project, "stage", "evidence", "--stage", "1", "--sha", sha, "--ci-url", URL,
               "--ci-conclusion", "success").returncode == 0
    v2 = json.loads(run(project, "--json", "stage", "verify").stdout.splitlines()[-1])
    v2.pop("event")
    assert errors(v2, load("dk.stage-status.v2.json")) == []
    assert [(s["id"], s["state"], s["closure"]) for s in v2["stages"]] == [
        (1, "closed", "verified"), (2, "closed", "claimed"), (3, "open", "open")]
    assert v2["stages"][0]["task_ids"] == ["T001", "T002"] and v2["stages"][0]["evidence"]["sha"] == sha
    assert v2["stages"][0]["exit_gates"] == [{"type": "code-only-safe", "condition": "tests pass", "state": "met"}]
    assert v2["updated_at"] == "2026-09-29T02:00:00Z" and v2["default_branch"] == "main"
    v1 = {k: v for k, v in v2.items() if k != "default_branch"} | {"schema": "dk.stage-status.v1", "stages": [
        {k: v for k, v in s.items() if k not in ("closure", "closure_reason", "evidence")} for s in v2["stages"]]}
    assert errors(v1, load("dk.stage-status.v1.json")) == []
    assert {k for s in v1["stages"] for k in s} == set(load("dk.stage-status.v1.json")["properties"]["stages"]["items"]["properties"])

def test_state_comes_from_the_mark_alone(project):
    sf = stage.load(project / ".dk" / "specs" / "001-demo")
    doc = stage.view(project, project / ".dk" / "specs" / "001-demo", sf)
    assert all((s["state"] == "closed") == (s["closure"] != "open") for s in doc["stages"])
