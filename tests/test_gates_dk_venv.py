"""FR-109 / T127 — a headless run resolves its tools through `DK_VENV`. [NOLOG]

US-3's whole point, restated with the numbers that justify it: a scaffolded project's
per-agent command duplication is ~0.65 MB, and `.dk/.venv` is ~77 MB. The venv is ~118x
everything else put together, so "the project surface is small enough to hand a sandbox"
is almost entirely the question of whether the venv travels. It must not — the pinned
image already carries an interpreter, and `DK_VENV` is the seam that points at it.

`preflight()` is where that seam is load-bearing: it runs BEFORE any agent dispatch, so
if it insists on a project-local `.dk/.venv` it refuses every headless run before a
single token is spent, and the remedy it prints (`setup-runtime.sh`) is advice to build
the 77 MB directory the design exists to avoid shipping.
"""
from __future__ import annotations

from pathlib import Path

from dkify.pipeline.gates import preflight, GateSpec


def _image_venv(tmp_path: Path, *tools: str) -> Path:
    """An interpreter that is NOT under the project root — the pinned image's."""
    venv = tmp_path / "opt" / "dkify" / "runtime"
    (venv / "bin").mkdir(parents=True)
    for tool in tools:
        binary = venv / "bin" / tool
        binary.write_text("#!/bin/sh\nexit 0\n")
        binary.chmod(0o755)
    return venv


def test_preflight_is_green_with_dk_venv_outside_the_project(tmp_path):
    """The headless shape: no `.dk/.venv` anywhere under the checkout."""
    project = tmp_path / "checkout"
    (project / ".dk").mkdir(parents=True)
    assert not (project / ".dk" / ".venv").exists(), "the fixture must not have one"

    venv = _image_venv(tmp_path, "pytest")
    gates = [GateSpec(name="tests", command='"${DK_VENV:-.dk/.venv}/bin/pytest" -q')]

    assert preflight(gates, project, env={"DK_VENV": str(venv), "PATH": ""}) == []


def test_without_dk_venv_the_same_project_is_refused(tmp_path):
    """The control. Without the override the gate genuinely cannot resolve, so the test
    above is proving the override works and not that preflight passes everything."""
    project = tmp_path / "checkout"
    (project / ".dk").mkdir(parents=True)
    gates = [GateSpec(name="tests", command='"${DK_VENV:-.dk/.venv}/bin/pytest" -q')]

    refusals = preflight(gates, project, env={"PATH": ""})
    assert len(refusals) == 1
    assert ".dk/.venv" in refusals[0] and "setup-runtime" in refusals[0]


def test_dk_venv_must_still_carry_the_named_tool(tmp_path):
    """Pointing DK_VENV somewhere is not the same as the tool being there.

    A sandbox whose image lacks `ruff` should be told so before a dispatch, not after a
    gate fails — the whole reason preflight runs first (#63) is that an absent tool is
    an environment fault, never a code fault.
    """
    project = tmp_path / "checkout"
    (project / ".dk").mkdir(parents=True)
    venv = _image_venv(tmp_path, "pytest")  # no ruff
    gates = [GateSpec(name="lint", command='"${DK_VENV:-.dk/.venv}/bin/ruff" check')]

    refusals = preflight(gates, project, env={"DK_VENV": str(venv), "PATH": ""})
    assert len(refusals) == 1 and "ruff" in refusals[0]


def test_the_gate_changed_helper_shape_also_honours_dk_venv(tmp_path):
    """The second shape the shipped templates use, per `preflight`'s own docstring."""
    project = tmp_path / "checkout"
    (project / ".dk").mkdir(parents=True)
    venv = _image_venv(tmp_path, "ruff")
    gates = [GateSpec(name="lint", command="bash .dk/scripts/bash/gate-changed.sh ruff --fix")]

    assert preflight(gates, project, env={"DK_VENV": str(venv), "PATH": ""}) == []
