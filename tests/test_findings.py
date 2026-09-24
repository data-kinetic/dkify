"""`dk.findings.v1` — the one shape a finding has, whoever computed it. [TESTE]"""

import json

import pytest

from dkify.pipeline.findings import SCHEMA_ID, evaluate_no_high, load_external_findings


def _external(root, name, doc):
    d = root / ".dk/specs/001-x/findings"
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(doc if isinstance(doc, str) else json.dumps(doc))


def test_an_empty_list_is_an_explicit_all_clear(tmp_path):
    verdict = evaluate_no_high({"findings": []}, root=tmp_path, feature="001-x")
    assert verdict.met and verdict.findings == ()


@pytest.mark.parametrize("payload", [None, {}, {"summary": "looks fine"}, "findings: []"])
def test_a_missing_report_is_unmet_never_a_pass(tmp_path, payload):
    verdict = evaluate_no_high(payload, root=tmp_path, feature="001-x")
    assert not verdict.met
    assert "payload.findings" in verdict.reason and "dk.findings.v1" in verdict.reason


@pytest.mark.parametrize("findings, needle", [
    ("none", "must be a list"),
    ([{"severity": "high"}], ".id"),
    ([{"id": "A1", "severity": "major"}], "severity"),
    ([{"id": "A1", "severity": "low"}, {"id": "A1", "severity": "low"}], "repeated"),
    ([{"id": "A1", "severity": "low", "location": {"line": 3}}], "location"),
    ([{"id": "A1", "severity": "low", "location": {"path": "a.py", "line": 0}}], "line"),
    ([{"id": "A1", "severity": "low", "location": {"path": "a.py", "col": 2}}], "location"),
    ([{"id": "A1", "severity": "low", "title": 3}], "title"),
    (["A1: high"], "object"),
])
def test_malformed_findings_are_unmet_and_say_why(tmp_path, findings, needle):
    verdict = evaluate_no_high({"findings": findings}, root=tmp_path, feature="001-x")
    assert not verdict.met
    assert "malformed" in verdict.reason and needle in verdict.reason


def test_high_or_critical_blocks_and_names_only_those_ids(tmp_path):
    verdict = evaluate_no_high(
        {"findings": [{"id": "A1", "severity": "HIGH"}, {"id": "A2", "severity": "low"}]},
        root=tmp_path, feature="001-x")
    assert not verdict.met
    assert "A1 (high, dk-analyze)" in verdict.reason and "A2" not in verdict.reason


def test_medium_and_below_meet_the_condition_and_are_recorded(tmp_path):
    verdict = evaluate_no_high(
        {"findings": [{"id": "A2", "severity": "medium", "title": "terminology drift"}]},
        root=tmp_path, feature="001-x")
    assert verdict.met
    assert [(f["id"], f["source"]) for f in verdict.findings] == [("A2", "dk-analyze")]


def test_an_external_analyser_document_is_merged_with_its_source(tmp_path):
    _external(tmp_path, "jev.json", {"schema": SCHEMA_ID, "source": "jev", "findings": [
        {"id": "TS001", "severity": "critical", "location": {"path": "src/a.ts", "line": 4},
         "rule": "no-implicit-any"}]})
    verdict = evaluate_no_high({"findings": []}, root=tmp_path, feature="001-x")
    assert not verdict.met
    assert "TS001 (critical, jev: .dk/specs/001-x/findings/jev.json)" in verdict.reason
    assert load_external_findings(tmp_path, "001-x")[0]["source"] == "jev"


@pytest.mark.parametrize("doc", [
    "{not json",
    {"schema": "dk.findings.v0", "source": "jev", "findings": []},
    {"schema": SCHEMA_ID, "findings": []},
    {"schema": SCHEMA_ID, "source": "jev", "findings": [], "extra": 1},
    {"schema": SCHEMA_ID, "source": "jev", "findings": [{"id": "X", "severity": "major"}]},
])
def test_a_malformed_external_document_is_unmet_and_names_the_file(tmp_path, doc):
    _external(tmp_path, "jev.json", doc)
    verdict = evaluate_no_high({"findings": []}, root=tmp_path, feature="001-x")
    assert not verdict.met and "findings/jev.json" in verdict.reason


def test_no_feature_means_no_external_documents(tmp_path):
    assert load_external_findings(tmp_path, None) == []


def test_dk_analyze_states_the_contract_before_its_volatile_section():
    from dkify.scaffold.init import _find_templates_dir
    body = (_find_templates_dir() / "commands" / "dk-analyze.md").read_text()
    head = body[: body.index("## User Input")]
    for needle in ("payload.findings", "dk.findings.v1", "`critical`", "`high`", "`medium`",
                   "`low`", "`info`", ".dk/specs/<feature>/findings/"):
        assert needle in head, needle


# ---------- Findings may BLOCK but never APPROVE (controller ruling, DK-OS-v3 T004) ----------

def test_external_findings_never_stand_in_for_the_analyser_report(tmp_path):
    """An all-clear from an external tool is not an approval: without dk-analyze's own
    report the condition stays unmet, however clean the external document is."""
    _external(tmp_path, "jev.json", {"schema": SCHEMA_ID, "source": "jev", "findings": []})
    for payload in (None, {}, {"summary": "jev says fine"}):
        verdict = evaluate_no_high(payload, root=tmp_path, feature="001-x")
        assert not verdict.met and "payload.findings" in verdict.reason


def test_external_low_findings_cannot_clear_a_high_from_the_analyser(tmp_path):
    _external(tmp_path, "jev.json", {"schema": SCHEMA_ID, "source": "jev", "findings": [
        {"id": "A1", "severity": "low"}]})
    verdict = evaluate_no_high({"findings": [{"id": "A1", "severity": "high"}]},
                               root=tmp_path, feature="001-x")
    assert not verdict.met and "A1 (high, dk-analyze)" in verdict.reason


def test_the_contract_says_findings_block_but_never_approve():
    from dkify.pipeline.findings import DOCUMENT_SCHEMA
    from dkify.scaffold.init import _find_templates_dir
    assert "never" in DOCUMENT_SCHEMA["description"] and "approv" in DOCUMENT_SCHEMA["description"]
    body = (_find_templates_dir() / "commands" / "dk-analyze.md").read_text()
    head = body[: body.index("## User Input")]
    assert "never an approval" in head


# ---------- a blocking reason names its source and file (fix round 1) ----------

def test_an_external_blocker_says_how_to_clear_it(tmp_path):
    _external(tmp_path, "jev.json", {"schema": SCHEMA_ID, "source": "jev", "findings": [
        {"id": "TS9", "severity": "critical"}]})
    verdict = evaluate_no_high({"findings": [{"id": "A1", "severity": "high"}]},
                               root=tmp_path, feature="001-x")
    assert "A1 (high, dk-analyze)" in verdict.reason
    assert "TS9 (critical, jev: .dk/specs/001-x/findings/jev.json)" in verdict.reason
    assert "stays in force until its tool rewrites it" in verdict.reason


def test_a_model_only_blocker_does_not_mention_external_documents(tmp_path):
    verdict = evaluate_no_high({"findings": [{"id": "A1", "severity": "high"}]},
                               root=tmp_path, feature="001-x")
    assert "stays in force" not in verdict.reason


def test_a_model_cannot_pose_as_an_external_document(tmp_path):
    verdict = evaluate_no_high(
        {"findings": [{"id": "A1", "severity": "high", "_file": ".dk/specs/001-x/findings/x.json"}]},
        root=tmp_path, feature="001-x")
    assert "A1 (high, dk-analyze)" in verdict.reason and "stays in force" not in verdict.reason


def test_dk_analyze_says_an_external_document_stays_in_force():
    from dkify.scaffold.init import _find_templates_dir
    body = (_find_templates_dir() / "commands" / "dk-analyze.md").read_text()
    head = body[: body.index("## User Input")]
    assert "stays in force until its tool rewrites it" in head
    assert "`.dk/specs/<feature>/findings/<tool>.json`" in head
