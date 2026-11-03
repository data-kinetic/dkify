"""The hub's canonical schemas and dkify's vendored copies (FR-007, SC-003).

One source in `schemas/`, one vendored copy in dkify, and the copy is pinned by `SCHEMA_SHA256` — a copy that is not the
canonical file, or a pin that no longer matches it, is a contract that means two things. These assertions read bytes:
formatting is the contract here, not an implementation detail.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

from dkify import app

HUB = Path(__file__).resolve().parents[5]
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "dkav3-conformance"
CANONICAL_APP = HUB / "schemas" / "dkav3.app.v1.json"
CANONICAL_VERDICT = HUB / "schemas" / "dkav3.verdict.v1.json"
VENDORED_APP = Path(app.__file__).resolve().parent / "share" / "contracts" / app.SCHEMA_FILE
PRODUCER = HUB / "tools" / "scripts" / "verdict.mjs"


def test_the_hub_carries_both_canonical_schemas():
    for path in (CANONICAL_APP, CANONICAL_VERDICT):
        assert path.is_file(), f"{path.relative_to(HUB)} is the one source; nothing else may hold a copy"
        json.loads(path.read_text(encoding="utf-8"))


def test_the_app_schema_is_the_version_the_platform_released():
    schema = json.loads(CANONICAL_APP.read_text(encoding="utf-8"))
    assert "role_identifiers" in json.dumps(schema), "v1.1.0 is the version with role_identifiers"
    assert "pg_role" in json.dumps(schema), "and the identifier rule it carries"


def test_the_vendored_copy_is_the_canonical_file_byte_for_byte():
    assert VENDORED_APP.is_file()
    assert VENDORED_APP.read_bytes() == CANONICAL_APP.read_bytes()


def test_the_pin_names_the_vendored_copy():
    digest = hashlib.sha256(VENDORED_APP.read_bytes()).hexdigest()
    assert digest == app.SCHEMA_SHA256, "re-vendoring a schema means re-pinning it; a stale pin refuses the new copy"


def test_a_v1_1_0_app_validates_and_a_reserved_role_name_is_refused():
    schema = json.loads(CANONICAL_APP.read_text(encoding="utf-8"))
    good = (FIXTURES / "valid" / "dk-os-v1.1.toml").read_bytes()
    assert app.check(good, schema, None) == [], "an app declaring role_identifiers validates against v1.1.0"

    refused = app.check((FIXTURES / "invalid" / "schema__role-identifier-pg-prefix.toml").read_bytes(), schema, None)
    assert refused, "a role named pg_* is refused — the identifier pattern is live, not decoration"
    assert refused[0][0] == "schema"


# --- the verdict schema, checked against the document the producer actually writes -------------------------------


def _matches(schema: dict, value, path: str = "$") -> list[str]:
    """The keyword subset the verdict schema uses, applied to one document."""
    if "const" in schema and value != schema["const"]:
        return [f"{path}: {value!r} is not {schema['const']!r}"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{path}: {value!r} is not one of {schema['enum']!r}"]
    kinds = schema.get("type")
    if kinds is not None:
        kinds = [kinds] if isinstance(kinds, str) else kinds
        ok = any(
            (k == "object" and isinstance(value, dict))
            or (k == "array" and isinstance(value, list))
            or (k == "string" and isinstance(value, str))
            or (k == "integer" and isinstance(value, int) and not isinstance(value, bool))
            or (k == "number" and isinstance(value, (int, float)) and not isinstance(value, bool))
            or (k == "boolean" and isinstance(value, bool))
            or (k == "null" and value is None)
            for k in kinds
        )
        if not ok:
            return [f"{path}: {type(value).__name__} is not {kinds!r}"]
    if isinstance(value, str) and "pattern" in schema and not re.search(schema["pattern"], value):
        return [f"{path}: {value!r} does not match {schema['pattern']}"]
    problems: list[str] = []
    if isinstance(value, dict):
        for key in schema.get("required") or ():
            if key not in value:
                problems.append(f"{path}: missing {key}")
        properties = schema.get("properties") or {}
        if schema.get("additionalProperties") is False:
            problems += [f"{path}: unexpected {k}" for k in value if k not in properties]
        for key, sub in properties.items():
            if key in value:
                problems += _matches(sub, value[key], f"{path}/{key}")
        if isinstance(schema.get("minProperties"), int) and len(value) < schema["minProperties"]:
            problems.append(f"{path}: {len(value)} properties, at least {schema['minProperties']} required")
    if isinstance(value, list):
        if isinstance(schema.get("minItems"), int) and len(value) < schema["minItems"]:
            problems.append(f"{path}: {len(value)} items, at least {schema['minItems']} required")
        if "items" in schema:
            for i, item in enumerate(value):
                problems += _matches(schema["items"], item, f"{path}/{i}")
    return problems


def test_the_verdict_schema_names_every_field_the_producer_writes():
    schema = json.loads(CANONICAL_VERDICT.read_text(encoding="utf-8"))
    produced = {"schema", "result", "mode", "runs", "tree", "checkset", "stage", "images"}
    assert set((schema.get("properties") or {}).keys()) == produced
    assert set(schema.get("required") or ()) == produced, "a verdict with a hole is not a verdict"
    assert schema.get("additionalProperties") is False


def test_the_document_the_producer_writes_satisfies_the_schema(tmp_path: Path):
    tree, checkset = "a" * 40, "b" * 64
    out = tmp_path / "verdict.json"
    env = {
        **os.environ,
        "DK_SHA": tree,
        "DK_MODE": "full",
        "DK_RUNS": json.dumps([{"workflow": "ci", "run_id": 41, "conclusion": "success"}]),
        "DK_TREE": tree,
        "DK_CHECKSET": checkset,
        "DK_IMAGES": json.dumps({"os-api": f"ghcr.io/data-kinetic/os-api@sha256:{'c' * 64}"}),
    }
    done = subprocess.run(
        ["node", str(PRODUCER), "--write", "--out", str(out)], env=env, capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr
    schema = json.loads(CANONICAL_VERDICT.read_text(encoding="utf-8"))
    document = json.loads(out.read_text(encoding="utf-8"))
    assert _matches(schema, document) == [], "the schema and the producer cannot disagree"
    assert document["stage"] is None, "a null stage is part of the contract, not an absence"
