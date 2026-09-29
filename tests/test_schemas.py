"""The exported JSON Schemas describe what dkify actually writes.

Three contracts leave this codebase — dk.pack.v1, dk.run.v1 and dk.mesh.v1 — and
until they were exported, a consumer had to import dkify or re-implement the
shape from a docstring. An exported schema that does not match the real output is
worse than none: a consumer validates against it, passes, and then breaks on real
data.

So these tests do not check the schemas against a hand-written example of what we
think a record looks like. They build real records with the real constructors,
serialise them with the real to_dict(), and validate that. Both defects found on
the first run were of exactly the kind a hand-written fixture would have missed:

  * MeshHandoff.frm serialises as "from" — a Python keyword, so the attribute
    cannot share its name. A schema derived from field names rejected every real
    handoff.
  * templates/packs/connectors/pack.yaml gives runtime.tests a mapping, while the
    other seven give it a string. validate.py constrains runtime's keys but not
    its value types, so both are legal, and a schema allowing only the string
    called a released pack invalid.

The drift test is the other half: the committed files must equal a fresh build,
so adding a field to a dataclass without regenerating fails here rather than
silently diverging from what consumers hold.
"""

from __future__ import annotations

import datetime
import json
import pathlib

import pytest
import yaml

from dkify.ledger.schema import GateResult, Run, make_run_id, utc_now
from dkify.mesh.records import (
    MeshDecision,
    MeshHandoff,
    MeshProject,
    MeshResponse,
    MeshStatus,
)
from dkify.schemas import build_all, drift, render

jsonschema = pytest.importorskip(
    "jsonschema",
    reason="jsonschema is a dev-only dependency; the export itself needs none",
)

REPO = pathlib.Path(__file__).resolve().parents[1]
SCHEMA_DIR = REPO / "schemas"


def load(name: str) -> dict:
    return json.loads((SCHEMA_DIR / f"{name}.json").read_text())


# --- the committed files match the source -----------------------------------

def test_committed_schemas_match_a_fresh_build():
    stale = drift(SCHEMA_DIR)
    assert stale == [], (
        f"{stale} differ from a fresh build. The Python definitions are the source "
        "of truth; regenerate with `python -m dkify.schemas` and commit the result."
    )


def test_every_export_has_a_committed_file():
    for name in build_all():
        assert (SCHEMA_DIR / f"{name}.json").exists(), f"{name}.json is not committed"


def test_render_is_stable():
    """Formatting must not churn, or the drift test reports noise as drift."""
    schemas = build_all()
    assert render(schemas["dk.run.v1"]) == render(schemas["dk.run.v1"])


# --- dk.app-harness.v1, dk.app-harness-cli.v1 (spec 015) ------------------------

def test_the_app_harness_contracts_are_exported_and_drift_checked():
    """Both are in EXPORTS, so the drift test above covers them."""
    schemas = build_all()
    assert schemas["dk.app-harness.v1"]["$id"].endswith("/dk.app-harness.v1.json")
    assert schemas["dk.app-harness-cli.v1"]["$id"].endswith("/dk.app-harness-cli.v1.json")
    assert "dk.app-harness.v1" not in drift(SCHEMA_DIR)
    assert "dk.app-harness-cli.v1" not in drift(SCHEMA_DIR)


def test_the_app_harness_schema_is_built_from_the_validator_constants():
    from dkify.app_harness import validate as v

    schema = load("dk.app-harness.v1")
    assert set(schema["properties"]) == v.TOP_KEYS
    assert set(schema["required"]) == v.REQUIRED
    assert schema["properties"]["name"]["pattern"] == v.NAME.pattern
    assert set(schema["properties"]["skills"]["items"]["properties"]) == v.SKILL_KEYS
    assert schema["properties"]["cli"]["properties"]["contract"]["const"] == v.CLI_CONTRACT


@pytest.mark.parametrize("document,valid", [
    ({"contract": "dk.app-harness-cli.v1", "commands": []}, True),
    ({"contract": "dk.app-harness-cli.v1", "version": 2,
      "commands": [{"name": "catalog lint", "description": "Lint.", "hidden": False}, {"name": "onboard"}]}, True),
    ({"contract": "dk.app-harness-cli.v0", "commands": []}, False),
    ({"contract": "dk.app-harness-cli.v1"}, False),
    ({"commands": []}, False),
    ({"contract": "dk.app-harness-cli.v1", "commands": [{"description": "no name"}]}, False),
    ({"contract": "dk.app-harness-cli.v1", "commands": [{"name": "Catalog"}]}, False),
    ({"contract": "dk.app-harness-cli.v1", "commands": [{"name": "catalog  lint"}]}, False),
    ({"contract": "dk.app-harness-cli.v1", "commands": [{"name": "catalog lint\n"}]}, False),
    ({"contract": "dk.app-harness-cli.v1", "commands": [{"name": "onboard", "description": 3}]}, False),
])
def test_the_describe_schema_states_the_cli_contract(document, valid):
    errors = list(jsonschema.Draft202012Validator(load("dk.app-harness-cli.v1")).iter_errors(document))
    assert (errors == []) is valid, [e.message for e in errors]


# --- dk.run.v1 ---------------------------------------------------------------

def a_real_run() -> Run:
    return Run(
        run_id=make_run_id("dk-implement", "some-agent"),
        command="dk-implement",
        kind="task",
        agent="some-agent",
        started_at=utc_now(),
        ended_at=utc_now(),
        outcome="done",
        turns=3,
        files_touched=["src/a.py", "src/b.py"],
        gates=[GateResult(name="lint", command="ruff check", exit_code=0, elapsed_ms=120)],
        cost_estimate_usd=0.12,
        result_channel="file",
        result={"summary": "did the thing"},
    )


def test_run_schema_accepts_a_real_run():
    jsonschema.validate(a_real_run().to_dict(), load("dk.run.v1"))


def test_run_schema_accepts_a_minimal_run():
    minimal = Run(run_id=make_run_id("dk-plan"), command="dk-plan")
    jsonschema.validate(minimal.to_dict(), load("dk.run.v1"))


def test_run_schema_requires_the_discriminator():
    record = a_real_run().to_dict()
    del record["schema"]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(record, load("dk.run.v1"))


def test_run_schema_rejects_an_unknown_outcome():
    record = a_real_run().to_dict()
    record["outcome"] = "probably_fine"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(record, load("dk.run.v1"))


def test_run_schema_rejects_an_undeclared_field():
    record = a_real_run().to_dict()
    record["cost_actual_gbp"] = 1.0
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(record, load("dk.run.v1"))


# --- dk.mesh.v1 --------------------------------------------------------------

def mesh_records() -> dict[str, object]:
    return {
        "MeshProject": MeshProject(name="carbon", repo_remote="git@github.com:x/y.git"),
        "MeshStatus": MeshStatus(project="carbon", branch="main", updated_by="someone"),
        "MeshHandoff": MeshHandoff(
            id="2026-08-31-a-to-b-topic",
            frm="a",
            to="b",
            topic="topic",
            responses=(MeshResponse(at=utc_now(), author="a", message="m"),),
        ),
        "MeshResponse": MeshResponse(at=utc_now(), author="a", message="m"),
        "MeshDecision": MeshDecision(
            slug="2026-08-31-a-decision", title="A decision",
            decided_on=datetime.date(2026, 8, 31),
        ),
    }


@pytest.mark.parametrize("name", sorted(mesh_records()))
def test_mesh_schema_accepts_every_real_record(name):
    jsonschema.validate(mesh_records()[name].to_dict(), load("dk.mesh.v1"))


def test_mesh_handoff_serialises_from_not_frm():
    """The rename that a field-name-derived schema got wrong."""
    record = mesh_records()["MeshHandoff"].to_dict()
    assert "from" in record and "frm" not in record
    handoff = load("dk.mesh.v1")["$defs"]["MeshHandoff"]
    assert "from" in handoff["properties"]
    assert "frm" not in handoff["properties"]


def test_mesh_schema_rejects_an_unknown_handoff_state():
    record = mesh_records()["MeshHandoff"].to_dict()
    record["state"] = "half-open"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(record, load("dk.mesh.v1"))


# --- dk.pack.v1 --------------------------------------------------------------

SHIPPED = sorted((REPO / "templates" / "packs").glob("*/pack.yaml"))


def test_there_are_shipped_packs_to_check():
    """Guards the parametrisation below against silently covering nothing."""
    assert len(SHIPPED) >= 8


@pytest.mark.parametrize("path", SHIPPED, ids=lambda p: p.parent.name)
def test_pack_schema_accepts_every_shipped_manifest(path):
    jsonschema.validate(yaml.safe_load(path.read_text()), load("dk.pack.v1"))


@pytest.mark.parametrize("path", SHIPPED, ids=lambda p: p.parent.name)
def test_every_shipped_manifest_agrees_with_both_the_schema_and_the_validator(path):
    """The exported schema and `packs/validate.py` are two descriptions of the same
    shape, written independently. #332: the schema projected `requires.mcp_servers`
    as a string list while the validator required a mapping — a manifest either both
    accept or both reject, never a split verdict where one passes what the other
    fails. Running both over every shipped manifest in the same test is what keeps
    them from diverging again unnoticed.
    """
    from dkify.packs.validate import validate_manifest

    data = yaml.safe_load(path.read_text())
    jsonschema.validate(data, load("dk.pack.v1"))
    errors = validate_manifest(data, dirname=path.parent.name, source=str(path))
    assert not errors, f"{path.parent.name}: " + "; ".join(str(e) for e in errors)


def test_pack_schema_and_validator_agree_mcp_servers_is_a_mapping():
    """The regression #332 was actually filed for: a pack that declares its own,
    self-contained MCP server (`_pack_mcp_servers` in `dkify.packs`) under
    `requires.mcp_servers: {name: {transport, command, ...}}` must validate
    against BOTH the exported schema and `packs/validate.py`, and the old,
    published `array[string]` shape must be rejected by both.
    """
    from dkify.packs.validate import validate_manifest

    base = yaml.safe_load((REPO / "templates/packs/cf/pack.yaml").read_text())
    schema = load("dk.pack.v1")

    mapping = dict(base, requires={
        "mcp_servers": {"qbo-mcp": {"transport": "stdio", "command": "run.sh"}},
    })
    jsonschema.validate(mapping, schema)
    assert validate_manifest(mapping, dirname="cf") == []

    as_string_list = dict(base, requires={"mcp_servers": ["qbo-mcp"]})
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(as_string_list, schema)
    assert validate_manifest(as_string_list, dirname="cf") != []


def test_pack_schema_accepts_both_runtime_tests_forms():
    """connectors uses the mapping form; the others use a string. Both ship."""
    schema = load("dk.pack.v1")
    base = yaml.safe_load((REPO / "templates/packs/cf/pack.yaml").read_text())
    for tests in ("make test", {"command": "make test", "validate": "make validate"}):
        manifest = dict(base, runtime={"package": "cf", "tests": tests})
        jsonschema.validate(manifest, schema)


def test_pack_schema_rejects_a_misspelled_top_level_key():
    manifest = yaml.safe_load((REPO / "templates/packs/cf/pack.yaml").read_text())
    manifest["require"] = {}  # the near-miss validate.py's did-you-mean exists for
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(manifest, load("dk.pack.v1"))


def test_pack_schema_rejects_a_bad_slug():
    manifest = yaml.safe_load((REPO / "templates/packs/cf/pack.yaml").read_text())
    manifest["slug"] = "Not_A_Slug"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(manifest, load("dk.pack.v1"))


def test_triage_wire_schema_accepts_real_artifact_and_rejects_executable_intent():
    from tests.test_refinement_triage import triage_data
    from dkify.graph.triage import parse_triage
    data = parse_triage(yaml.safe_dump(triage_data()))
    jsonschema.validate(data, load("dk.triage.v1"))
    data["intents"][0]["kind"] = "task"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(data, load("dk.triage.v1"))


def test_reviewer_verdict_schema_is_strict():
    schema = load("dk.reviewer.v1")
    jsonschema.validate({"score": 4, "approved": True, "blockers": [], "nits": []}, schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({"score": True, "approved": True, "blockers": [], "nits": []}, schema)


def test_findings_schema_and_reader_agree():
    from dkify.pipeline.findings import FindingsError, parse_findings
    schema = load("dk.findings.v1")
    doc = {"schema": "dk.findings.v1", "source": "jev", "findings": [
        {"id": "TS001", "severity": "high", "title": "t", "location": {"path": "a.ts", "line": 1},
         "source": "jev", "rule": "no-any"}]}
    jsonschema.validate(doc, schema)
    parse_findings(doc["findings"], where="findings")
    bad = {**doc, "findings": [{"id": "X", "severity": "major"}]}
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad, schema)
    with pytest.raises(FindingsError):
        parse_findings(bad["findings"], where="findings")


# --- dk.findings.v1: the exported schema and the reader agree, case by case ---
#
# A schema-only producer (Jev/TypeSafe) validates against the exported file and never
# runs dkify's reader. Every document one accepts, the other must accept too, except for
# the gaps listed in _FINDINGS_INTENDED_GAPS, each of which is deliberate.

def _findings_doc(findings=None, **over):
    doc = {"schema": "dk.findings.v1", "source": "jev",
           "findings": [{"id": "A1", "severity": "low"}] if findings is None else findings}
    doc.update(over)
    return doc


_FINDINGS_CASES = {
    # well-formed
    "empty": _findings_doc([]),
    "full item with tool keys": _findings_doc([{"id": "TS1", "severity": "high", "title": "t",
                                                "location": {"path": "a.ts", "line": 3},
                                                "source": "jev", "rule": "no-any"}]),
    "padded id": _findings_doc([{"id": " A1 ", "severity": "low"}]),
    "line 1.0 is the integer 1 in JSON": _findings_doc(
        [{"id": "A1", "severity": "low", "location": {"path": "a.py", "line": 1.0}}]),
    # every malformed item in tests/test_findings.py
    "findings not a list": _findings_doc("none"),
    "missing id": _findings_doc([{"severity": "high"}]),
    "unknown severity": _findings_doc([{"id": "A1", "severity": "major"}]),
    "location without path": _findings_doc([{"id": "A1", "severity": "low", "location": {"line": 3}}]),
    "line 0": _findings_doc([{"id": "A1", "severity": "low", "location": {"path": "a.py", "line": 0}}]),
    "location extra key": _findings_doc([{"id": "A1", "severity": "low",
                                          "location": {"path": "a.py", "col": 2}}]),
    "title not a string": _findings_doc([{"id": "A1", "severity": "low", "title": 3}]),
    "item not an object": _findings_doc(["A1: high"]),
    # and the edges the review named
    "duplicate ids": _findings_doc([{"id": "A1", "severity": "low"}, {"id": "A1", "severity": "low"}]),
    "whitespace-only id": _findings_doc([{"id": "  ", "severity": "low"}]),
    "empty id": _findings_doc([{"id": "", "severity": "low"}]),
    "whitespace-only item source": _findings_doc([{"id": "A1", "severity": "low", "source": " "}]),
    "whitespace-only document source": _findings_doc(source="  "),
    "line 1.5": _findings_doc([{"id": "A1", "severity": "low", "location": {"path": "a.py", "line": 1.5}}]),
    "line true": _findings_doc([{"id": "A1", "severity": "low", "location": {"path": "a.py", "line": True}}]),
    "location null": _findings_doc([{"id": "A1", "severity": "low", "location": None}]),
    "title null": _findings_doc([{"id": "A1", "severity": "low", "title": None}]),
    "empty path": _findings_doc([{"id": "A1", "severity": "low", "location": {"path": ""}}]),
    "mixed-case severity": _findings_doc([{"id": "A1", "severity": "High"}]),
    "padded severity": _findings_doc([{"id": "A1", "severity": " high"}]),
    "wrong schema id": _findings_doc(schema="dk.findings.v0"),
    "missing source": {"schema": "dk.findings.v1", "findings": []},
    "missing findings": {"schema": "dk.findings.v1", "source": "jev"},
    "extra document key": _findings_doc(extra=1),
    "document not an object": [],
}

#: Where the two deliberately disagree, and which side accepts.
_FINDINGS_INTENDED_GAPS = {
    # JSON Schema cannot state uniqueness of a key across array objects; the `id`
    # description says it, and the reader enforces it.
    "duplicate ids": "reader rejects",
    # D13: producers MUST emit lowercase (the schema's enum), but the reader normalises
    # case so a sloppy producer's `HIGH` still blocks rather than being thrown away.
    "mixed-case severity": "reader accepts",
}


@pytest.mark.parametrize("case", sorted(_FINDINGS_CASES))
def test_findings_schema_and_reader_agree_case_by_case(case, tmp_path):
    from dkify.pipeline.findings import FindingsError, load_external_findings
    doc = _FINDINGS_CASES[case]
    try:
        jsonschema.validate(doc, load("dk.findings.v1"))
        schema_ok = True
    except jsonschema.ValidationError:
        schema_ok = False
    target = tmp_path / ".dk/specs/001-x/findings/jev.json"
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps(doc))
    try:
        load_external_findings(tmp_path, "001-x")
        reader_ok = True
    except FindingsError:
        reader_ok = False
    gap = _FINDINGS_INTENDED_GAPS.get(case)
    if gap == "reader rejects":
        assert schema_ok and not reader_ok
    elif gap == "reader accepts":
        assert reader_ok and not schema_ok
    else:
        assert schema_ok == reader_ok, f"schema={'accepts' if schema_ok else 'rejects'}, " \
                                       f"reader={'accepts' if reader_ok else 'rejects'}"


def test_the_findings_schema_documents_what_it_cannot_enforce():
    item = load("dk.findings.v1")["properties"]["findings"]["items"]
    assert "unique" in item["properties"]["id"]["description"]
    assert "lowercase" in item["properties"]["severity"]["description"]


# --- dk.marketplace.v1, dk.plugin.v1, dk.lock.v1 (spec 016 T008) ---------------

def _schema_ok(name: str, document) -> bool:
    return not list(jsonschema.Draft202012Validator(load(name)).iter_errors(document))


def test_the_marketplace_contracts_are_exported_and_drift_checked():
    schemas = build_all()
    for name in ("dk.marketplace.v1", "dk.plugin.v1", "dk.lock.v1"):
        assert schemas[name]["$id"].endswith(f"/{name}.json")
        assert name not in drift(SCHEMA_DIR)


def test_the_marketplace_schemas_are_built_from_the_validator_constants():
    from dkify.marketplace import index, lock, plugin

    m = load("dk.marketplace.v1")
    assert set(m["properties"]) == index.TOP_KEYS and set(m["required"]) == index.REQUIRED
    assert set(m["properties"]["entries"]["items"]["properties"]) == index.ENTRY_KEYS
    assert m["properties"]["name"]["pattern"] == index.NAME.pattern
    p = load("dk.plugin.v1")
    assert set(p["properties"]) == plugin.TOP_KEYS and set(p["required"]) == plugin.REQUIRED
    assert p["properties"]["requires"]["properties"]["env"]["items"]["pattern"] == plugin.ENV_NAME.pattern
    lk = load("dk.lock.v1")
    assert set(lk["properties"]["entries"]["additionalProperties"]["properties"]) == lock.ENTRY_KEYS
    assert lk["properties"]["entries"]["additionalProperties"]["properties"]["sha"]["pattern"] == lock.SHA.pattern


def _real_index_documents():
    """Real `to_dict()` output (stack.md, "Schemas"), plus the two live-shape fixtures."""
    from dkify.marketplace import index

    fixtures = REPO / "tests" / "fixtures" / "marketplaces"
    parsed = [index.loads((fixtures / f).read_text(), f) for f in ("live-private.yaml", "live-public.yaml")]
    parsed.append(index.MarketplaceIndex(
        name="dkify-marketplace-private", visibility="private", scope="customer:acme",
        description="Private plugins", entries=(
            index.Entry("hubspot", "plugin", "plugins/hubspot", "1.0.0",
                        index.EntryRequires(">=3.2,<4"), "HubSpot CRM"),
            index.Entry("catalog", "harness", "harness/catalog", "0.1.0-rc.1",
                        index.EntryRequires(">=3.4"), "A harness entry"))))
    return [p.to_dict() for p in parsed]


@pytest.mark.parametrize("document", _real_index_documents())
def test_real_marketplace_indexes_satisfy_the_schema(document):
    assert _schema_ok("dk.marketplace.v1", document)


def test_a_real_plugin_manifest_satisfies_the_schema():
    from dkify.marketplace import plugin

    real = plugin.Plugin(
        name="hubspot", version="1.0.0", description="HubSpot CRM",
        requires=plugin.PluginRequires(">=3.2,<4", ("HUBSPOT_SERVICE_KEY",), ("hubspot",)),
        commands=(plugin.Command("setup", "Install and authenticate.", "commands/setup.md"),),
        config=("config/hubspot.example.yaml",), runtime=plugin.Runtime("runtime", "dk-hubspot"))
    minimal = plugin.Plugin(name="echo", version="1.0.0", description="Echo",
                            requires=plugin.PluginRequires(">=3.2"),
                            commands=(plugin.Command("say", "Say it.", "commands/say.md"),))
    for p in (real, minimal):
        assert _schema_ok("dk.plugin.v1", p.to_dict())
        assert plugin.parse(p.to_dict()) == p


def test_a_real_lock_satisfies_the_schema(tmp_path):
    from dkify.marketplace import lock

    pins = lock.Lock({"hubspot": lock.LockEntry(
        kind="plugin", source="data-kinetic/dkify-marketplace-private", ref="hubspot--v1.0.0",
        version="1.0.0", sha="0123456789abcdef0123456789abcdef01234567",
        content_hash="sha256:" + "0" * 64)})
    lock.save(tmp_path, pins)
    assert _schema_ok("dk.lock.v1", json.loads(lock.lock_path(tmp_path).read_text()))
    assert _schema_ok("dk.lock.v1", lock.Lock().to_dict())


_INDEX = {"schema": "dk.marketplace.v1", "name": "m", "visibility": "private", "entries": []}
_ENTRY = {"name": "hubspot", "kind": "plugin", "path": "plugins/hubspot", "version": "1.0.0",
          "requires": {"dkify": ">=3.2"}, "description": "d"}


@pytest.mark.parametrize("document", [
    {**_INDEX, "visibility": "public", "scope": "customer:acme"},
    {**_INDEX, "visibility": "public", "scope": None},
    {**_INDEX, "scope": "acme"},
    {**_INDEX, "name": "a--b"},
    {**_INDEX, "extra": 1},
    {**_INDEX, "entries": [{**_ENTRY, "visibility": "private"}]},
    {**_INDEX, "entries": [{**_ENTRY, "name": "dk-crm"}]},
    {**_INDEX, "entries": [{**_ENTRY, "name": "dkify"}]},
    {**_INDEX, "entries": [{**_ENTRY, "kind": "pack"}]},
    {**_INDEX, "entries": [{**_ENTRY, "version": "1.0"}]},
    {**_INDEX, "entries": [{**_ENTRY, "path": "../x"}]},
    {**_INDEX, "entries": [{**_ENTRY, "path": "/x"}]},
    {**_INDEX, "entries": [{**_ENTRY, "path": "."}]},
    {**_INDEX, "entries": [{**_ENTRY, "path": "./"}]},
    {**_INDEX, "entries": [{**_ENTRY, "path": ""}]},
    {**_INDEX, "entries": [{**_ENTRY, "path": "./."}]},
    {**_INDEX, "entries": [{**_ENTRY, "path": ".//"}]},
    {**_INDEX, "entries": [{**_ENTRY, "path": "./plugins/x"}]},
    {**_INDEX, "entries": [{**_ENTRY, "version": "1.0.0-."}]},
    {**_INDEX, "entries": [{**_ENTRY, "version": "1.0.0-rc.1"}]},
    {**_INDEX, "entries": [{**_ENTRY, "requires": {}}]},
    {**_INDEX, "entries": [{**_ENTRY, "description": "  "}]},
])
def test_the_marketplace_schema_and_validator_agree(document):
    from dkify.marketplace import index

    assert _schema_ok("dk.marketplace.v1", document) == (index.check_document(document) == [])


_PLUGIN = {"schema": "dk.plugin.v1", "name": "echo", "version": "1.0.0", "description": "Echo",
           "requires": {"dkify": ">=3.2"},
           "commands": [{"verb": "say", "description": "Say.", "body": "commands/say.md"}]}


@pytest.mark.parametrize("document", [
    _PLUGIN,
    {**_PLUGIN, "dkify": ">=1.0"},
    {**_PLUGIN, "name": "dk"},
    {**_PLUGIN, "commands": []},
    {**_PLUGIN, "commands": [{"verb": "say", "description": "Say.", "body": "say.txt"}]},
    {**_PLUGIN, "requires": {"dkify": ">=3.2", "env": ["lower_case"]}},
    {**_PLUGIN, "requires": {"dkify": ">=3.2", "env": ["HUBSPOT_SERVICE_KEY"], "mcp_servers": ["hubspot"]}},
    {**_PLUGIN, "config": ["config/x.example.yaml"]},
    {**_PLUGIN, "config": ["config/x.yaml"]},
    {**_PLUGIN, "config": [".example.yaml"]},
    {**_PLUGIN, "config": ["config/.example.yaml"]},
    {**_PLUGIN, "config": ["..example.yaml"]},
    {**_PLUGIN, "config": ["x.example.yaml/"]},
    {**_PLUGIN, "runtime": {"path": ".", "entry": "dk-echo"}},
    {**_PLUGIN, "runtime": {"path": "./", "entry": "dk-echo"}},
    {**_PLUGIN, "runtime": {"path": "", "entry": "dk-echo"}},
    {**_PLUGIN, "runtime": {"path": "./runtime", "entry": "dk-echo"}},
    {**_PLUGIN, "requires": {"dkify": ">=3.2", "mcp_servers": ["google_workspace"]}},
    {**_PLUGIN, "requires": {"dkify": ">=3.2", "mcp_servers": ["bad name"]}},
    {**_PLUGIN, "version": "1.0.0-a..b"},
    {**_PLUGIN, "runtime": {"path": "runtime", "entry": "dk-echo"}},
    {**_PLUGIN, "runtime": {"path": "runtime"}},
])
def test_the_plugin_schema_and_validator_agree(document):
    from dkify.marketplace import plugin

    assert _schema_ok("dk.plugin.v1", document) == (plugin.check_document(document) == [])


_ROW = {"kind": "plugin", "source": "s", "ref": "echo--v1.0.0", "version": "1.0.0",
        "sha": "a" * 40, "content_hash": "sha256:" + "b" * 64}


@pytest.mark.parametrize("entries", [
    {"echo": _ROW},
    {"echo": {**_ROW, "kind": "harness"}},
    {"echo": {**_ROW, "sha": "a" * 39}},
    {"echo": {**_ROW, "content_hash": "sha256:xyz"}},
    {"echo": {**_ROW, "extra": 1}},
    {"dk": {**_ROW, "ref": "dk--v1.0.0"}},
    {"Echo": {**_ROW, "ref": "Echo--v1.0.0"}},
])
def test_the_lock_schema_and_validator_agree(entries):
    from dkify.marketplace import lock

    document = {"schema": "dk.lock.v1", "entries": entries}
    assert _schema_ok("dk.lock.v1", document) == (lock.check_document(document) == [])


def test_frozen_contracts_unchanged():
    """[FROZN] SC-010. `.dk/scripts/check-frozen-schemas.py` holds the pins; this runs it
    by path rather than keeping a second copy of the hashes."""
    import subprocess
    import sys

    script = REPO / ".dk" / "scripts" / "check-frozen-schemas.py"
    done = subprocess.run([sys.executable, str(script)], cwd=REPO, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr


# --- dk.stage-status.v2: real to_dict_v2() output, validated twice (030 FR-025) [FROZN] ---
#
# Built from a real `git init` repository so every closure the judge can return appears in
# one document — a hand-written v2 example would prove only that the schema agrees with it.

_STAGE_V2_CI = "https://github.com/acme/demo/actions/runs/1"


def _fixture_git(root: pathlib.Path, *args: str) -> str:
    import os
    import subprocess

    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(
        ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
         "-c", "commit.gpgsign=false", *args],
        cwd=root, env=env, check=True, capture_output=True, text=True).stdout.strip()


def _closed_by(sha: str, conclusion: str = "success", suffix: str = "") -> str:
    return (f"**Closed by**: {sha} · CI {_STAGE_V2_CI} · {conclusion} · "
            f"recorded 2026-09-28T20:00:00Z{suffix}\n")


def _stage_status_with_every_closure(tmp_path: pathlib.Path) -> pathlib.Path:
    root = tmp_path / "repo"
    root.mkdir()
    _fixture_git(root, "init", "-q", "-b", "main")
    (root / "a.txt").write_text("a\n")
    _fixture_git(root, "add", "a.txt")
    _fixture_git(root, "commit", "-q", "-m", "merged")
    merged = _fixture_git(root, "rev-parse", "HEAD")
    _fixture_git(root, "checkout", "-q", "-b", "side")
    (root / "b.txt").write_text("b\n")
    _fixture_git(root, "add", "b.txt")
    _fixture_git(root, "commit", "-q", "-m", "never merged")
    side = _fixture_git(root, "rev-parse", "HEAD")
    _fixture_git(root, "checkout", "-q", "main")

    stages = [
        ("✅", _closed_by(merged)),                                  # verified
        ("✅", _closed_by(side, suffix=" · source: manual")),        # contradicted
        ("✅", ""),                                                  # claimed
        ("✅", _closed_by("0" * 40)),                                # unverifiable
        ("⏳", _closed_by(merged, "failure", " · source: actions")),  # open, evidence kept
    ]
    body = "".join(
        f"## Stage {n} — Stage {n} {mark}\n\n**Exit gate**: T00{n} green\n{line}"
        f"**Task range**: T00{n}-T00{n}\n\n- {mark} T00{n} — work\n\n"
        for n, (mark, line) in enumerate(stages, start=1))
    feature_dir = root / ".dk" / "specs" / "042-demo"
    feature_dir.mkdir(parents=True)
    (feature_dir / "stage-status.md").write_text(
        "# Stage Status — 042-demo\n\n**Pipeline state**: in-progress\n"
        f"**Current stage pointer**: Stage 5\n\n{body}## Next action\n\nStage 5.\n")
    return feature_dir


_V2_ONLY_STAGE_KEYS = ("closure", "closure_reason", "evidence")


def test_real_v2_output_validates_against_v2_and_its_v1_part_against_v1(tmp_path):
    from dkify.pipeline.stage import read_stage_status

    status = read_stage_status(_stage_status_with_every_closure(tmp_path))
    v2 = status.to_dict_v2("042-demo")

    assert not list(jsonschema.Draft202012Validator(load("dk.stage-status.v2")).iter_errors(v2))
    assert [s["closure"] for s in v2["stages"]] == [
        "verified", "contradicted", "claimed", "unverifiable", "open"]
    assert v2["default_branch"] == "main"
    assert v2["stages"][1]["evidence"]["source"] == "manual"
    assert v2["stages"][2]["evidence"] is None
    assert v2["stages"][4]["evidence"]["ci_conclusion"] == "failure"
    assert [s["state"] for s in v2["stages"]] == ["closed"] * 4 + ["open"]  # FR-024

    # The second validation: strip what v2 added and the rest IS the v1 document — same
    # keys, same values — and it validates against the unchanged v1 schema.
    v1 = {k: v for k, v in v2.items() if k != "default_branch"} | {"schema": "dk.stage-status.v1"}
    v1["stages"] = [{k: v for k, v in s.items() if k not in _V2_ONLY_STAGE_KEYS}
                    for s in v2["stages"]]
    assert v1 == status.to_dict("042-demo")
    assert not list(jsonschema.Draft202012Validator(load("dk.stage-status.v1")).iter_errors(v1))
    # And the two are distinct contracts: v1 refuses the v2 document outright.
    assert list(jsonschema.Draft202012Validator(load("dk.stage-status.v1")).iter_errors(v2))


def test_v2_without_git_is_valid_with_a_null_default_branch(tmp_path):
    from dkify.pipeline.stage import read_stage_status

    (tmp_path / "stage-status.md").write_text(
        "## Stage 1 — Parser ✅\n\n" + _closed_by("a" * 40) + "\n## Stage 2 — Judge ⏳\n")
    v2 = read_stage_status(tmp_path).to_dict_v2("042-demo")

    assert not list(jsonschema.Draft202012Validator(load("dk.stage-status.v2")).iter_errors(v2))
    assert v2["default_branch"] is None
    assert [s["closure"] for s in v2["stages"]] == ["unverifiable", "open"]


def test_stage_closure_is_unknown_until_judged(tmp_path):
    from dkify.pipeline.stage import read_stage_status

    status = read_stage_status(_stage_status_with_every_closure(tmp_path))
    assert [s.closure for s in status.stages] == [None] * 5
    status.judge()
    assert [s.closure == "verified" for s in status.stages] == [True, False, False, False, False]


@pytest.mark.parametrize("mutate", [
    pytest.param(lambda d: d["stages"][0].update(closure="closed"), id="unknown-closure"),
    pytest.param(lambda d: d["stages"][0].pop("closure_reason"), id="missing-closure-reason"),
    pytest.param(lambda d: d["stages"][1]["evidence"].update(sha="1a2b"), id="short-sha"),
    pytest.param(lambda d: d["stages"][1]["evidence"].update(ci_url="http://x"), id="http-url"),
    pytest.param(lambda d: d["stages"][1]["evidence"].update(source="guess"), id="bad-source"),
    pytest.param(lambda d: d["stages"][1].update(closure_reason="x" * 201), id="long-reason"),
    pytest.param(lambda d: d.pop("default_branch"), id="missing-default-branch"),
    pytest.param(lambda d: d.update(schema="dk.stage-status.v1"), id="v1-const"),
])
def test_the_v2_schema_rejects_what_the_contract_forbids(tmp_path, mutate):
    from dkify.pipeline.stage import read_stage_status

    v2 = read_stage_status(_stage_status_with_every_closure(tmp_path)).to_dict_v2("042-demo")
    mutate(v2)
    assert list(jsonschema.Draft202012Validator(load("dk.stage-status.v2")).iter_errors(v2))


def test_the_v2_schema_extends_v1_without_changing_it():
    from dkify.feature_sync import stage_status_schema

    v1, v2 = stage_status_schema(1), stage_status_schema(2)
    assert stage_status_schema() == v1 == load("dk.stage-status.v1")
    assert v2 == load("dk.stage-status.v2")
    for key, prop in v1["properties"].items():
        if key not in ("schema", "stages"):
            assert v2["properties"][key] == prop
    s1, s2 = v1["properties"]["stages"]["items"], v2["properties"]["stages"]["items"]
    assert all(s2["properties"][k] == p for k, p in s1["properties"].items())
    assert set(s1["required"]) < set(s2["required"])
    with pytest.raises(ValueError):
        stage_status_schema(3)
