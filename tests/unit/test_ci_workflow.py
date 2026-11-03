"""The `proof` jobs run for the paths they prove, and a docs-only merge is exempt (FR-004).

`merge_group` and `schedule` accept no `paths:` filter, so the decision is made by the `changes` job and carried in
each proof job's `if`. This test reads the workflow and applies the *actual* patterns to path lists, so a regex that
stops matching (or a job that loses its gate) fails here rather than costing an hour of proof on a docs commit.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[5] / ".github" / "workflows" / "ci.yml"
DOCS_ONLY = ["docs/readme.md", ".dk/specs/006-replay-under-six/spec.md", "_attic/roadmap.md", "common/plan/x.md"]
CODE = "packages/py/dkify/src/dkify/gates.py"
TOOLS = "tools/scripts/checkset.mjs"


@pytest.fixture(scope="module")
def jobs() -> dict:
    return yaml.safe_load(WORKFLOW.read_text())["jobs"]


def patterns(jobs: dict) -> dict[str, str]:
    """The three `hits '<regex>'` patterns, read from the step that computes them."""
    run = next(step for step in jobs["changes"]["steps"] if step.get("id") == "paths")["run"]
    found = dict(re.findall(r'echo "(\w+)=\$\(hits \'([^\']+)\'\)"', run))
    assert set(found) == {"docker", "compat", "clean"}, found
    return found


def matches(pattern: str, paths: list[str]) -> bool:
    return any(re.search(pattern, path) for path in paths)


def test_the_changes_job_runs_where_proof_runs(jobs):
    condition = str(jobs["changes"]["if"])
    assert "github.event_name != 'pull_request'" in condition
    assert "github.event_name != 'push'" in condition, "the queue and the nightly run, not a push"
    assert jobs["changes"]["outputs"].keys() == {"docker", "compat", "clean"}


def test_every_proof_job_depends_on_its_own_subject(jobs):
    proof = {name: job for name, job in jobs.items() if str(job.get("name", "")).startswith("proof:")}
    assert {"clean-proof", "compat", "docker"} <= set(proof), proof.keys()
    for name in ("clean-proof", "compat", "docker"):
        assert proof[name]["needs"] == "changes", name
        output = {"clean-proof": "clean", "compat": "compat", "docker": "docker"}[name]
        assert f"needs.changes.outputs.{output} == 'true'" in str(proof[name]["if"]), name


def test_a_docs_only_change_matches_nothing(jobs):
    """The exemption, applied to the real patterns: no subject moved, so every proof job skips."""
    found = patterns(jobs)
    assert not any(matches(pattern, DOCS_ONLY) for pattern in found.values()), found


def test_a_dkify_change_proves_compatibility_and_the_clean_clone_but_not_docker(jobs):
    found = patterns(jobs)
    assert matches(found["compat"], [CODE])
    assert matches(found["clean"], [CODE])
    assert not matches(found["docker"], [CODE]), "a Python CLI change needs no docker-marked suite"


def test_a_tools_change_proves_only_the_clean_clone(jobs):
    found = patterns(jobs)
    assert matches(found["clean"], [TOOLS])
    assert not matches(found["compat"], [TOOLS]) and not matches(found["docker"], [TOOLS])
