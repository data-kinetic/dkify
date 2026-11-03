"""The hub is an app of its own platform (FR-008).

`.dk/app.toml` at the hub root, validated by the same function `dkify app check` runs — and by the command itself, so the
declaration is not merely well-formed, it passes the surface a person uses. Two things this cannot check offline: the
pin's digests against a published release index (none is committed) and the registry (no network in a gate). The file
says so where it pins.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tomllib
from pathlib import Path

from dkify import app

HUB = Path(__file__).resolve().parents[5]
APP_TOML = HUB / ".dk" / "app.toml"
CANONICAL = HUB / "schemas" / "dkav3.app.v1.json"


def test_the_hub_declares_itself_and_validates():
    assert APP_TOML.is_file(), ".dk/app.toml is the hub's own declaration; nothing else may stand in for it"
    findings = app.check(APP_TOML.read_bytes(), json.loads(CANONICAL.read_text(encoding="utf-8")), None)
    assert findings == [], findings


def test_the_declaration_names_what_this_repo_actually_builds_and_runs():
    doc = tomllib.loads(APP_TOML.read_text(encoding="utf-8"))
    assert doc["schema"] == "dkav3.app.v1"
    assert doc["name"] == "dk"
    assert doc["images"] == {"os-api": "ghcr.io/data-kinetic/os-api"}, "the image the publish job pushes"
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


def test_the_fixture_release_index_is_a_stub_so_the_hub_pins_what_it_holds():
    """`app check --releases tests/fixtures/.../releases.json` reports one mismatch on that file's schema digest, and this
    is why: the index's SHA256SUMS hashes planted bytes, not the released schema. Writing its digest into `.dk/app.toml`
    would claim a file nobody has seen; the hub pins the schema it holds, and a real index will judge it."""
    index = json.loads(
        (Path(__file__).resolve().parents[1] / "fixtures" / "dkav3-conformance" / "releases.json").read_text(encoding="utf-8")
    )
    sums = next(r for r in index["releases"] if r["tag_name"] == "platform-v1.1.0")["assets"]["SHA256SUMS"]
    planted = sums.split()[0]
    assert hashlib.sha256(b'{"title":"planted platform-v1.1.0"}\n').hexdigest() == planted
    vendored = hashlib.sha256((Path(app.__file__).resolve().parent / "share" / "contracts" / app.SCHEMA_FILE).read_bytes())
    assert vendored.hexdigest() != planted, "the vendored schema is the real one, not the stub the index hashes"
