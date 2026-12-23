"""#747: a citation may name its feature (`005 FR-015`), and a plugin gate's environment is passed in, never set in
`os.environ` — two concurrent verifies shared one `DK_CHANGED_FILES`."""

from __future__ import annotations

import inspect
import os
import subprocess
from pathlib import Path

SPEC = """# Feature {name}

## Requirements

**FR-001** the first requirement
"""


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def project(tmp_path: Path, citation: str) -> Path:
    root = tmp_path / "p"
    for name in ("005-log-contract", "006-other"):
        (root / ".dk" / "specs" / name).mkdir(parents=True)
        (root / ".dk" / "specs" / name / "spec.md").write_text(SPEC.format(name=name))
    (root / "tests").mkdir()
    (root / "tests" / "test_one.py").write_text(f"def test_one():\n    # {citation}\n    assert True\n")
    git(root, "init", "-q", "-b", "main")
    return root


def test_a_qualified_citation_covers_only_its_own_feature(tmp_path: Path) -> None:
    from dkify import check

    root = project(tmp_path, "005 FR-001")
    assert check.trace(root, "005-log-contract")["covered"] == ["FR-001"]
    assert check.trace(root, "006-other")["uncovered"] == ["FR-001"]  # the bare id belongs to 005 here


def test_a_bare_citation_still_covers_when_nothing_claims_it(tmp_path: Path) -> None:
    from dkify import check

    root = project(tmp_path, "FR-001")
    assert check.trace(root, "005-log-contract")["covered"] == ["FR-001"]
    assert check.trace(root, "006-other")["covered"] == ["FR-001"]


def test_a_plugin_gate_gets_its_environment_passed_in(tmp_path: Path, monkeypatch) -> None:
    from dkify import install

    assert "env" in inspect.signature(install.plugin_exec).parameters
    monkeypatch.delenv("DK_CHANGED_FILES", raising=False)
    assert install.plugin_exec(tmp_path, "jev", ["gate"], env={"DK_CHANGED_FILES": "/run/changed.json"}) == 2  # not installed: a bare refusal
    assert "DK_CHANGED_FILES" not in os.environ
