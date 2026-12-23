"""The real CLI selects the schema the pin names (T012, FR-018, SC-004).

Each case runs `python -m dkify app check` in a temp project holding only the files it needs, and asserts the exit
code plus the exact rule and pointer of every finding. The releases are committed fixtures, never the network: the
v1.0.0 asset set (`releases/platform-v1.0.0/`) is the published one, whose `platform.json` is byte-identical to
v1.1.0's (`d48efdaa…`) while its app schema (`192b87b1…`) predates `role_identifiers`.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
ROOT = HERE.parents[5]
CORPUS = HERE.parents[1] / "fixtures" / "dkav3-conformance"
V1_0 = CORPUS / "releases" / "platform-v1.0.0"
HUB_PLATFORM = ROOT / ".dk" / "platform"
SRC = HERE.parents[2] / "src"
SMOKE = ROOT / "tools" / "scripts" / "image-smoke.sh"
SCHEMA_FILE = "dkav3.app.v1.schema.json"

# The released digests, read from each release's own SHA256SUMS; never invented.
PLATFORM_JSON_SHA256 = "d48efdaa3aea75dc922afa2c92a79dd7381b42ace71ee228b3cd2bd8abddb767"  # v1.0.0 and v1.1.0
SCHEMA_V1_0_SHA256 = "192b87b16b77d1f4f880840b67d4df6ea23f62e8066815b44a50e23ed50a6a18"  # platform-v1.0.0
SCHEMA_V1_1_SHA256 = "2c9be4e5957da3e8951ee0f5d18c513618334f911f83126a6cd50ff85b38862b"  # platform-v1.1.0

ROLE_IDENTIFIERS = 'role_identifiers = { runtime = "dkos", owner = "dkos_migrator" }'

_DECLARATION = '''schema = "dkav3.app.v1"
name = "dk-os"
environments = ["stage", "prd"]

[images]
api = "ghcr.io/data-kinetic/dk-os-api"

[kustomize]
path = "k8s/base"

[kustomize.overlays]
stage = "k8s/overlays/staging"
prd = "k8s/overlays/prod"

[verdict]
producer_workflow = ".github/workflows/verdict.yaml"
artifact = "verdict-<sha>"
required_workflows = ["ci.yaml"]

[commands]
boot = "uvicorn app:api"
readiness = { path = "/readyz", port = 8080 }

[[database.needs]]
name = "dkos"
extensions = ["vector"]
<ROLES>

[platform]
tag = "<TAG>"

[platform.sha256]
"platform.json" = "<PLATFORM_JSON>"
"dkav3.app.v1.schema.json" = "<SCHEMA>"
'''


def _declaration(tag: str, *, roles: bool, schema_digest: str) -> str:
    return (_DECLARATION.replace("<ROLES>", ROLE_IDENTIFIERS if roles else "")
            .replace("<TAG>", tag)
            .replace("<PLATFORM_JSON>", PLATFORM_JSON_SHA256)
            .replace("<SCHEMA>", schema_digest))


def _project(tmp_path: Path, app_toml: str, assets: Path | None, *, tag: str, sums: bool = True) -> Path:
    """A temp app repo: `.dk/app.toml` plus, when `assets` is given, the committed release it pins."""
    dk = tmp_path / ".dk"
    dk.mkdir()
    (dk / "app.toml").write_text(app_toml)
    if assets is not None:
        if not assets.is_dir():
            pytest.skip(f"monorepo-only: requires {assets.name} snapshot from the dk monorepo")
        pinned = dk / "platform"
        shutil.copytree(assets, pinned)
        (pinned / "RELEASE").write_text(f"{tag}\n")
        if not sums:
            (pinned / "SHA256SUMS").unlink()
    return tmp_path


def _check(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    """The real CLI, from this checkout's source (not whatever `dkify` is installed), offline."""
    env = {**os.environ, "PYTHONPATH": str(SRC)}
    return subprocess.run([sys.executable, "-m", "dkify", "app", "check", *args], cwd=cwd,
                          capture_output=True, text=True, check=False, env=env)


def _result(done: subprocess.CompletedProcess) -> dict:
    """The `--json` result event: the findings the CLI reported, not a re-derived copy."""
    lines = [line for line in done.stdout.splitlines() if line.startswith("{")]
    return json.loads(next(line for line in reversed(lines) if '"event": "result"' in line))


def test_the_v1_0_0_fixture_is_the_released_bytes():
    """The old-pin cases run on the published asset, not a plant: its platform.json is v1.1.0's byte for byte, and
    each asset is what the fixture's own SHA256SUMS says."""
    asset = (V1_0 / "platform.json").read_bytes()
    assert hashlib.sha256(asset).hexdigest() == PLATFORM_JSON_SHA256
    if (HUB_PLATFORM / "platform.json").is_file():
        assert asset == (HUB_PLATFORM / "platform.json").read_bytes(), "the platform schema did not change at v1.1.0"
    sums = dict(reversed(line.split()) for line in (V1_0 / "SHA256SUMS").read_text().splitlines() if line.strip())
    assert sums == {"platform.json": PLATFORM_JSON_SHA256, SCHEMA_FILE: SCHEMA_V1_0_SHA256}
    for name, digest in sums.items():
        assert hashlib.sha256((V1_0 / name).read_bytes()).hexdigest() == digest, f"{name} is not its digest"


@pytest.mark.skipif(not (ROOT / ".dk" / "app.toml").is_file(),
                    reason="monorepo-only: requires .dk/app.toml from the dk monorepo")
def test_the_hub_checks_its_own_real_pin():
    """Case a: `.dk/app.toml` against the committed v1.1.0 snapshot: exit 0, no findings, and no deferral."""
    done = _check(ROOT)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "app check: valid" in done.stdout, done.stdout
    assert "pin-published not checked" not in done.stdout, "the committed release must be checked, not deferred"
    result = _result(_check(ROOT, "--json"))
    assert result["findings"] == []
    assert Path(result["schema"]) == HUB_PLATFORM / SCHEMA_FILE, "the pinned release's own schema is what is applied"


def test_an_older_pin_refuses_a_field_that_release_did_not_publish(tmp_path):
    """Case b: a platform-v1.0.0 pin selects the v1.0.0 schema, which has no `role_identifiers`."""
    project = _project(tmp_path, _declaration("platform-v1.0.0", roles=True, schema_digest=SCHEMA_V1_0_SHA256),
                       V1_0, tag="platform-v1.0.0")
    done = _check(project)
    assert done.returncode == 1, done.stdout + done.stderr
    assert _result(_check(project, "--json"))["findings"] == [
        {"rule": "schema", "pointer": "/database/needs/0/role_identifiers", "message": "is not allowed here"}]


def test_the_same_declaration_without_the_field_passes_under_the_old_pin(tmp_path):
    """Case b: the old release accepts a declaration that does not use the new field; the version gate is the pin."""
    project = _project(tmp_path, _declaration("platform-v1.0.0", roles=False, schema_digest=SCHEMA_V1_0_SHA256),
                       V1_0, tag="platform-v1.0.0")
    done = _check(project)
    assert done.returncode == 0, done.stdout + done.stderr
    assert _result(_check(project, "--json"))["findings"] == []


@pytest.mark.parametrize("roles", [True, False], ids=["with-role-identifiers", "without-role-identifiers"])
def test_a_v1_1_0_pin_accepts_both_shapes(tmp_path, roles):
    """Case c: the bump is additive; both declarations validate against the v1.1.0 snapshot."""
    project = _project(tmp_path, _declaration("platform-v1.1.0", roles=roles, schema_digest=SCHEMA_V1_1_SHA256),
                       HUB_PLATFORM, tag="platform-v1.1.0")
    done = _check(project)
    assert done.returncode == 0, done.stdout + done.stderr
    assert _result(_check(project, "--json"))["findings"] == []


def test_without_a_committed_release_the_pin_gate_refuses_and_plain_check_says_so(tmp_path):
    """Case d: nothing committed. `--only pin` exits 2 (never passes); plain `app check` validates the declaration
    and reports that the pin could not be checked."""
    project = _project(tmp_path, _declaration("platform-v1.1.0", roles=False, schema_digest=SCHEMA_V1_1_SHA256),
                       None, tag="platform-v1.1.0")
    gate = _check(project, "--only", "pin")
    assert gate.returncode == 2, gate.stdout + gate.stderr
    assert "no release to check the pin against" in gate.stdout + gate.stderr, gate.stdout + gate.stderr
    done = _check(project)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "app check: valid" in done.stdout, done.stdout
    assert "pin-published not checked" in done.stdout, done.stdout


def _corrupt_platform_json(project: Path) -> None:
    asset = project / ".dk" / "platform" / "platform.json"
    corrupted = bytearray(asset.read_bytes())
    corrupted[len(corrupted) // 2] ^= 0x01
    asset.write_bytes(corrupted)


def test_a_committed_asset_that_is_not_its_sha256sum_fails_the_pin(tmp_path):
    """Case e: one flipped byte in the copied platform.json. The committed index is no longer trusted, so there is no
    published release behind the pin: exactly one `pin-published` finding, exit 1."""
    project = _project(tmp_path, _declaration("platform-v1.1.0", roles=False, schema_digest=SCHEMA_V1_1_SHA256),
                       HUB_PLATFORM, tag="platform-v1.1.0")
    _corrupt_platform_json(project)
    done = _check(project)
    assert done.returncode == 1, done.stdout + done.stderr
    assert [f["rule"] for f in _result(_check(project, "--json"))["findings"]] == ["pin-published"]


def test_a_committed_asset_that_is_not_its_sha256sum_is_named_in_the_finding(tmp_path):
    """Case e: the finding must name the asset that does not match, not the tag it cannot vouch for."""
    project = _project(tmp_path, _declaration("platform-v1.1.0", roles=False, schema_digest=SCHEMA_V1_1_SHA256),
                       HUB_PLATFORM, tag="platform-v1.1.0")
    _corrupt_platform_json(project)
    done = _check(project)
    assert done.returncode == 1, done.stdout + done.stderr
    assert _result(_check(project, "--json"))["findings"] == [
        {"rule": "pin-published", "pointer": "/platform/sha256/platform.json",
         "message": "does not match platform-v1.1.0 SHA256SUMS"}]


@pytest.mark.parametrize("missing", ["SHA256SUMS", "RELEASE"])
def test_a_half_committed_snapshot_fails_closed(tmp_path, missing):
    """Case f: one of RELEASE/SHA256SUMS absent is a half-committed snapshot, never "nothing committed": plain
    `app check` and `--only pin` both report the missing file as a `pin-published` finding and exit 1."""
    project = _project(tmp_path, _declaration("platform-v1.1.0", roles=False, schema_digest=SCHEMA_V1_1_SHA256),
                       HUB_PLATFORM, tag="platform-v1.1.0", sums=missing != "SHA256SUMS")
    if missing == "RELEASE":
        (project / ".dk" / "platform" / "RELEASE").unlink()
    expected = {"rule": "pin-published", "pointer": "/platform",
                "message": f"no .dk/platform/{missing}: the committed release is incomplete"}
    for args in ((), ("--only", "pin")):
        done = _check(project, *args)
        assert done.returncode == 1, done.stdout + done.stderr
        assert missing in done.stdout, done.stdout
        assert _result(_check(project, "--json", *args))["findings"] == [expected]


def test_a_declared_digest_that_is_not_the_released_one_fails_at_that_asset(tmp_path):
    """Case g: the committed schema bytes are right, but `app.toml` names a digest the release never published."""
    project = _project(tmp_path, _declaration("platform-v1.1.0", roles=False, schema_digest="0" * 64),
                       HUB_PLATFORM, tag="platform-v1.1.0")
    assert hashlib.sha256((project / ".dk" / "platform" / SCHEMA_FILE).read_bytes()).hexdigest() == SCHEMA_V1_1_SHA256
    done = _check(project)
    assert done.returncode == 1, done.stdout + done.stderr
    assert _result(_check(project, "--json"))["findings"] == [
        {"rule": "pin-published", "pointer": "/platform/sha256/dkav3.app.v1.schema.json",
         "message": "does not match platform-v1.1.0 SHA256SUMS"}]


def test_a_malformed_digest_is_a_schema_finding_the_pin_filter_drops(tmp_path):
    """Case h: `[platform].sha256["platform.json"]` is not 64 hex. `app check` stops at the schema stage with that
    one finding and exits 1; `--only pin` alone filters it away and exits 0 — the fail-open the smoke closes by
    running the unfiltered check before it. So the smoke's pin step must invoke both, and dropping either guard must
    fail this case."""
    project = _project(tmp_path,
                       _declaration("platform-v1.1.0", roles=False, schema_digest=SCHEMA_V1_1_SHA256)
                       .replace(f'"platform.json" = "{PLATFORM_JSON_SHA256}"', '"platform.json" = "not-a-digest"'),
                       HUB_PLATFORM, tag="platform-v1.1.0")
    done = _check(project)
    assert done.returncode == 1, done.stdout + done.stderr
    assert _result(_check(project, "--json"))["findings"] == [
        {"rule": "schema", "pointer": "/platform/sha256/platform.json", "message": "does not match the allowed form"}]

    filtered = _check(project, "--only", "pin")
    assert filtered.returncode == 0, filtered.stdout + filtered.stderr
    assert _result(_check(project, "--json", "--only", "pin"))["findings"] == [], \
        "--only pin discards the schema finding: this is exactly what the smoke's first run must catch"

    text = SMOKE.read_text()
    pin_step = text[text.index('step "verify the declaration'):text.index("# --- preflight")]
    invocations = [line for line in pin_step.splitlines() if "uv run --frozen dkify app check" in line]
    assert any("--only" not in line for line in invocations), \
        f"the pin step runs no unfiltered `dkify app check`:\n{pin_step}"
    assert any("--only pin" in line for line in invocations), \
        f"the pin step runs no `dkify app check --only pin`:\n{pin_step}"
