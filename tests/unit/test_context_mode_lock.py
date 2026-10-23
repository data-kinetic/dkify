"""The Context Mode pin and lock (feature 004, P-1 and the lock half of P-2; FR-017).

Dependency resolution reused from 017's T025 attempt: `scripts/context_mode/package.json` pins
exactly `context-mode` 1.0.169 and `package-lock.json` fixes every package's integrity, so `npm ci` installs
nothing unverified. Feature 822 changes only the repository-owned wrapper's license metadata;
the original lock is recoverable byte for byte by reverting that single value.
The package itself never enters the repository (T018).

[NOSECRET] the npm integrity below is a public digest, not a credential.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DATA = REPO / "scripts" / "context_mode"

VERSION = "1.0.169"
# The brief's digest (P-1). Changing the pin is its own PR that re-verifies every pinned internal.
INTEGRITY = "sha512-94JIaFuLjF9SO2BsGTrbGtyT44K95+9OC8BdbaL/UT76xOkanJLfUR5CzmNw+GELXZQqH4nBrKg9wjBnSFkVnQ=="
# The lock resolved for 1.0.169 on 2026-10-05 (017 T025): 140 packages; only root license metadata changes in 822.
ORIGINAL_LOCK_SHA256 = "799f1fa1581fb0807295525771760c777b41d8bef971ab9ea2fc253660de1ba0"
LOCK_SHA256 = "6f3f5cc5633735af81b6441748d4694428457abf1e77b6ab869d5a62d2aa1276"
# Only these two run install scripts (P-2): better-sqlite3 is rebuilt on purpose, context-mode's postinstall never runs.
INSTALL_SCRIPTS = {"better-sqlite3", "context-mode"}


def _json(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def test_package_json_pins_exactly_one_version_of_context_mode() -> None:
    manifest = _json("package.json")
    assert manifest["private"] is True
    assert manifest["dependencies"] == {"context-mode": VERSION}
    assert not manifest.get("devDependencies") and not manifest.get("optionalDependencies")
    assert not manifest.get("scripts"), "the pin runs no script of its own"


def test_lock_pins_context_mode_to_the_briefs_integrity() -> None:
    lock = _json("package-lock.json")
    assert lock["lockfileVersion"] == 3
    assert lock["packages"][""]["dependencies"] == _json("package.json")["dependencies"]
    entry = lock["packages"]["node_modules/context-mode"]
    assert entry["version"] == VERSION
    assert entry["integrity"] == INTEGRITY
    assert entry["resolved"] == f"https://registry.npmjs.org/context-mode/-/context-mode-{VERSION}.tgz"


def test_every_locked_package_carries_a_sha512_integrity_from_the_public_registry() -> None:
    """`npm ci` verifies each tarball against its lock entry; an entry without one would install unverified."""
    packages = {k: v for k, v in _json("package-lock.json")["packages"].items() if k}
    assert len(packages) == 140
    for name, entry in packages.items():
        if entry.get("link"):
            continue
        assert entry.get("integrity", "").startswith("sha512-"), name
        assert entry["resolved"].startswith("https://registry.npmjs.org/"), name


def test_only_better_sqlite3_and_context_mode_have_install_scripts() -> None:
    """P-2's bootstrap runs `npm ci --ignore-scripts`, then rebuilds better-sqlite3 alone. A third package
    with an install script would need a decision, not a silent skip."""
    packages = _json("package-lock.json")["packages"]
    found = {k.rsplit("node_modules/", 1)[-1] for k, v in packages.items() if k and v.get("hasInstallScript")}
    assert found == INSTALL_SCRIPTS


def test_the_lock_is_the_pinned_one() -> None:
    assert hashlib.sha256((DATA / "package-lock.json").read_bytes()).hexdigest() == LOCK_SHA256


def test_only_wrapper_license_changed_since_the_original_resolution() -> None:
    raw = (DATA / "package-lock.json").read_bytes()
    original = raw.replace(b'"license": "Apache-2.0"', b'"license": "UNLICENSED"', 1)
    assert hashlib.sha256(original).hexdigest() == ORIGINAL_LOCK_SHA256
