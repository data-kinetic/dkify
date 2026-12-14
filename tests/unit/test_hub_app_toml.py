"""The hub is an app of its own platform (FR-008, FR-017).

`.dk/app.toml` at the hub root, validated by the same function `dkify app check` runs — and by the command itself, so the
declaration is not merely well-formed, it passes the surface a person uses. The pin is the released bytes: the digests
in `.dk/app.toml` equal the committed `.dk/platform/SHA256SUMS`, which hashes the committed assets, so `app check`
verifies them offline. The registry is the one thing no gate can reach.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from dkify import app

HUB = Path(__file__).resolve().parents[5]
APP_TOML = HUB / ".dk" / "app.toml"
PLATFORM = HUB / ".dk" / "platform"
CANONICAL = HUB / "schemas" / "dkav3.app.v1.json"
pytestmark = pytest.mark.skipif(
    not APP_TOML.is_file(),
    reason="monorepo-only: requires .dk/app.toml from the dk monorepo",
)


def test_the_hub_declares_itself_and_validates():
    assert APP_TOML.is_file(), ".dk/app.toml is the hub's own declaration; nothing else may stand in for it"
    findings = app.check(APP_TOML.read_bytes(), json.loads(CANONICAL.read_text(encoding="utf-8")), None)
    assert findings == [], findings


def test_the_declaration_names_what_this_repo_actually_builds_and_runs():
    doc = tomllib.loads(APP_TOML.read_text(encoding="utf-8"))
    assert doc["schema"] == "dkav3.app.v1"
    assert doc["name"] == "dk"
    assert doc["images"] == {
        "os-api": "ghcr.io/data-kinetic/os-api",
        "os-app": "ghcr.io/data-kinetic/os-app",
    }, "the images the publish and app-image jobs push"
    assert doc["verdict"]["producer_workflow"] == ".github/workflows/publish.yml", "the workflow T003 guards"
    assert doc["verdict"]["artifact"] == "verdict-<sha>"
    assert doc["commands"]["boot"] == "node dist/main.js", "the Dockerfile's CMD"
    assert doc["commands"]["readiness"] == {"path": "/v1/health/ready", "port": 8080}
    assert doc["platform"]["tag"] == "platform-v1.1.0", "the version dkify now vendors"


def test_every_kustomize_path_it_names_exists():
    doc = tomllib.loads(APP_TOML.read_text(encoding="utf-8"))
    paths = [doc["kustomize"]["path"], *doc["kustomize"]["overlays"].values()]
    for rel in paths:
        kustomization = HUB / rel / "kustomization.yaml"
        assert kustomization.is_file(), f"{rel}/kustomization.yaml is declared but absent: a dangling declaration"
    for env in doc["environments"]:
        assert env in doc["kustomize"]["overlays"], f"{env} has no overlay"


def test_the_command_a_person_runs_agrees():
    done = subprocess.run(
        [sys.executable, "-m", "dkify", "app", "check"], cwd=HUB, capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "app check: valid" in done.stdout, done.stdout
    assert "finding" not in done.stdout, done.stdout
    assert "not checked" not in done.stdout, "the pin is checked against the committed release, not deferred"


def _check(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "dkify", "app", "check", *args], cwd=cwd, capture_output=True, text=True, check=False
    )


def _sums() -> dict[str, str]:
    """The committed release's own manifest: `digest  name` per line."""
    lines = PLATFORM.joinpath("SHA256SUMS").read_text().splitlines()
    return dict(reversed(line.split()) for line in lines if line.strip())


def _copy_declaration(target: Path, with_platform: bool = True) -> None:
    (target / ".dk").mkdir()
    shutil.copy2(APP_TOML, target / ".dk" / "app.toml")
    if with_platform:
        shutil.copytree(PLATFORM, target / ".dk" / "platform")


def test_the_declared_digests_are_the_released_bytes_this_repo_commits():
    """The pin names what the release published, not what a fixture planted: `.dk/app.toml`'s digests are the
    `SHA256SUMS` entries, and each committed asset hashes to its entry."""
    doc = tomllib.loads(APP_TOML.read_text(encoding="utf-8"))
    pin = doc["platform"]
    assert pin["tag"] == PLATFORM.joinpath("RELEASE").read_text().strip(), "the pin follows the committed release"
    sums = _sums()
    assert set(pin["sha256"]) == set(app.COVERED), "the two assets a release's SHA256SUMS covers"
    assert pin["sha256"] == sums, "a declared digest that is not the release's is a claim no one verified"
    for name, digest in pin["sha256"].items():
        assert hashlib.sha256(PLATFORM.joinpath(name).read_bytes()).hexdigest() == digest, f"{name} is not its digest"


def test_without_the_committed_release_the_pin_cannot_be_checked(tmp_path):
    _copy_declaration(tmp_path, with_platform=False)
    done = _check(tmp_path, "--only", "pin")
    assert done.returncode == 2, done.stdout + done.stderr
    assert "no release to check the pin against" in done.stdout + done.stderr, done.stdout + done.stderr


def test_a_byte_that_is_not_the_released_platform_json_is_a_pin_finding(tmp_path):
    _copy_declaration(tmp_path)
    asset = tmp_path / ".dk" / "platform" / "platform.json"
    corrupted = bytearray(asset.read_bytes())
    corrupted[len(corrupted) // 2] ^= 0x01
    asset.write_bytes(corrupted)
    done = _check(tmp_path)
    assert done.returncode == 1, done.stdout + done.stderr
    assert "pin-published" in done.stdout, done.stdout
    assert "app check: 1 finding(s)" in done.stdout, done.stdout
