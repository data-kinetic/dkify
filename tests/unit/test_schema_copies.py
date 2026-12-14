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

import pytest

from dkify import app

HUB = Path(__file__).resolve().parents[5]
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "dkav3-conformance"
CANONICAL_APP = HUB / "schemas" / "dkav3.app.v1.json"
pytestmark = pytest.mark.skipif(
    not CANONICAL_APP.is_file(),
    reason="monorepo-only: requires schemas/dkav3.app.v1.json from the dk monorepo",
)
CANONICAL_VERDICT = HUB / "schemas" / "dkav3.verdict.v1.json"
VENDORED_APP = Path(app.__file__).resolve().parent / "share" / "contracts" / app.SCHEMA_FILE
RELEASED_APP = HUB / ".dk" / "platform" / app.SCHEMA_FILE
RELEASED_INDEX = HUB / ".dk" / "platform" / "platform.json"
PRODUCER = HUB / "tools" / "scripts" / "verdict.mjs"


def test_the_hub_carries_both_canonical_schemas():
    for path in (CANONICAL_APP, CANONICAL_VERDICT):
        assert path.is_file(), f"{path.relative_to(HUB)} is the one source; nothing else may hold a copy"
        json.loads(path.read_text(encoding="utf-8"))


def test_the_app_schema_is_the_version_the_platform_released():
    schema = json.loads(CANONICAL_APP.read_text(encoding="utf-8"))
    assert "role_identifiers" in json.dumps(schema), "v1.1.0 is the version with role_identifiers"
    assert "pg_role" in json.dumps(schema), "and the identifier rule it carries"


def test_every_copy_is_the_canonical_file_byte_for_byte():
    """The canonical file, dkify's packaged copy and the released snapshot `.dk/platform/` commits are one document."""
    canonical = CANONICAL_APP.read_bytes()
    for label, copy in {"packaged": VENDORED_APP, "released": RELEASED_APP}.items():
        assert copy.is_file(), f"the {label} copy is missing"
        assert copy.read_bytes() == canonical, f"the {label} copy is not canonical"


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
        additional = schema.get("additionalProperties")
        if additional is False:
            problems += [f"{path}: unexpected {k}" for k in value if k not in properties]
        elif isinstance(additional, dict):  # `images` types every component's digest here
            for key, item in value.items():
                if key not in properties:
                    problems += _matches(additional, item, f"{path}/{key}")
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
    # The reader's FIELDS, hardcoded: the platform refuses a document that is one field off.
    produced = {
        "schema",
        "commit",
        "tree",
        "checkset",
        "mode",
        "result",
        "posture",
        "posture_set_by",
        "posture_expires",
        "platform",
        "run_id",
        "event",
        "reused_from",
        "producer",
        "runs",
        "images",
    }
    assert set((schema.get("properties") or {}).keys()) == produced
    assert set(schema.get("required") or ()) == produced, "a verdict with a hole is not a verdict"
    assert schema.get("additionalProperties") is False
    properties = schema.get("properties") or {}
    assert "stage" not in properties, "a stage key is refused: it belongs to proof.json"


def _verdict_subject(**overrides) -> dict:
    """The subject the workflow holds: a pin naming the committed `.dk/platform/` snapshot, never an invented one."""
    subject = {
        "commit": "e" * 40,
        "tree": "a" * 40,
        "checkset": "b" * 64,
        "mode": "full",
        "result": "pass",
        "posture": "bau",
        "posture_set_by": None,
        "posture_expires": None,
        "platform": {
            "tag": "platform-v1.1.0",
            # The producer verifies a pin against the committed `.dk/platform/` snapshot, so this subject names the
            # digest of the committed `platform.json` bytes rather than an invented one.
            "sha256": hashlib.sha256(RELEASED_INDEX.read_bytes()).hexdigest(),
            "compat": {"local": {"current": "pass", "next": "skipped"}},
        },
        "run_id": 4321,
        "event": "push",
        "reused_from": None,
        "producer": "github-actions",
        "runs": [{"workflow": "ci.yml", "run_id": 41, "result": "pass", "reason": None}],
        "images": {"os-api": f"ghcr.io/data-kinetic/os-api@sha256:{'c' * 64}"},
    }
    subject.update(overrides)
    return subject


def _produced(tmp_path: Path, subject: dict) -> subprocess.CompletedProcess[str]:
    """Run the producer's `--write` — the command the workflow runs — and hand back what it said."""
    env = {**os.environ, "DK_SUBJECT": json.dumps(subject), "DK_PROJECT_ROOT": str(HUB)}
    return subprocess.run(
        ["node", str(PRODUCER), "--write", "--out", str(tmp_path / "verdict.json")],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_document_the_producer_writes_satisfies_the_schema(tmp_path: Path):
    out = tmp_path / "verdict.json"
    subject = _verdict_subject()
    done = _produced(tmp_path, subject)
    assert done.returncode == 0, done.stderr
    schema = json.loads(CANONICAL_VERDICT.read_text(encoding="utf-8"))
    document = json.loads(out.read_text(encoding="utf-8"))
    assert _matches(schema, document) == [], "the schema and the producer cannot disagree"
    assert set(document) == set(subject) | {"schema"}
    assert document["posture"] == "bau" and document["posture_set_by"] is None
    assert document["event"] == "push" and document["reused_from"] is None
    staged = {**document, "stage": None}
    assert _matches(schema, staged), "a stage key is not a field the schema accepts"
    tag = {**document, "images": {"os-api": "ghcr.io/data-kinetic/os-api:latest"}}
    assert _matches(schema, tag), "a mutable tag is not a digest the schema accepts"
    fused = {**document, "runs": [dict(document["runs"][0], conclusion="success")]}
    assert _matches(schema, fused), "a run carries result and reason, not a conclusion"

    # `$` is "end of line" to Python's `re`, so a bare `$` admits a trailing newline: every pattern carries the
    # whole-input guard (`(?![\s\S])`) that the producer's own check states, and this is where a Python reader shows it.
    for field in ("commit", "tree", "checkset"):
        assert _matches(schema, {**document, field: document[field] + "\n"}), (
            f"a {field} followed by a newline is a different string"
        )
    digest = document["images"]["os-api"]
    assert _matches(schema, {**document, "images": {"os-api": digest + "\n"}}), (
        "an image digest followed by a newline is a different string"
    )


def test_the_producer_refuses_an_impossible_date_the_pattern_cannot_see(tmp_path: Path):
    """A pattern has no calendar, and the schema names no `format` (AJV here has no ajv-formats), so the producer's
    `instant()` is the enforcer."""
    schema = json.loads(CANONICAL_VERDICT.read_text(encoding="utf-8"))
    expires = schema["properties"]["posture_expires"]
    assert "format" not in expires, "an unregistered format stops the API at boot"
    assert re.search(expires["pattern"], "2026-02-30T00:00:00Z"), "the pattern alone admits an impossible date"

    subject = _verdict_subject(
        posture="implementation", posture_set_by="nick", posture_expires="2026-02-30T00:00:00Z"
    )
    done = _produced(tmp_path, subject)

    assert done.returncode == 1, f"an impossible date is not a verdict: {done.stdout}"
    assert 'posture_expires: "2026-02-30T00:00:00Z" is not a real UTC instant' in done.stderr
    assert not (tmp_path / "verdict.json").exists(), "a refused document is never written"


def test_the_producer_refuses_an_unknown_compat_channel(tmp_path: Path):
    """The channel list is the producer's; the schema refuses the same document through `additionalProperties: false`."""
    compat = {"local": {"current": "pass", "next": "pass", "future": "pass"}}
    platform = {
        "tag": "platform-v1.1.0",
        "sha256": hashlib.sha256(RELEASED_INDEX.read_bytes()).hexdigest(),
        "compat": compat,
    }
    done = _produced(tmp_path, _verdict_subject(platform=platform))

    assert done.returncode == 1, f"a channel nothing proves is not a verdict: {done.stdout}"
    assert "platform.compat.local.future: not a channel — current or next" in done.stderr
    assert not (tmp_path / "verdict.json").exists(), "a refused document is never written"

    schema = json.loads(CANONICAL_VERDICT.read_text(encoding="utf-8"))
    channels = schema["properties"]["platform"]["properties"]["compat"]
    assert _matches(channels, compat), "a Python consumer of the schema refuses the same channel"
