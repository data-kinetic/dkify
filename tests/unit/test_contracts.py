"""005 FR-031: the contracts dkify produces for DK-OS. They are the anonymized telemetry digest,
dk.incident.v1 and dk.heal.patch.v1, plus the frozen output of the three commands dkify-ops pulls.
[FROZN] [PRIVY] [NOLOG]

Every schema is checked with dkify's own stdlib validator (`dkify.usage.problems`), which raises on a keyword
it does not implement, so no schema change passes unchecked. Every produced vector is rebuilt byte for byte by
its producer. Every file is pinned by sha256, so a change has to be deliberate: a new version is a new file.
schemas/contracts/README.md lists them.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import stat
from pathlib import Path

import pytest

from dkify import cli, emit, feedback, paths, usage, validate
from test_run_v3_contract import canonical

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "tests" / "fixtures" / "contracts"
SCHEMAS = {name: REPO / "schemas" / f"{name}.json" for name in ("dk.telemetry-digest.v1", "dk.incident.v1", "dk.incident.v2", "dk.heal.patch.v1")}
VECTORS = {"dk.telemetry-digest.v1": "digest.v1.json", "dk.incident.v1": "incident.v1.json", "dk.incident.v2": "incident.v2.json",
           "dk.heal.patch.v1": "heal-patch.v1.json"}
PULLS = {"usage-export": "dk.run.v3", "usage-digest": "dk.telemetry-digest.v1", "feedback-incidents": "dk.incident.v1"}

#: Never re-pin to an edited file: a changed byte is a new contract version, or a v2 vector file beside it.
PINNED = {
    "tests/fixtures/contracts/incident.v2.json": "583d906085bf766f6047413801698fe7022f23172e58dc1eeb72d0313ccac5a3",
    "schemas/contracts/dk.incident.v2.md": "db0a8861293e47720f61a117fbb433c397ffc1a59eefe11e97f73cdefc29a45d",
    "schemas/dk.incident.v2.json": "992e9ec98ea11e0a005d8953aaaf256180f95fa15fc7021ad2d8b1f6ea88d039",
    "schemas/dk.telemetry-digest.v1.json": "3c085706fba552a94eee1bdd9df7508e481071cad7e6651168f51b9cf17b0a8e",
    "schemas/dk.incident.v1.json": "c181b94bd44c86b767652f40f0bbfa03f66a36512e3c9dba7e018133d4129a9c",
    "schemas/dk.heal.patch.v1.json": "77cf12afb7bf81478895ce84f7906c9b4a0f3bc0e2aef646eb883c36cc544ac0",
    "schemas/contracts/dk.telemetry-digest.v1.md": "f55159a4fbb4fba5a33fce687711e490ca3482c7e3d0778536611eefa8b67124",
    "schemas/contracts/dk.incident.v1.md": "c15d921efd6a18e650b606432ea4995a328f35b958b1a90539bcd5157dfc0e62",
    "schemas/contracts/dk.heal.patch.v1.md": "7cd403000d743f80fc805872f52576ecb2065a8258028666a1ed169f030f8106",
    "schemas/contracts/dkify-ops-pull.md": "524f52a8d7e8b909bd68b04c665816522123d9db1b36774bddb33de9b39327e0",
    "tests/fixtures/contracts/digest.v1.json": "ea769a3adb111ec10dbd9d851b11998595228267af5146f19785ac6c10b289f9",
    "tests/fixtures/contracts/incident.v1.json": "2d2e49975ffede1ff5f9a6684a5c2e0f0332e7a8fa0873e071087cd992924077",
    "tests/fixtures/contracts/heal-patch.v1.json": "8d6f22ad81719332e28bbdb525d15257ab5eb37d3aa98fa5335a0f3692c093b5",
    "tests/fixtures/contracts/pull-usage-export.v1.json": "1ae683e93f8f9c6f2f164e7a2609e7a6f757c707c84cbded69ee036c5601e7e5",
    "tests/fixtures/contracts/pull-usage-digest.v1.json": "2974f29003e186419d99cad67bf204c9589db6a0b20037b579b574c026356a2b",
    "tests/fixtures/contracts/pull-feedback-incidents.v1.json": "912deefa89469b65adca479ab74e63a29979cd4ceb38f666f3effed085cf7b09",
}


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def schema(name: str) -> dict:
    return usage.load_run_v3() if name == "dk.run.v3" else _load(SCHEMAS[name])


def vectors(name: str) -> dict:
    return _load(FIXTURES / VECTORS[name])


def strings(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)
    elif isinstance(value, str):
        yield value


def leaks(document: dict) -> list[str]:
    """Strings that are path-shaped or secret-shaped: what DK-OS refuses (dk-os 018 FR-012)."""
    return [s for s in strings(document) if "/" in s or "\\" in s or s.startswith("~") or validate.is_secret(s)]


@pytest.fixture(autouse=True)
def _emit_state():
    yield
    emit.configure(json_mode=False, project=None)


# --- pins ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", sorted(PINNED))
def test_each_contract_file_is_its_pinned_bytes(name):
    assert hashlib.sha256((REPO / name).read_bytes()).hexdigest() == PINNED[name], name


def test_every_vector_file_is_pinned():
    on_disk = {f"tests/fixtures/contracts/{p.name}" for p in FIXTURES.glob("*.json")}
    assert on_disk == {n for n in PINNED if n.startswith("tests/fixtures/contracts/")}


# --- the schemas ---------------------------------------------------------------------------------

@pytest.mark.parametrize("name", sorted(SCHEMAS))
def test_each_schema_is_checkable_by_dkifys_validator(name):
    doc = schema(name)
    assert doc["title"] == name and doc["properties"]["schema"] == {"const": name}
    assert doc["$id"] == f"https://schemas.datakinetic.com/dkify/{name}.json"
    assert doc["additionalProperties"] is False
    assert usage.problems({}, doc)  # raises UnsupportedKeyword on anything the validator does not implement
    assert SCHEMAS[name].read_text(encoding="utf-8") == json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def test_the_validator_refuses_a_keyword_it_does_not_implement():
    with pytest.raises(usage.UnsupportedKeyword):
        usage.problems({}, {**schema("dk.incident.v1"), "oneOf": []})


def test_the_digest_lists_exactly_the_agreed_fields():
    """The field list DK-OS redacts against (dk.telemetry-digest.v1.md, the Track B agreement on dkify#738)."""
    doc = schema("dk.telemetry-digest.v1")
    assert set(doc["required"]) == set(doc["properties"]) == {
        "schema", "digest_id", "workspace", "repository", "dkify_version", "stack", "lane", "model", "outcome",
        "duration_ms", "tokens", "compactions", "rereads_after", "failed_gate", "signatures"}
    assert set(doc["properties"]["tokens"]["required"]) == set(usage.BUCKETS)
    assert doc["properties"]["outcome"] == usage.load_run_v3()["properties"]["outcome"]
    assert doc["properties"]["failed_gate"]["enum"] == ["lint", "typecheck", "test", "other", None]
    assert set(usage.GATE_CATEGORY.values()) | {"other"} == {"lint", "typecheck", "test", "other"}


def test_the_heal_patch_has_the_capability_3_fields():
    doc = schema("dk.heal.patch.v1")
    assert set(doc["properties"]) == {"schema", "run_id", "healed_from_run_id", "task", "signature", "category",
                                      "failed_gate", "normalised_error", "remediation_summary", "redacted_patch",
                                      "validation_proof"}
    assert "redacted_patch" not in doc["required"] and len(doc["required"]) == 10
    assert doc["properties"]["category"]["enum"] == ["tag_violation", "test_failure", "typecheck_failure",
                                                     "lint_failure", "harness_failure", "dkify_incident"]
    proof = doc["properties"]["validation_proof"]
    assert proof["properties"]["exit_code"] == {"const": 0} and set(proof["required"]) == {
        "exit_code", "gates_passed", "duration_ms", "dkify_version"}


# --- the document vectors ------------------------------------------------------------------------

CASES = [(name, kind, i) for name in VECTORS for kind in ("valid", "invalid")
         for i in range(len(vectors(name)[kind]))]


@pytest.mark.parametrize("name,kind,index", CASES)
def test_each_vector_is_accepted_or_rejected(name, kind, index):
    vector = vectors(name)[kind][index]
    found = usage.problems(vector["document"], schema(name))
    if kind == "valid":
        assert found == [], (vector["name"], found)
        assert canonical(vector["document"]) == vector["canonical"]
        assert "sha256:" + hashlib.sha256(vector["canonical"].encode("utf-8")).hexdigest() == vector["sha256"]
    else:
        assert found, f"accepted {vector['name']}: {vector['reason']}"


def test_the_digest_vectors_are_what_the_producer_builds(monkeypatch):
    data = vectors("dk.telemetry-digest.v1")
    monkeypatch.setattr(usage, "__version__", data["dkify_version"])
    for vector in data["valid"]:
        src = vector["source"]
        built = usage.digest(src["run"], data["salt"].encode(), lane=src["lane"], stack=src["stack"],
                             root=Path(src["root"]) if src["root"] else None,
                             occurrences=[(usage.parse_ts(t), fp) for t, fp in src["occurrences"]])
        assert canonical(built) == vector["canonical"], vector["name"]
        assert usage.line(built) == vector["canonical"] + "\n"  # what `usage digest` prints is the canonical bytes


def test_the_digest_hashes_are_recomputable_from_the_salt():
    """A consumer with the vector (never a real salt) recomputes every HMAC; nothing else identifies the repo."""
    data = vectors("dk.telemetry-digest.v1")
    seal = lambda text: "hmac-sha256:" + hmac.new(data["salt"].encode(), text.encode(), hashlib.sha256).hexdigest()  # noqa: E731
    for vector in data["valid"]:
        doc, src = vector["document"], vector["source"]
        assert doc["digest_id"] == seal(f"{src['run']['run_id']}#{src['run']['revision']}")
        assert doc["workspace"] == (seal(src["root"]) if src["root"] else None)
        assert doc["repository"] == (seal(Path(src["root"]).name) if src["root"] else None)
    assert len({v["document"]["digest_id"] for v in data["valid"]}) == len(data["valid"])


def test_the_digest_redaction_vector_holds():
    """FR-031: a source with a secret-shaped string and an absolute path; the digest keeps neither."""
    [vector] = [v for v in vectors("dk.telemetry-digest.v1")["valid"] if v["name"] == "redaction"]
    src = vector["source"]
    assert any(validate.is_secret(s) for s in strings(src["run"]))
    assert src["root"].startswith("/") and any(src["root"] in s for s in strings(src["run"]))
    doc = vector["document"]
    assert leaks(doc) == [] and src["root"] not in vector["canonical"] and "sk-" not in vector["canonical"]
    assert doc["model"] is None and doc["failed_gate"] == "test"
    assert doc["workspace"].startswith("hmac-sha256:") and doc["repository"].startswith("hmac-sha256:")


@pytest.mark.parametrize("name", ["dk.telemetry-digest.v1", "dk.incident.v1", "dk.incident.v2"])
def test_no_produced_document_is_path_or_secret_shaped(name):
    for vector in vectors(name)["valid"]:
        assert leaks(vector["document"]) == [], vector["name"]


def test_a_secret_shaped_lane_or_model_is_null(monkeypatch):
    run = vectors("dk.telemetry-digest.v1")["valid"][0]["source"]["run"]
    key = "ghp_" + "A" * 36
    doc = usage.digest({**run, "model_id": key}, b"k", lane=key, stack="python", root=Path("/x/y"))
    assert doc["model"] is None and doc["lane"] is None and leaks(doc) == []
    assert usage.problems(doc, schema("dk.telemetry-digest.v1")) == []


@pytest.mark.parametrize("version", ["dk.incident.v1", "dk.incident.v2"])
def test_the_incident_vectors_are_what_the_producer_builds(monkeypatch, version):
    data = vectors(version)
    producer = feedback.incident if version == "dk.incident.v1" else feedback.incident_v2
    monkeypatch.setattr(feedback, "HOST", tuple(data["host"]))
    for vector in data["valid"]:
        assert canonical(producer(vector["source"])) == vector["canonical"], vector["name"]


def test_the_incident_redaction_vector_holds():
    [vector] = [v for v in vectors("dk.incident.v1")["valid"] if v["name"] == "redaction"]
    src = vector["source"]
    assert validate.is_secret(src["command"]) and "/home/" in src["command"] and validate.is_secret(src["summary"])
    assert vector["document"]["command"] == "deploy --token [REDACTED] <path>"
    assert not {"summary", "detail", "projects", "traceback", "frame"} & set(vector["document"])


# --- the salt ------------------------------------------------------------------------------------

def test_the_salt_is_made_once_with_mode_0600(tmp_path, monkeypatch):
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "dkhome"))
    first = usage.salt()
    path = tmp_path / "dkhome" / "salt"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert len(first) == 64 and all(c in b"0123456789abcdef" for c in first)
    assert usage.salt() == first and list(path.parent.iterdir()) == [path]  # read back, no temp file left


def test_a_salt_already_there_is_never_replaced(tmp_path, monkeypatch):
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path))
    (tmp_path / "salt").write_text("ab" * 32 + "\n")
    assert usage.salt() == b"ab" * 32


# --- the three pulls -----------------------------------------------------------------------------

def _pull(name: str, tmp_path: Path, monkeypatch, capsys) -> tuple[dict, int, str, str]:
    vector = _load(FIXTURES / f"pull-{name}.v1.json")
    project, home = tmp_path / "acme", tmp_path / "dkhome"
    for root, files in ((project, vector["project_files"]), (home, vector["home_files"])):
        for rel, text in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text)
    monkeypatch.setenv("DKIFY_HOME", str(home))
    monkeypatch.setenv("DKIFY_NO_EVENTS", "1")
    monkeypatch.chdir(project)
    monkeypatch.setattr(paths, "connection_root", lambda _project: Path(vector["connection_root"]))
    monkeypatch.setattr(usage, "__version__", vector["dkify_version"])
    monkeypatch.setattr(feedback, "HOST", tuple(vector["host"]))
    capsys.readouterr()
    code = cli.main(vector["argv"][1:])
    out, err = capsys.readouterr()
    return vector, code, out, err


@pytest.mark.parametrize("name", sorted(PULLS))
def test_each_pull_is_its_frozen_output(name, tmp_path, monkeypatch, capsys):
    vector, code, out, err = _pull(name, tmp_path, monkeypatch, capsys)
    assert (code, out, err) == (vector["exit_code"], vector["stdout"], vector["stderr"])


@pytest.mark.parametrize("name", sorted(PULLS))
def test_each_pull_prints_only_records_of_its_schema(name):
    """dkify-ops-pull.md conventions 1 and 2: every stdout line is a record, and there is no result line."""
    vector = _load(FIXTURES / f"pull-{name}.v1.json")
    assert vector["argv"][:2] == ["dkify", "--json"] and vector["exit_code"] == 0
    lines = vector["stdout"].splitlines(keepends=True)
    assert lines and all(line.endswith("\n") for line in lines)
    for raw in lines:
        record = json.loads(raw)
        assert "event" not in record and record.get("schema") == PULLS[name]
        assert usage.problems(record, schema(PULLS[name])) == []
        assert raw == usage.line(record)  # compact, sorted keys, ASCII: the canonical bytes
        if name != "usage-export":  # dk.run.v3 carries gate commands, and its own contract redacts them
            assert leaks(record) == []
    assert vector["stdout"] not in vector["stderr"]


def test_the_export_pull_honours_the_cursor():
    vector = _load(FIXTURES / "pull-usage-export.v1.json")
    exported = {json.loads(raw)["run_id"] for raw in vector["stdout"].splitlines()}
    attempts = [json.loads(raw) for raw in vector["project_files"][".dk/runs/tasks.jsonl"].splitlines()]
    assert len(attempts) == 3 and len(exported) == 2
    assert {a["run_id"] for a in attempts if a["ts"] < "2026-10-05"} & exported == set()


def test_the_digest_pull_is_the_export_pull_digested():
    export = [json.loads(raw) for raw in _load(FIXTURES / "pull-usage-export.v1.json")["stdout"].splitlines()]
    digests = [json.loads(raw) for raw in _load(FIXTURES / "pull-usage-digest.v1.json")["stdout"].splitlines()]
    assert len(export) == len(digests)
    assert [d["outcome"] for d in digests] == [r["outcome"] for r in export]
    assert all(d["signatures"] == ["dkfp0123456789abcdef"] for d in digests)  # the occurrence inside the runs


def test_digest_makes_the_salt_and_withholds_what_export_withholds(tmp_path, monkeypatch, capsys):
    vector = _load(FIXTURES / "pull-usage-digest.v1.json")
    files = dict(vector["project_files"])
    usage_lines = files[".dk/runs/events.jsonl"].splitlines()
    first = json.loads(usage_lines[1])
    first["extensions"] = None  # cohort unknown: export withholds it, so digest does
    files[".dk/runs/events.jsonl"] = "\n".join([usage_lines[0], json.dumps(first), *usage_lines[2:]]) + "\n"
    project, home = tmp_path / "acme", tmp_path / "dkhome"
    for rel, text in files.items():
        (project / rel).parent.mkdir(parents=True, exist_ok=True)
        (project / rel).write_text(text)
    monkeypatch.setenv("DKIFY_HOME", str(home))
    monkeypatch.chdir(project)
    assert cli.main(["--json", "usage", "digest"]) == 1
    out, err = capsys.readouterr()
    assert len(out.splitlines()) == 2 and "withheld 1 (cohort-unknown: 1" in err  # no --since: all three, one withheld
    assert stat.S_IMODE((home / "salt").stat().st_mode) == 0o600
    for record in map(json.loads, out.splitlines()):
        assert usage.problems(record, schema("dk.telemetry-digest.v1")) == [] and leaks(record) == []
    assert str(project) not in out and project.name not in out


def test_digest_outside_a_project_is_a_precondition(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "dkhome"))
    monkeypatch.chdir(tmp_path)
    assert cli.main(["--json", "usage", "digest"]) == 2
    out, err = capsys.readouterr()
    assert out == "" and "not inside a dkify project" in err
    assert not (tmp_path / "dkhome" / "salt").exists()
