"""The `proof` jobs run for the paths they prove, and a docs-only merge is exempt (FR-004).

`merge_group` and `schedule` accept no `paths:` filter, so the decision is made by the `changes` job and carried in
each proof job's `if`. This test reads the workflow and applies the *actual* patterns to path lists, so a regex that
stops matching (or a job that loses its gate) fails here rather than costing an hour of proof on a docs commit.

The `receipt` job publishes those decisions for the publisher to bind a landed commit to (FR-013), so its exclusions
must still quote the patterns this file applies: a pattern that moves leaves a reason behind that has stopped being
true.

The queue reads the required `ci` check on the merge group's own commit, so `replay` must run there too, and the
`receipt` job's last step reads its uploaded receipt back through `--require-pass`: a queue run whose in-scope proof
failed has to be a failing check, not a green one with a red receipt attached.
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


def test_a_change_to_the_compose_stack_proves_docker(jobs):
    """The proof's own inputs: a change to the compose stack or its specs runs the compose proof."""
    found = patterns(jobs)
    stack = ["infra/compose/compose.yaml", "tests/e2e/j2-controls.spec.ts", "tests/e2e/support/harness.ts"]
    assert matches(found["docker"], stack), found["docker"]
    assert matches(found["clean"], stack), "the clean clone builds the same image"
    assert not matches(found["compat"], stack), "and nothing of it is the dkify package"


def test_a_tools_change_proves_only_the_clean_clone(jobs):
    found = patterns(jobs)
    assert matches(found["clean"], [TOOLS])
    assert not matches(found["compat"], [TOOLS]) and not matches(found["docker"], [TOOLS])


# The receipt's job name for each `changes` subject: what the publisher reads back per proof (FR-013).
RECEIPT_SUBJECT = {"clean-proof": "clean", "compat": "compat", "docker": "docker"}


def receipt_step(jobs: dict, needle: str) -> dict:
    """The `receipt` step whose `run` mentions `needle`."""
    return next(step for step in jobs["receipt"]["steps"] if needle in str(step.get("run", "")))


def test_the_budget_lane_uses_the_slack_it_defines(jobs):
    """`DKIFY_BUDGET_SLACK` exists for a slow runner; the lane that runs on one must set it, and not to a value that hides a regression."""
    step = next(s for s in jobs["docker"]["steps"] if s.get("name") == "dkify wall-clock budgets")
    slack = float((step.get("env") or {})["DKIFY_BUDGET_SLACK"])
    assert 1.0 < slack <= 2.0, slack
    assert "test:timing" in str(step["run"])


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


def test_replay_reports_a_result_on_every_ref_the_queue_reads(jobs):
    """The queue evaluates the required `ci` check on the merge group's commit, so `replay` runs there too.

    Drop `merge_group` (back to `pull_request || push`) and the required check is never reported on the merge group's
    ref, so nothing the queue can read says the replay passed. Every other ref keeps its run: a pull request and a
    push are still replayed, and the two runs a person starts on purpose stay out of it.
    """
    condition = str(jobs["replay"]["if"])
    assert condition == "github.event_name != 'schedule' && github.event_name != 'workflow_dispatch'", (
        "replay must run for a pull request, a push and a merge group, and only for those: " + condition
    )
    serialised = json.dumps(jobs["replay"]["steps"])
    assert "github.event.pull_request" not in serialised, (
        "a merge-group run has no pull_request payload; a step reading it would fail on the queue's ref"
    )


def test_the_receipt_job_gates_itself_on_the_receipt(jobs):
    """Upload first, then read the same file back: the evidence survives and the job fails with the receipt.

    The gate is the last step, after `upload-artifact`: a receipt that records an in-scope proof as `failure` or
    `cancelled` fails the job, and the artifact that records why is already published.
    """
    steps = jobs["receipt"]["steps"]
    upload = next(
        index
        for index, step in enumerate(steps)
        if str(step.get("uses", "")).startswith("actions/upload-artifact")
    )
    last = steps[-1]
    run = str(last.get("run", ""))
    assert "tools/scripts/proof-receipt.mjs --require-pass proof-receipt.json" in run, last
    assert "actions/upload-artifact" not in str(last.get("uses", "")), "the gate reads a file, it uploads nothing"
    assert upload == len(steps) - 2, "the gate is the step straight after the upload, and the job's last"


def test_no_proof_job_runs_for_a_pull_request_or_a_push(jobs):
    """The expensive proofs stay on the queue and the nightly run: widening `replay` must not widen these."""
    for name in ("changes", "clean-proof", "compat", "docker", "verdict-reader"):
        condition = str(jobs[name]["if"])
        assert "github.event_name != 'pull_request'" in condition, f"{name} must not run per pull request"
        assert "github.event_name != 'push'" in condition, f"{name} must not run per push"
