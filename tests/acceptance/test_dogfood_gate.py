"""The gate `dkify task verify` runs on dkify's own repo is ci.yml's Tests step.

With no `[gates]` section this repo got the python preset: `uv run pytest -x --verbosity=-1`, the
whole suite, serially, wall-clock budgets included, under a 180 s timeout. On a busy machine a
`timing` test fails first (CI gives those slack and runs them on their own, "so a busy worker cannot
fail one"), and the serial run no longer fits 180 s. So the local gate was red while CI was green,
and a good task would be rolled back. That is #492's defect on main; its 3.x causes (the dkd
fixtures, the updater test) are gone with the code they tested.
"""

from __future__ import annotations

import shutil

from conftest import REPO


def ci_tests_step() -> str:
    import yaml

    doc = yaml.safe_load((REPO / ".github" / "workflows" / "ci.yml").read_text())
    return next(step["run"] for step in doc["jobs"]["test"]["steps"] if step.get("name") == "Tests")


def test_dkifys_own_gate_is_cis_tests_step(dk, tmp_path):
    project = tmp_path / "dkify"
    (project / ".dk").mkdir(parents=True)
    for rel in (".dk/config.toml", "pyproject.toml", "uv.lock"):
        shutil.copy2(REPO / rel, project / rel)
    gates = dk.ok("--json", "gates", "list", cwd=project).result()["gates"]
    assert [gate["run"] for gate in gates] == [f"{ci_tests_step()} -x --verbosity=-1"], gates
    assert '-m "not timing"' in gates[0]["run"]  # a wall-clock budget never decides a task: CI runs those
    assert gates[0]["min_tests"] == 1 and gates[0]["timeout_s"] >= 300  # as the preset required; room for a busy machine
