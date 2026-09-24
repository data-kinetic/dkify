"""`dkify doctor` against typed config — the check that was missing on 2026-09-19.

On that day a command rename broke `/dk-auto` in a real project and **both**
`dkify check` and `dkify doctor` passed clean. `doctor` knows how to audit a
launcher's uv receipts and a pack's vendored runtime, but it has never once
asked whether a value inside a `.dk` config file means anything — because
nothing declares what a value *is*, so nothing can check one.

009-config-state-authority fixes that by giving every field in every `.dk`
config file a declared type (FR-001/FR-002) and generating a doctor check from
the registry (FR-007). These tests are the reproduction half of that: they
describe the report `doctor` owes and, today, does not make.

REPRODUCTION, NOT REGRESSION. Every test here is expected to FAIL until Phase 3
(T032/T034) lands the registry-generated check. They carry `strict=True` so the
day the check starts working the suite goes red until the marker is removed —
the fix cannot land silently, and the marker cannot outlive the defect. Use
`pytest --runxfail tests/test_doctor_config.py` to see the real assertions.
"""

import subprocess
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.doctor import collect
from tests.fixtures import overlay

runner = CliRunner()

#: The finding code 009 reserves for "a typed config field does not resolve".
#: It sits in the DK001–DK005 portability-and-manifest block because a `.dk`
#: file that names something the installed dkify does not have is the same class
#: of defect as a manifest that has drifted: the project and the tool disagree
#: about what is installed.
DK_CONFIG = "DK006"


@pytest.fixture(autouse=True)
def _isolate_uv_tool_receipts(tmp_path, monkeypatch):
    """DK047 reads real uv receipts from `$HOME`; point it somewhere empty.

    Same guard `tests/test_doctor.py` uses — without it these tests report the
    developer's own tool installs as findings.
    """
    monkeypatch.setenv("UV_TOOL_DIR", str(tmp_path / "uv-tools"))


@pytest.fixture
def project(tmp_path, monkeypatch):
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(
        app, ["init", "demo", "--ai", "claude", "--no-git", "--profile", "full"]
    )
    assert result.exit_code == 0, result.output
    return tmp_path


def _findings(root: Path, code: str):
    return [f for f in collect(root) if f.code == code]


def _set_first_phase_command(root: Path, value: str) -> None:
    path = root / ".dk" / "pipelines" / "auto.yaml"
    data = yaml.safe_load(path.read_text())
    data["phases"][0]["command"] = value
    path.write_text(yaml.dump(data, default_flow_style=False, sort_keys=False))


@pytest.mark.xfail(
    strict=True,
    reason="009 T003: no registry, so no typed-field check; Phase 3 T032 adds it",
)
def test_doctor_reports_an_unresolvable_command_id(project):
    """A misspelled command is not a degraded pipeline — it is a dead one.

    `dk-speciffy` is well-formed enough to survive `normalize_command()` and
    absent from every catalog. Today `load_pipeline` accepts it, the phase is
    dispatched to an agent that has no such command, and `doctor` says nothing
    at all. FR-007 and spec US-1 require the finding *and* a remedy.
    """
    _set_first_phase_command(project, "dk-speciffy")

    found = _findings(project, DK_CONFIG)
    assert found, f"{DK_CONFIG} not raised for an unresolvable command id"
    finding = found[0]
    assert finding.level == "error"
    # The report has to be actionable without grepping sixteen files: name the
    # file that is wrong, the value that is wrong, and the nearest real command.
    assert ".dk/pipelines/auto.yaml" in finding.detail
    assert "dk-speciffy" in finding.detail
    assert "dk-specify" in finding.detail
    assert finding.remedy


@pytest.mark.xfail(
    strict=True,
    reason="009 T003: no registry, so no typed-field check; Phase 3 T032 adds it",
)
def test_doctor_does_not_report_zero_to_fix_for_a_broken_pipeline(project):
    """The exact symptom of 2026-09-19, asserted against the user-visible output.

    The previous test pins the structured finding; this one pins what a human
    actually sees, because "0 to fix" printed over a project whose pipeline
    cannot run is the whole reason this feature exists.
    """
    _set_first_phase_command(project, "dk-speciffy")

    result = runner.invoke(app, ["doctor"])
    assert "0 to fix" not in result.output
    assert result.exit_code == 1


@pytest.mark.xfail(
    strict=True,
    reason="009 T003: no registry, so no typed-field check; Phase 3 T032 adds it",
)
def test_doctor_reports_a_legacy_dotted_command_id(project):
    """A dotted value resolves, so it is a warning — but it is never silence.

    Spec US-1 splits the two cases deliberately: an unresolvable id is an error
    that stops the run, a legacy dotted id is normalized and *reported*, naming
    the file and the new spelling, so the project can be migrated before the
    compatibility path is retired (FR-006).
    """
    overlay("dotted_auto", project)

    found = _findings(project, DK_CONFIG)
    assert found, f"{DK_CONFIG} not raised for a legacy dotted command id"
    finding = found[0]
    assert finding.level == "warn"
    assert ".dk/pipelines/auto.yaml" in finding.detail
    assert "dk.specify" in finding.detail
    assert "dk-specify" in finding.detail
    assert finding.remedy
