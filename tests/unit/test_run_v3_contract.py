"""R0 on main (DKDEVOPS-418): the dk.run.v3 run record, its golden vectors and the dk.run.sync.v3
envelope. [FROZN] [NOLOG] [PRIVY]

These files are contracts, not code. main has no run projection (run sync is dkify-ops'), so
nothing here generates them. Each one is pinned by sha256 to the bytes it was carried over with,
or to a named correction of fact; schemas/contracts/README.md names every source commit, every
correction and how dk.run.sync.v3.json was composed.

main depends on no JSON Schema library (dkify.validate is hand-written for the same reason), so
`check()` below implements exactly the JSON Schema 2020-12 keywords the two schema files use. A
keyword or format outside that set fails `test_the_schemas_use_only_what_check_implements`; it is
never skipped silently.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
import uuid
from datetime import datetime
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
RUN_V3 = REPO / "schemas" / "dk.run.v3.json"
SYNC_V3 = REPO / "schemas" / "dk.run.sync.v3.json"
VECTORS = REPO / "tests" / "fixtures" / "dk-run-v3" / "v1.json"

#: Never re-pin to an edited file: a changed byte is a new schema version, or a new v2.json beside
#: the vectors. The one exception is a prose contract (.md) whose sentence stopped being true: it is
#: corrected without moving any field, type or semantics, and schemas/contracts/README.md names it.
PINNED = {
    "schemas/dk.run.v3.json": "27421396688d0a532d1b7a00ed3d7cc8f0b9b22e7624846a8b673dfa8383467d",
    "schemas/dk.run.sync.v3.json": "40e8cf2c36b5c57f14315fba70fa47cb91538e36c82b01a9e0a95b077f4d94b0",
    "tests/fixtures/dk-run-v3/v1.json": "655ddb1a35558f6c548c6eb33b5f68c55a6032c47952b18d4791dbc66fc46565",
    "schemas/contracts/dk.run.v3.md": "8483031f67e6552e3cfaed8ed054e0e653c3b5b26c8474604ab25cd88d1a2747",
    "schemas/contracts/dk.run.sync.v3.md": "f60b681709216ab881b6dd9495a7c639bc28becc5fde048b43fd42a9cc5f4719",
}

# --- the validator: the 2020-12 subset these files use ------------------------------------------

KEYWORDS = frozenset({"$schema", "$id", "title", "description", "type", "const", "enum", "properties",
                      "required", "additionalProperties", "items", "anyOf", "oneOf", "minimum",
                      "minLength", "maxLength", "pattern", "format"})
DATE_TIME = re.compile(r"^\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(\.\d+)?([Zz]|[+-]\d{2}:\d{2})\Z", re.ASCII)
UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\Z")


def _date_time(value: str) -> bool:
    if not DATE_TIME.match(value):
        return False
    try:
        datetime.fromisoformat(value.upper().replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


FORMATS = {"date-time": _date_time, "uuid": lambda value: bool(UUID.match(value))}


def _is(value, kind: str) -> bool:
    number = isinstance(value, (int, float)) and not isinstance(value, bool)
    return {"null": value is None, "boolean": isinstance(value, bool), "string": isinstance(value, str),
            "array": isinstance(value, list), "object": isinstance(value, dict), "number": number,
            "integer": number and (isinstance(value, int) or value.is_integer())}[kind]


def _same(a, b) -> bool:
    """JSON equality: `true` is not `1`."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    return a == b


def _pattern(pattern: str) -> re.Pattern:
    # ECMA-262 semantics for the patterns here: `$` is the end of input (Python's also matches
    # before a final newline) and `\d` is ASCII.
    if pattern.endswith("$") and not pattern.endswith("\\$"):
        pattern = pattern[:-1] + r"\Z"
    return re.compile(pattern, re.ASCII)


def check(value, schema: dict, at: str = "$") -> list[str]:
    """Every violation of `schema` by `value`; empty when it is valid."""
    if "type" in schema:
        kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is(value, kind) for kind in kinds):
            return [f"{at}: not {' | '.join(kinds)}"]
    errors = []
    if "const" in schema and not _same(value, schema["const"]):
        errors.append(f"{at}: not the const {schema['const']!r}")
    if "enum" in schema and not any(_same(value, option) for option in schema["enum"]):
        errors.append(f"{at}: outside the enum")
    if "anyOf" in schema and all(check(value, branch, at) for branch in schema["anyOf"]):
        errors.append(f"{at}: matches no anyOf branch")
    if "oneOf" in schema:
        matched = sum(not check(value, branch, at) for branch in schema["oneOf"])
        if matched != 1:
            errors.append(f"{at}: matches {matched} oneOf branches")
    if _is(value, "number") and "minimum" in schema and value < schema["minimum"]:
        errors.append(f"{at}: below {schema['minimum']}")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", math.inf):
            errors.append(f"{at}: length {len(value)} out of range")
        if "pattern" in schema and not _pattern(schema["pattern"]).search(value):
            errors.append(f"{at}: does not match {schema['pattern']}")
        if "format" in schema and not FORMATS[schema["format"]](value):
            errors.append(f"{at}: not a {schema['format']}")
    if isinstance(value, dict):
        errors += [f"{at}.{key}: required" for key in schema.get("required", []) if key not in value]
        properties, extra = schema.get("properties", {}), schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in properties:
                errors += check(item, properties[key], f"{at}.{key}")
            elif extra is False:
                errors.append(f"{at}.{key}: not allowed")
            elif isinstance(extra, dict):
                errors += check(item, extra, f"{at}.{key}")
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            errors += check(item, schema["items"], f"{at}[{index}]")
    return errors


def _subschemas(schema: dict):
    """Every schema object inside `schema`, itself included."""
    yield schema
    for key in ("anyOf", "oneOf"):
        for branch in schema.get(key, []):
            yield from _subschemas(branch)
    for item in schema.get("properties", {}).values():
        yield from _subschemas(item)
    for key in ("items", "additionalProperties"):
        if isinstance(schema.get(key), dict):
            yield from _subschemas(schema[key])


# --- RFC 8785 for the values in the vectors ------------------------------------------------------

def canonical(value) -> str:
    """RFC 8785 (JCS) text. Keys sort by UTF-16 code units. A float is written as ECMAScript writes
    it, which `repr` matches for a finite float without an exponent; any other float raises."""
    if isinstance(value, dict):
        keys = sorted(value, key=lambda key: key.encode("utf-16-be"))
        return "{" + ",".join(json.dumps(key, ensure_ascii=False) + ":" + canonical(value[key]) for key in keys) + "}"
    if isinstance(value, list):
        return "[" + ",".join(canonical(item) for item in value) + "]"
    if isinstance(value, float):
        if not math.isfinite(value) or "e" in repr(value):
            raise ValueError(f"{value!r} is outside what this canonicalizer handles")
        return str(int(value)) if value.is_integer() else repr(value)
    return json.dumps(value, ensure_ascii=False)


def digest(value) -> str:
    return "sha256:" + hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


# --- fixtures ------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def run_v3() -> dict:
    return json.loads(RUN_V3.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def sync_v3() -> dict:
    return json.loads(SYNC_V3.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def vectors() -> dict:
    return json.loads(VECTORS.read_text(encoding="utf-8"))


def _envelope(vector: dict, **extra) -> dict:
    return {"schema": "dk.run.sync.v3", "mutation_id": str(uuid.uuid5(uuid.NAMESPACE_URL, vector["name"])),
            "content_hash": vector["sha256"], "run": copy.deepcopy(vector["run"]), **extra}


def _stage_status_v2() -> dict:
    """A dk.stage-status.v2 document: v1's fields plus `default_branch` and each stage's closure."""
    gate = {"type": "prerequisite", "condition": "Stage 0 closed", "state": "met"}
    return {"schema": "dk.stage-status.v2", "feature": "001-three", "pipeline_state": "in-progress",
            "pointer": 1, "next_action": "close stage 1", "updated_at": "2026-10-06T12:00:00Z",
            "default_branch": "origin/main",
            "stages": [{"id": 1, "title": "Contracts", "state": "closed", "task_ids": ["T001", "T002"],
                        "deferred_task_ids": [], "entry_gates": [gate],
                        "exit_gates": [{**gate, "type": "runtime-green"}], "closure": "verified",
                        "closure_reason": None,
                        "evidence": {"sha": "0123456789abcdef0123456789abcdef01234567",
                                     "ci_url": "https://ci.invalid/runs/1", "ci_conclusion": "success",
                                     "recorded_at": "2026-10-06T12:00:00Z", "source": "gh"}}]}


def _feature(stage_status: dict | None) -> dict:
    section = {"slug": "001-three", "number": 1,
               "hashes": {"spec": "sha256:" + "a" * 64, "plan": "sha256:" + "b" * 64, "tasks": None},
               "graph": None, "stage_status": stage_status}
    return {**section, "content_hash": digest(section)}


# --- pins ----------------------------------------------------------------------------------------

def _digest_problem(name: str, data: bytes) -> str | None:
    found = hashlib.sha256(data).hexdigest()
    return None if found == PINNED[name] else f"{name}: sha256 {found} is not the pinned {PINNED[name]}"


@pytest.mark.parametrize("name", sorted(PINNED))
def test_each_contract_file_is_its_pinned_bytes(name):
    assert _digest_problem(name, (REPO / name).read_bytes()) is None


def test_the_packaged_schema_is_the_contract_byte_for_byte():
    """#615: packaged dkify validates its export against share/data/dk.run.v3.json, which must be these bytes."""
    shipped = REPO / "src" / "dkify" / "share" / "data" / "dk.run.v3.json"
    assert shipped.read_bytes() == RUN_V3.read_bytes()
    assert _digest_problem("schemas/dk.run.v3.json", shipped.read_bytes()) is None


@pytest.mark.parametrize("offset", [0, 1000, -2])
def test_one_flipped_byte_fails_the_pin(offset):
    """Planted violation: one byte anywhere and the schema is no longer the contract."""
    data = bytearray(RUN_V3.read_bytes())
    data[offset] ^= 0x01
    assert _digest_problem("schemas/dk.run.v3.json", bytes(data)) is not None


# --- the schemas ---------------------------------------------------------------------------------

def test_the_schemas_use_only_what_check_implements(run_v3, sync_v3):
    for schema in (run_v3, sync_v3):
        for sub in _subschemas(schema):
            assert set(sub) <= KEYWORDS, sorted(set(sub) - KEYWORDS)
            assert sub.get("format", "date-time") in FORMATS
            assert isinstance(sub.get("additionalProperties", True), (bool, dict))


def test_dk_run_v3_is_the_017_run_record(run_v3):
    assert run_v3["title"] == "dk.run.v3" and run_v3["properties"]["schema"] == {"const": "dk.run.v3"}
    assert run_v3["$id"] == "https://schemas.datakinetic.com/dkify/dk.run.v3.json"
    assert run_v3["additionalProperties"] is False and len(run_v3["properties"]) == 33
    assert set(run_v3["required"]) == {"schema", "run_id", "command", "kind", "outcome", "dry_run", "revision",
                                       "attempt", "files_touched_count", "gates", "compactions", "extensions",
                                       "agent_profile"}
    assert set(run_v3["properties"]["tokens"]["properties"]) == {"prompt", "completion", "thinking", "cache_read",
                                                                 "cache_write"}


def test_the_sync_envelope_is_the_030_contract(run_v3, sync_v3):
    """030 contracts/dk.run.sync.v3.md @ f9dcd680, row by row."""
    assert sync_v3["$id"] == "https://schemas.datakinetic.com/dkify/dk.run.sync.v3.json"
    assert sync_v3["additionalProperties"] is False
    assert sync_v3["required"] == ["schema", "mutation_id", "content_hash", "run"]
    props = sync_v3["properties"]
    assert list(props) == ["schema", "mutation_id", "content_hash", "run", "feature"]
    assert props["schema"] == {"const": "dk.run.sync.v3"}
    assert props["mutation_id"] == {"type": "string", "format": "uuid"}
    assert props["content_hash"] == {"type": "string", "pattern": "^sha256:[0-9a-f]{64}$"}
    # `run` is dk.run.v3 by value: the file above minus its $schema and $id.
    assert props["run"] == {k: v for k, v in run_v3.items() if k not in ("$schema", "$id")}
    feature = props["feature"]["properties"]
    graphs = feature["graph"]["anyOf"][1]["oneOf"]
    assert [g["properties"]["schema"] for g in graphs] == [{"const": "dk.graph.v1"}] * 2
    stage_status = feature["stage_status"]["anyOf"][1]
    assert stage_status["properties"]["schema"] == {"const": "dk.stage-status.v2"}
    assert "default_branch" in stage_status["required"]
    stage = stage_status["properties"]["stages"]["items"]
    assert {"closure", "closure_reason", "evidence"} <= set(stage["required"])
    assert stage["properties"]["closure"]["enum"] == ["verified", "claimed", "unverifiable", "contradicted", "open"]


# --- the golden vectors --------------------------------------------------------------------------

def test_the_vectors_cover_what_fr_042_names(vectors):
    assert vectors["schema"] == "dk.run-v3-vectors.v1" and vectors["runSchema"] == "dk.run.v3"
    runs = {v["name"]: v["run"] for v in vectors["valid"]}
    assert list(runs) == ["pre-v3", "claude-every-field", "non-claude-null-cache", "observed-none"]
    pre = runs["pre-v3"]
    assert pre["tokens"]["cache_read"] is None and pre["tokens"]["cache_write"] is None
    assert pre["compactions"] is None and pre["extensions"] == [] and pre["agent_profile"] is None
    every = runs["claude-every-field"]
    assert [c["rereads_after"] for c in every["compactions"]] == [2, None]
    assert every["extensions"] and every["agent_profile"] is not None and None not in every["tokens"].values()
    other = runs["non-claude-null-cache"]
    assert other["agent"] != "claude"
    assert other["tokens"]["cache_read"] is None and other["tokens"]["cache_write"] is None
    assert runs["observed-none"]["compactions"] == []
    assert len(vectors["invalid"]) == 9


@pytest.mark.parametrize("index", range(4))
def test_each_valid_vector_validates_against_dk_run_v3(run_v3, vectors, index):
    vector = vectors["valid"][index]
    assert check(vector["run"], run_v3) == [], vector["name"]


@pytest.mark.parametrize("index", range(4))
def test_each_valid_vector_is_its_canonical_bytes_and_digest(vectors, index):
    """What a consumer checks without dkify: RFC 8785 of `run` is `canonical`; its sha256 is `sha256`."""
    vector = vectors["valid"][index]
    assert canonical(vector["run"]) == vector["canonical"]
    assert "sha256:" + hashlib.sha256(vector["canonical"].encode("utf-8")).hexdigest() == vector["sha256"]


@pytest.mark.parametrize("index", range(9))
def test_each_invalid_vector_is_rejected(run_v3, vectors, index):
    case = vectors["invalid"][index]
    assert check(case["run"], run_v3), f"accepted {case['name']}: {case['reason']}"


PLANTED = {
    "a worktree path on the wire": lambda run: run.update(worktree="/home/someone/repo"),
    "the v2 discriminator": lambda run: run.update(schema="dk.run.v2"),
    "a token count as a string": lambda run: run["tokens"].update(prompt="2400"),
    "a float count": lambda run: run["tokens"].update(cache_read=1.5),
    "a short patch_sha": lambda run: run["extensions"][0].update(patch_sha="a1b2"),
    "a compaction time without a zone": lambda run: run["compactions"][0].update(at="2026-10-06T12:03:00"),
    "a patch_sha ending in a newline": lambda run: run["extensions"][0].update(patch_sha="a1b2c3d\n"),
}


@pytest.mark.parametrize("defect", sorted(PLANTED))
def test_a_planted_invalid_vector_is_rejected(run_v3, vectors, defect):
    """Defects the file does not carry, planted into the every-field vector."""
    run = copy.deepcopy(vectors["valid"][1]["run"])
    assert check(run, run_v3) == []
    PLANTED[defect](run)
    assert check(run, run_v3), defect


def test_nothing_in_the_vectors_is_path_shaped(vectors):
    """[PRIVY] [NOLOG]: the source records carried a worktree, touched files and a `result` naming a
    path; none of it is on the wire, so none of it is in the file."""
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

    assert [s for s in strings(vectors) if "/" in s or "\\" in s or s.startswith("~")] == []


# --- a vector in the dk.run.sync.v3 envelope -----------------------------------------------------

@pytest.mark.parametrize("index", range(4))
def test_each_vector_in_a_sync_envelope_validates(sync_v3, vectors, index):
    vector = vectors["valid"][index]
    envelope = _envelope(vector)
    assert envelope["content_hash"] == digest(envelope["run"])
    assert check(envelope, sync_v3) == [], vector["name"]
    assert check(_envelope(vector, feature=_feature(_stage_status_v2())), sync_v3) == [], vector["name"]
    assert check(_envelope(vector, feature=_feature(None)), sync_v3) == [], vector["name"]


def test_the_sync_envelope_rejects_what_v3_changed(sync_v3, vectors):
    """Planted violations: the v2 shape of each part v3 changed, and envelope defects, each fail."""
    vector = vectors["valid"][1]
    v2_discriminator = {**_envelope(vector), "schema": "dk.run.sync.v2"}
    v2_run = _envelope(vector)
    v2_run["run"]["schema"] = "dk.run.v2"
    for key in ("compactions", "extensions", "agent_profile"):
        del v2_run["run"][key]
    for key in ("cache_read", "cache_write"):
        del v2_run["run"]["tokens"][key]
    stage_status_v1 = _stage_status_v2()
    stage_status_v1["schema"] = "dk.stage-status.v1"
    for stage in stage_status_v1["stages"]:
        for key in ("closure", "closure_reason", "evidence"):
            del stage[key]
    del stage_status_v1["default_branch"]
    planted = {
        "a v2 discriminator": v2_discriminator,
        "a dk.run.v2 run": v2_run,
        "a dk.stage-status.v1 stage view": _envelope(vector, feature=_feature(stage_status_v1)),
        "an invalid golden vector as the run": {**_envelope(vector), "run": vectors["invalid"][0]["run"]},
        "a content_hash that is not a digest": {**_envelope(vector), "content_hash": "sha256:xyz"},
        "a mutation_id that is not a uuid": {**_envelope(vector), "mutation_id": "not-a-uuid"},
        "an unknown envelope key": _envelope(vector, dkify_version="3.6.5"),
    }
    accepted = [name for name, envelope in planted.items() if not check(envelope, sync_v3)]
    assert accepted == []
