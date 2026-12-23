"""check --trace (FR-027): defined vs mentioned ids, ranges, DOC/MANUAL exemptions, exit codes."""

from __future__ import annotations

import argparse
from pathlib import Path

import pytest

from dkify import check

SPEC = """# Spec
- **FR-001**: one
- **FR-002**: two
- **FR-003**: three
- **FR-004**: four [DOC: docs/four.md]
- **FR-005**: five [DOC: docs/missing.md]
- **FR-006**: six
  [MANUAL: checked by hand on 2026-10-18]
- **SC-001**: success
Mentions FR-099 only in prose.
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("DKIFY_NO_EVENTS", "1")
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".dk" / "specs" / "001-demo").mkdir(parents=True)
    (tmp_path / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    (tmp_path / ".dk" / "specs" / "001-demo" / "spec.md").write_text(SPEC)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "four.md").write_text("x")
    (tmp_path / "tests").mkdir()
    return tmp_path


def _cite(project: Path, text: str, name: str = "test_a.py") -> None:
    (project / "tests" / name).write_text(text)


def test_defined_ids_only_and_all_range_forms(project):
    _cite(project, '"""FR-001–FR-002"""\n# FR-003..FR-003\n# SC-001 FR-099\n')
    out = check.trace(project, "demo")
    assert out["requirements"] == 7 and "FR-099" not in out["covered"]
    assert out["covered"] == ["FR-001", "FR-002", "FR-003", "SC-001"]
    _cite(project, "# FR-001-FR-003\n")
    assert check.trace(project, "001")["covered"] == ["FR-001", "FR-002", "FR-003"]
    from dkify import features

    features.set_active(project, "001-demo")  # no --feature: the active one
    _cite(project, "# FR-001..FR-003 and SC-001..FR-002\n")  # a range never crosses prefixes
    assert check.trace(project)["covered"] == ["FR-001", "FR-002", "FR-003", "SC-001"]


def test_doc_manual_exemptions_and_missing_doc(project):
    out = check.trace(project, "demo")
    assert out["exempt"]["FR-004"] == "DOC: docs/four.md"
    assert out["exempt"]["FR-006"].startswith("MANUAL: checked by hand")
    assert out["uncovered"] == ["FR-001", "FR-002", "FR-003", "FR-005", "SC-001"]


def test_exit_codes(project, capsys):
    args = argparse.Namespace(trace=True, feature="demo", format="text")
    assert check.cmd_check(args) == 1
    assert "UNCOVERED  FR-005  [DOC: docs/missing.md] does not exist" in capsys.readouterr().out
    _cite(project, "# FR-001..FR-003 SC-001 FR-005\n")
    assert check.cmd_check(args) == 0
    args.feature = "nope"
    assert check.cmd_check(args) == 2
