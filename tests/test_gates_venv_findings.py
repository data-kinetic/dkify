"""`pipeline.gates.venv_findings` — fix round 1 on Task 6's `dkify check` FAIL.

The bug this replaces: `check.py` decided FAIL by substring-matching preflight's prose
("resolves its tool through .dk/.venv"), which preflight only emits when the venv
DIRECTORY is absent. An empty or half-built venv fell through to `shutil.which`, so
`check` printed "OK gates resolve" against a venv with nothing in it. Worse,
`gate-changed.sh` (the ruff/mypy shape) has NO PATH fallback of its own — it only ever
looks in `${DK_VENV:-.dk/.venv}/bin` — so a ruff/mypy gate was silently graded against
whatever `ruff`/`mypy` happened to be on the DEVELOPER's PATH, a tool the gate's own
command would never actually invoke.

`venv_findings` is the structured replacement: a gate is venv-bound when its command
references `.dk/.venv`, `DK_VENV`, or runs through `gate-changed.sh`, and for those gates
there is no PATH fallback — the tool must be an executable file at `$venv/bin/<tool>`.
"""
from __future__ import annotations

import os
import stat
from pathlib import Path

from dkify.pipeline.gates import GateSpec, VenvFinding, venv_findings


def _executable(path: Path, name: str) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    binary = path / name
    binary.write_text("#!/bin/sh\nexit 0\n")
    binary.chmod(0o755)
    return binary


def test_venv_absent_fails_a_dk_venv_gate(tmp_path):
    gates = [GateSpec(name="pytest", command='"${DK_VENV:-.dk/.venv}/bin/pytest" -x -q')]

    findings = venv_findings(gates, tmp_path)

    assert len(findings) == 1
    f = findings[0]
    assert f.gate == "pytest" and f.reason == "absent"
    assert "setup-runtime.sh" in f.message
    assert "resolves its tool through .dk/.venv, which is absent" in f.message


def test_venv_absent_fails_a_gate_changed_gate_even_with_the_tool_on_path(tmp_path, monkeypatch):
    """The exact bug: gate-changed.sh has no PATH fallback, so a `ruff` on PATH must not
    rescue a gate whose venv is entirely missing."""
    fake_path_dir = tmp_path / "fakebin"
    _executable(fake_path_dir, "ruff")
    monkeypatch.setenv("PATH", str(fake_path_dir))

    gates = [GateSpec(name="ruff", command="bash .dk/scripts/bash/gate-changed.sh ruff check")]

    findings = venv_findings(gates, tmp_path)

    assert len(findings) == 1
    assert findings[0].gate == "ruff" and findings[0].reason == "absent"


def test_an_empty_venv_fails_with_missing_tool_not_ok(tmp_path, monkeypatch):
    (tmp_path / ".dk" / ".venv").mkdir(parents=True)
    fake_path_dir = tmp_path / "fakebin"
    _executable(fake_path_dir, "ruff")
    monkeypatch.setenv("PATH", str(fake_path_dir))

    gates = [GateSpec(name="ruff", command="bash .dk/scripts/bash/gate-changed.sh ruff check")]

    findings = venv_findings(gates, tmp_path)

    assert len(findings) == 1
    f = findings[0]
    assert f.gate == "ruff" and f.tool == "ruff" and f.reason == "missing tool"
    assert "setup-runtime.sh" in f.message
    assert "not installed" in f.message


def test_a_non_executable_file_still_counts_as_missing(tmp_path):
    """Present-but-not-executable is not "installed" — a `pip install` that got interrupted
    mid-write can leave exactly this shape."""
    venv_bin = tmp_path / ".dk" / ".venv" / "bin"
    venv_bin.mkdir(parents=True)
    stub = venv_bin / "pytest"
    stub.write_text("not actually executable")
    stub.chmod(0o644)

    gates = [GateSpec(name="pytest", command='"${DK_VENV:-.dk/.venv}/bin/pytest" -x -q')]

    findings = venv_findings(gates, tmp_path)

    assert len(findings) == 1 and findings[0].reason == "missing tool"


def test_a_fully_built_venv_has_no_findings(tmp_path):
    venv_bin = tmp_path / ".dk" / ".venv" / "bin"
    for tool in ("ruff", "mypy", "pytest"):
        _executable(venv_bin, tool)

    gates = [
        GateSpec(name="ruff", command="bash .dk/scripts/bash/gate-changed.sh ruff check"),
        GateSpec(name="mypy", command="bash .dk/scripts/bash/gate-changed.sh mypy --strict"),
        GateSpec(name="pytest", command='"${DK_VENV:-.dk/.venv}/bin/pytest" -x -q'),
    ]

    assert venv_findings(gates, tmp_path) == []


def test_a_gate_that_never_mentions_the_venv_is_never_checked(tmp_path):
    """A go/npm gate has no opinion on `.dk/.venv` — absence of the directory is not its
    problem, and it must not show up as a finding at all."""
    gates = [GateSpec(name="govet", command="go vet ./...")]

    assert venv_findings(gates, tmp_path) == []


def test_dk_venv_env_override_is_honoured(tmp_path):
    """A project can point DK_VENV somewhere else entirely (#127, the sandbox shape) —
    venv_findings must check THAT directory, not `.dk/.venv`."""
    external = tmp_path / "elsewhere"
    _executable(external / "bin", "pytest")

    gates = [GateSpec(name="pytest", command='"${DK_VENV:-.dk/.venv}/bin/pytest" -x -q')]

    assert venv_findings(gates, tmp_path, env={"DK_VENV": str(external)}) == []
    # And without the override, the same project has no venv at all.
    assert venv_findings(gates, tmp_path, env={}) != []


def test_venv_finding_is_a_plain_dataclass_with_the_documented_fields():
    f = VenvFinding(gate="pytest", tool="pytest", reason="absent", venv=".dk/.venv")
    assert f.gate == "pytest"
    assert f.tool == "pytest"
    assert f.reason == "absent"
    assert isinstance(f.message, str) and f.message


def test_a_relative_dk_venv_resolves_against_the_project_root_not_cwd(tmp_path, monkeypatch):
    """Final review M3: `DK_VENV=custom/venv` names the same directory to setup-runtime.sh
    (which resolves it against the repo root) and to `check` — whatever the cwd is."""
    project = tmp_path / "proj"
    _executable(project / "custom" / "venv" / "bin", "pytest")
    cwd = tmp_path / "somewhere-else"
    cwd.mkdir()
    monkeypatch.chdir(cwd)

    gates = [GateSpec(name="pytest", command='"${DK_VENV:-.dk/.venv}/bin/pytest" -x -q')]

    assert venv_findings(gates, project, env={"DK_VENV": "custom/venv"}) == []
