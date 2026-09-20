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

REPRODUCTION THEN REGRESSION. These arrived in Phase 0 carrying
`xfail(strict=True)` and failing on a `doctor` that printed `0 to fix` over a
project whose pipeline could not run. Phase 3 (T032) generated the check from
the registry, they started passing, the strict markers turned that into a red
suite, and the markers came off here (T034). That sequence is the evidence the
check does what it was cut for.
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


# ---------- DK007: a configured agent's provider credential (T035) ----------

DK_CREDENTIAL = "DK007"


@pytest.fixture
def goose_project(tmp_path, monkeypatch):
    """A goose project. Every shipped goose alias resolves to openrouter."""
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(
        app, ["init", "demo", "--ai", "goose", "--no-git", "--profile", "full"]
    )
    assert result.exit_code == 0, result.output
    return tmp_path


def test_a_missing_provider_credential_is_reported_for_a_configured_agent(
    goose_project, monkeypatch
):
    """The gap T035 names, and why it became load-bearing.

    `agents/goose.py` resolves an alias to a provider/model pair and never asks
    whether that provider's credential exists. Harmless while the shipped
    default was `anthropic`, which authenticates through the agent's own CLI —
    not harmless once it became `openrouter`, in a project where the distributor
    may be off and DK033 therefore silent.
    """
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    found = _findings(goose_project, DK_CREDENTIAL)
    assert found, f"{DK_CREDENTIAL} not raised for a goose project with no OPENROUTER_API_KEY"
    finding = found[0]
    assert finding.level == "warn"
    assert "OPENROUTER_API_KEY" in finding.title
    # Names which aliases need it, so the reader can tell whether they care.
    assert "[goose]" in finding.detail
    assert finding.remedy


def test_a_present_credential_is_not_reported(goose_project, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "set-for-this-test")
    assert not _findings(goose_project, DK_CREDENTIAL)


def test_a_credential_in_env_local_counts_as_set(goose_project, monkeypatch):
    """`doctor` and `check` disagreeing about whether a variable is set is a bug
    report about the tools, not about the project."""
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    (goose_project / ".env.local").write_text("OPENROUTER_API_KEY=from-env-local\n")
    assert not _findings(goose_project, DK_CREDENTIAL)


def test_another_agents_provider_is_not_reported(project, monkeypatch):
    """A claude-only project is not told about goose's credential.

    `models.yaml` carries a row for seven agents. Reporting all of them would
    make this a check people learn to scroll past, which is a check that has
    stopped working.
    """
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    assert not _findings(project, DK_CREDENTIAL)
