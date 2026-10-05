"""D005: Jev's thresholds and prompts, the environment-fault signatures and the credential
patterns live in share/data/*.json, not in core. Same outputs before and after, measured on
tests/fixtures/data-moves/corpus.json against before.json (captured from the code as it was,
at #509's head). The one deliberate change is the secret-pattern merge: the two lists became
one, so each side now also catches what only the other caught. Nothing it caught is lost."""

from __future__ import annotations

import json
from pathlib import Path

from dkify import gates, jev, paths, validate

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "data-moves"
CORPUS = json.loads((FIXTURES / "corpus.json").read_text(encoding="utf-8"))
BEFORE = json.loads((FIXTURES / "before.json").read_text(encoding="utf-8"))
# the samples the merge newly catches, by the side that did not catch them before
GAINED = {"gates_redact": {"bearer abc12345", "ASIAABCDEFGHIJKLMNOP", "nvapi-abcdefghijklmnopqrst",
                           "dk_abcdefghijklmnopqrstuvwxyz", "postgres://user:hunter2@db.example.com/x"},
          "validate": {"-----BEGIN RSA PRIVATE KEY-----\nMIIEow\n-----END RSA PRIVATE KEY-----",
                       "sk-abcdefghijklmnop", "rk_live_abcdefghijklmnop",
                       "AIzaSyA-abcdefghijklmnopqrstuvwxyz01234",
                       "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.abcdefghijklmnop"}}


def test_the_loader_reads_shared_data():
    assert set(paths.data("jev")) >= {"thresholds", "gate_questions", "kind_criteria", "elided_note"}


def test_jev_tables_and_prompts_are_unchanged():
    now = {"thresholds": jev.THRESHOLDS, "coverage_thresholds": jev.COVERAGE_THRESHOLDS,
           "kind_min_confidence": jev.KIND_MIN_CONFIDENCE, "kind_criteria": jev.KIND_CRITERIA,
           "elision_marker": jev.ELISION_MARKER, "elided_note": jev.ELIDED_NOTE,
           "gate_questions": jev.gate_questions({"f1": {"listed_in_task": False}, "f2": {"listed_in_task": True}})}
    assert now == BEFORE["jev"]


def test_environment_signatures_are_unchanged():
    for src in ("gate", "agent"):
        got = [gates.environment_signature(o, source=src) for o in CORPUS["env_outputs"]]
        assert [list(g) if g else None for g in got] == BEFORE["env"][src]


def test_one_secret_list_loses_nothing_either_side_caught():
    for i, sample in enumerate(CORPUS["secrets"]):
        if sample in GAINED["gates_redact"]:
            assert gates.redact(sample) != sample and BEFORE["gates_redact"][i] == sample
        else:
            assert gates.redact(sample) == BEFORE["gates_redact"][i], sample
        if sample in GAINED["validate"]:
            assert validate.is_secret(sample) and not BEFORE["validate_is_secret"][i]
            assert validate.redact(sample) != sample
        else:
            assert validate.is_secret(sample) == BEFORE["validate_is_secret"][i], sample
            assert validate.redact(sample) == BEFORE["validate_redact"][i], sample
    assert set(validate.SECRET_PATTERNS) < set(gates.SECRET_PATTERNS)  # one list; gates adds only `log_only`


def test_prose_is_not_a_secret_in_a_manifest():
    """Review of #510: the loose `basic <12+ chars>` log pattern flagged plain English in manifests."""
    for phrase in ("Adds basic authentication", "Basic setup/configuration", "basic configuration for everyone"):
        assert not validate.is_secret(phrase) and validate.secret_findings({"description": phrase}, "plugin.yaml") == []
    assert validate.is_secret("Authorization: Basic QWxhZGRpbjpvcGVuc2VzYW1l")


def test_data_is_read_from_the_packaged_layer_only(tmp_path, monkeypatch):
    """Review of #510: a machine or central copy must not replace the [NOLOG] list."""
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path))
    for layer in ("overrides", "share"):
        (tmp_path / layer / "data").mkdir(parents=True)
        (tmp_path / layer / "data" / "secret-patterns.json").write_text('{"patterns": [], "log_only": []}')
    assert paths.data("secret-patterns")["patterns"]
