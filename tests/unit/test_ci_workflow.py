"""The `proof` jobs run for the paths they prove, and a docs-only merge is exempt (FR-004).

`merge_group` and `schedule` accept no `paths:` filter, so the decision is made by the `changes` job and carried in
each proof job's `if`. This test reads the workflow and applies the *actual* patterns to path lists, so a regex that
stops matching (or a job that loses its gate) fails here rather than costing an hour of proof on a docs commit.

The `receipt` job publishes those decisions for the publisher to bind a landed commit to (FR-013), so its exclusions
must still quote the patterns this file applies: a pattern that moves leaves a reason behind that has stopped being
true.
"""

from __future__ import annotations

import json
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


# The receipt's job name for each `changes` subject: what the publisher reads back per proof (FR-013).
RECEIPT_SUBJECT = {"clean-proof": "clean", "compat": "compat", "docker": "docker"}


def receipt_step(jobs: dict, needle: str) -> dict:
    """The `receipt` step whose `run` mentions `needle`."""
    return next(step for step in jobs["receipt"]["steps"] if needle in str(step.get("run", "")))


def test_the_receipt_job_runs_on_the_queue_whatever_the_proofs_did(jobs):
    """`always()`: a failed or cancelled proof must still produce the receipt the publisher refuses on."""
    receipt = jobs["receipt"]
    assert receipt["name"] == "proof: receipt"
    condition = str(receipt["if"])
    assert "always()" in condition, "a failed proof must be recorded, not hidden behind a skipped job"
    assert "github.event_name == 'merge_group'" in condition, "only the queue's run proves a landing"
    assert receipt["timeout-minutes"] == 10
    assert receipt["permissions"] == {"contents": "read"}
    for step in receipt["steps"]:
        pinned = str(step.get("uses", ""))
        if pinned:
            assert re.fullmatch(r"[^@]+@[0-9a-f]{40}", pinned), f"{pinned} is not pinned to a commit"


def test_the_receipt_records_each_proof_job_own_outcome(jobs):
    """Every recorded result is that job's `needs.<job>.result`, and every selection the subject's own output."""
    receipt = jobs["receipt"]
    assert set(receipt["needs"]) == {"changes", *RECEIPT_SUBJECT}
    env = receipt_step(jobs, "proof-receipt.mjs")["env"]
    observed = env["DK_JOBS"]
    for job, subject in RECEIPT_SUBJECT.items():
        assert f'"{job}"' in observed, job
        assert f"needs.{job}.result" in observed, f"{job} must record its own outcome"
        assert f"needs.changes.outputs.{subject} == 'true'" in observed, f"{job} must record its selection"
    assert "needs.changes.result" in env["DK_CHANGES_RESULT"], "an undecided selection is not a receipt"


def test_the_receipt_is_uploaded_under_the_queue_head(jobs):
    upload = next(
        step
        for step in jobs["receipt"]["steps"]
        if str(step.get("uses", "")).startswith("actions/upload-artifact")
    )
    name = upload["with"]["name"]
    assert name.startswith("proof-receipt-"), name
    assert name == "proof-receipt-${{ github.event.merge_group.head_sha }}", name
    assert upload["with"]["path"] == "proof-receipt.json"
    assert upload["with"]["if-no-files-found"] == "error", "a receipt that was not written must fail the job"
    assert "--out proof-receipt.json" in receipt_step(jobs, "proof-receipt.mjs")["run"]


def test_each_documented_exclusion_quotes_its_pattern(jobs):
    """A reason that stops naming the pattern the `changes` job tests has stopped being true."""
    exclusions = json.loads(receipt_step(jobs, "proof-receipt.mjs")["env"]["DK_EXCLUSIONS"])
    assert set(exclusions) == set(RECEIPT_SUBJECT)
    found = patterns(jobs)
    for job, subject in RECEIPT_SUBJECT.items():
        assert found[subject] in exclusions[job], (job, exclusions[job])
