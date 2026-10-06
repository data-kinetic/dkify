"""The Elastic-2.0 package is never in this repository or the wheel (feature 002, P-12, FR-024; R3 = B).

Only the pin and the lock are committed (`scripts/context_mode/package.json`, `package-lock.json`). The
runtime is installed into dkify's home by `scripts/context_mode bootstrap`, never into the checkout. The
boundary is enforced here by mechanism, not by promise.
"""

from __future__ import annotations

import re
import subprocess
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
FORBIDDEN = re.compile(r"(^|/)node_modules/context-mode(/|$)|(^|/)context-mode-[^/]*\.tgz$")


def package_paths(root: Path) -> list[str]:
    """Every tracked or untracked (not ignored) path under `root` that is the ELv2 package or its tarball."""
    out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                         cwd=root, capture_output=True, check=True, timeout=60).stdout.decode()
    return sorted(p for p in out.split("\0") if p and FORBIDDEN.search(p))


def test_the_repository_holds_no_context_mode_package() -> None:
    assert package_paths(REPO) == []


@pytest.mark.parametrize("planted", [
    "scripts/context_mode/node_modules/context-mode/server.bundle.mjs",
    "node_modules/context-mode/package.json",
    "context-mode-1.0.169.tgz",
    "scripts/context_mode/context-mode-1.0.169.tgz",
])
def test_a_planted_package_path_is_caught(tmp_path: Path, planted: str) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    target = tmp_path / planted
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("x")
    assert package_paths(tmp_path) == [planted]


def test_the_pin_files_are_not_mistaken_for_the_package(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for rel in ("scripts/context_mode/package.json", "scripts/context_mode/package-lock.json",
                "docs/context-mode.md", "node_modules/context-modes/x.js"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("x")
    assert package_paths(tmp_path) == []


def test_the_wheel_ships_only_src_dkify() -> None:
    """scripts/ (the pin, the opt-in tooling) is repo-only: the wheel target packages src/dkify alone and adds
    nothing from outside it."""
    wheel = tomllib.loads((REPO / "pyproject.toml").read_text())["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert wheel["packages"] == ["src/dkify"]
    assert not wheel.get("force-include") and not wheel.get("include") and not wheel.get("sources")
    assert not [p for p in (REPO / "src" / "dkify").rglob("*") if FORBIDDEN.search(p.relative_to(REPO).as_posix())]
