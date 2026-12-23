"""`dkav3.app.v1` is one contract: one file, two copies, and a version gate that is the pin (FR-007, FR-009, SC-003, SC-004).

The documents below are built here rather than borrowed from the corpus, so this file states the contract itself: what a
v1.1.0 declaration may say, what a v1.0.0 schema refuses, and the additive fact FR-009 has to mean — an optional field
never refuses a document that does not use it.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from dkify import app

HUB = Path(__file__).resolve().parents[5]
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "dkav3-conformance"
CANONICAL = HUB / "schemas" / "dkav3.app.v1.json"
VENDORED = Path(app.__file__).resolve().parent / "share" / "contracts" / app.SCHEMA_FILE
V1_1_0_ASSET = FIXTURES / "releases" / "platform-v1.1.0" / app.SCHEMA_FILE
V1_0_0_ASSET = FIXTURES / "releases" / "platform-v1.0.0" / app.SCHEMA_FILE
V1_0_0_SHA = "192b87b16b77d1f4f880840b67d4df6ea23f62e8066815b44a50e23ed50a6a18"

ROLES = 'role_identifiers = { runtime = "probe", owner = "probe_migrator" }'
PLATFORM_JSON_SHA = "35685fed25c5dff3012f8238261bc3dcafa94b3423168352394d58ce44b0004a"
SCHEMA_SHA = "2c9be4e5957da3e8951ee0f5d18c513618334f911f83126a6cd50ff85b38862b"


def declaration(tag: str, roles: str = "") -> bytes:
    """A complete app.toml, minimal for the schema, with the role declaration and the pin as the two variables."""
    return f"""\
schema = "dkav3.app.v1"
name = "probe"
environments = ["stage"]

[images]
api = "ghcr.io/data-kinetic/probe-api"

[kustomize]
path = "k8s/base"

[kustomize.overlays]
stage = "k8s/overlays/stage"

[verdict]
producer_workflow = ".github/workflows/verdict.yml"
artifact = "verdict-<sha>"
required_workflows = ["ci.yml"]

[commands]
boot = "node dist/main.js"
readiness = {{ path = "/v1/health/ready", port = 8080 }}

[[database.needs]]
name = "probe"
{roles}

[platform]
tag = "{tag}"

[platform.sha256]
"platform.json" = "{PLATFORM_JSON_SHA}"
"dkav3.app.v1.schema.json" = "{SCHEMA_SHA}"
""".encode()


def schema_of(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _v1_1_0_schema() -> Path:
    return CANONICAL if CANONICAL.is_file() else VENDORED


def test_one_file_is_three_copies_and_they_are_the_same_bytes():
    assert VENDORED.read_bytes() == V1_1_0_ASSET.read_bytes(), "dkify's packaged copy and the v1.1.0 corpus asset"
    if CANONICAL.is_file():
        assert CANONICAL.read_bytes() == VENDORED.read_bytes(), "the canonical file and dkify's packaged copy"


def test_a_v1_1_0_declaration_with_role_identifiers_validates():
    assert app.check(declaration("platform-v1.1.0", ROLES), schema_of(_v1_1_0_schema()), None) == []


def test_the_same_declaration_pinned_to_a_v1_0_0_release_is_refused():
    refused = app.check(declaration("platform-v1.0.0", ROLES), schema_of(V1_0_0_ASSET), None)
    assert refused == [("schema", "/database/needs/0/role_identifiers", "is not allowed here")]


def test_the_bump_is_additive_so_a_declaration_without_the_field_validates_under_both():
    plain = declaration("platform-v1.1.0")
    assert app.check(plain, schema_of(_v1_1_0_schema()), None) == []
    assert app.check(plain.replace(b"platform-v1.1.0", b"platform-v1.0.0"), schema_of(V1_0_0_ASSET), None) == []


def test_the_v1_0_0_asset_is_the_one_the_licensing_record_pins():
    assert hashlib.sha256(V1_0_0_ASSET.read_bytes()).hexdigest() == V1_0_0_SHA
