"""`publish.yml` publishes the landed commit and nothing else (FR-001, FR-006, FR-012, FR-020, FR-021).

The trigger, the subject and the privilege split are the feature's safety. A verdict for anything but the completed
`ci` push run of the default branch would say "deployable" about a commit the queue never proved; a subject read from
the branch tip would name a different commit than the one the queue judged; and a registry credential on a job that
runs before verification would let an unverified commit push. These assertions read the workflow as data, so losing one
of them fails here rather than in production.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[5] / ".github" / "workflows" / "publish.yml"
pytestmark = pytest.mark.skipif(
    not WORKFLOW.is_file(),
    reason="monorepo-only: requires .github/workflows/publish.yml from the dk monorepo",
)
SMOKE = Path(__file__).resolve().parents[5] / "tools" / "scripts" / "image-smoke.sh"
SMOKE_NAME = "image-smoke.sh"

# The landed commit, spelled the one way the workflow may derive its subject.
LANDED = "${{ github.event.workflow_run.head_sha }}"
IMAGE = "ghcr.io/data-kinetic/os-api"


@pytest.fixture(scope="module")
def text() -> str:
    return WORKFLOW.read_text()


@pytest.fixture(scope="module")
def workflow(text) -> dict:
    return yaml.safe_load(text)


@pytest.fixture(scope="module")
def jobs(workflow) -> dict:
    return workflow["jobs"]


def steps(job: dict) -> list[dict]:
    return job["steps"]


def run_of(step: dict) -> str:
    return str(step.get("run") or "")


def uses_of(step: dict) -> str:
    return str(step.get("uses") or "")


def needs_of(job: dict) -> list[str]:
    value = job.get("needs")
    return value if isinstance(value, list) else [value]


def uploads(job: dict) -> list[dict]:
    return [step for step in steps(job) if uses_of(step).startswith("actions/upload-artifact")]


def test_the_trigger_is_the_completed_ci_push_run_for_the_default_branch(workflow, jobs):
    trigger = (workflow.get("on") or workflow[True])["workflow_run"]  # YAML 1.1 reads `on:` as True
    assert trigger["workflows"] == ["ci"]
    assert trigger["types"] == ["completed"]
    assert trigger["branches"] == ["main"], "a merge-queue or topic branch is not a landing"
    gate = " ".join(str(jobs["verify"]["if"]).split())
    assert "github.event.workflow_run.event == 'push'" in gate
    assert "github.event.workflow_run.head_branch == 'main'" in gate
    assert "github.event.workflow_run.conclusion == 'success'" in gate
    assert "'merge_group'" not in gate and "'pull_request'" not in gate, gate


def test_the_subject_is_the_landed_sha_and_never_a_branch_tip(text, jobs):
    assert "GITHUB_SHA" not in text, "the branch tip at trigger time is not the commit that landed"
    for tip in ("github.sha", "github.ref", "github.head_ref"):
        assert tip not in text, f"{tip} is a branch tip, not the landed commit"
    refs = [
        step["with"]["ref"]
        for job in jobs.values()
        for step in steps(job)
        if uses_of(step).startswith("actions/checkout")
    ]
    assert refs == [LANDED] * 3, "every checkout is the landed commit, and one subject per run"


def test_the_artifact_is_named_for_the_landed_sha_with_both_documents(jobs):
    published = uploads(jobs["publish"])
    assert len(published) == 1
    upload = published[0]["with"]
    assert upload["name"] == "verdict-" + LANDED
    paths = [line.strip() for line in str(upload["path"]).splitlines() if line.strip()]
    assert paths == ["verdict.json", "proof.json"], "the companion evidence travels in the same artifact"
    assert upload["if-no-files-found"] == "error"


def test_only_the_build_job_may_write_to_the_registry(workflow, jobs):
    writers = [
        name
        for name, job in jobs.items()
        if (job.get("permissions") or {}).get("packages") == "write"
    ]
    assert writers == ["build"], "a credential before verification could push an unverified commit"
    assert "packages" not in (workflow.get("permissions") or {})
    assert jobs["verify"]["permissions"] == {"contents": "read", "actions": "read"}
    assert (jobs["publish"].get("permissions") or {}).get("packages") != "write"


def test_the_verification_runs_before_the_build(jobs):
    assert needs_of(jobs["build"]) == ["verify"]
    assert needs_of(jobs["publish"]) == ["verify", "build"]
    assert any("publish-subject.mjs" in run_of(step) for step in steps(jobs["verify"]))
    assert not any("publish-subject.mjs" in run_of(step) for step in steps(jobs["publish"]))
    assert str(jobs["build"]["if"]).strip() == "needs.verify.outputs.publish == 'true'"
    assert str(jobs["publish"]["if"]).strip() == "needs.verify.outputs.publish == 'true'"


def test_the_convergence_step_precedes_the_build(jobs):
    verify = steps(jobs["verify"])
    bodies = [run_of(step) for step in verify]
    converge = next(index for index, body in enumerate(bodies) if "publish-subject.mjs" in body)
    upload_at = next(
        index for index, step in enumerate(verify) if uses_of(step).startswith("actions/upload-artifact")
    )
    assert converge < upload_at, "the evidence is uploaded only after the verifier refused nothing"
    assert verify[converge]["env"]["DK_HEAD_SHA"] == LANDED
    assert needs_of(jobs["build"]) == ["verify"], "convergence is what the build waits for"
    assert not any(uses_of(step).startswith("docker/") for step in verify), (
        "the job that verifies and converges cannot push"
    )


def test_the_pending_refusal_is_retried_and_nothing_else_is(jobs):
    """The receipt trails the landing, so one refusal is waited on — bounded, and only that one.

    The merge queue merges as soon as `ci` (the required check) passes, but the queue writes `proof-receipt` at the end
    of the same `merge_group` run, so the publisher can observe `queue_proof_pending` for many minutes after the
    landing. The step must wait on that reason alone: retrying a real refusal would turn a red landing into a slow
    failure, and an unbounded loop would hold the queue's verdict forever.
    """
    verify = steps(jobs["verify"])
    converge = next(step for step in verify if "publish-subject.mjs" in run_of(step))
    body = run_of(converge)

    assert "set -euo pipefail" in body, "the step still stops on an unhandled error"
    assert "secrets." not in body, "the retry prints no credential"

    # A loop with a numeric cap, and a sleep between attempts: bounded by construction, not by the job timeout.
    loop_at = body.index("while")
    loop = body[loop_at : body.index("done", loop_at)]
    cap = re.search(r"^attempts=(\d+)$", body, re.MULTILINE)
    assert cap, "the retry cap is a number in the file, not an open loop"
    assert int(cap.group(1)) >= 30, "the cap outlasts the observed proof run (~35 min at one attempt per minute)"
    assert re.search(r"^retry_seconds=(\d+)$", body, re.MULTILINE), "the wait is named, not a bare sleep 60"
    assert "sleep" in loop, "each retry waits before asking again"
    assert "attempt=$((attempt + 1))" in loop, "the loop counts its attempts"

    # The verifier runs inside the loop, so each attempt re-asks the queue rather than replaying a stale answer.
    assert "publish-subject.mjs" in loop, "every attempt runs the verifier"
    assert body.index("publish-subject.mjs") > loop_at, "the verifier is in the loop, not before it"

    # Only the pending refusal is retried: the comparison names it and no other reason appears in the step.
    assert 'if [ "${reason}" != "queue_proof_pending" ]' in body, (
        "the retry keys on queue_proof_pending alone"
    )
    assert "queue_proof_pending" in loop
    for reason in ("queue_proof_failed", "bypassed_push", "no_queue_proof", "unlinked_rewrite"):
        assert reason not in body, f"{reason} must fail at once, never be waited on"

    # Running out of attempts names what it last saw, so the failure is diagnosable without the transcript.
    assert "attempt} attempts" in body, "the cap failure names how many attempts were spent"
    assert "detail}" in body and ".detail" in body, "the cap failure names the last refusal's run ids"


def test_the_digest_comes_from_the_build_metadata(jobs):
    build = next(step for step in steps(jobs["build"]) if "buildx build" in run_of(step))
    body = run_of(build)
    assert build["id"] == "build"
    assert "--push" in body
    assert "--metadata-file" in body, "the digest is the build's own record, not a second inspect"
    assert "containerimage.digest" in body
    assert jobs["build"]["outputs"]["digest"] == "${{ steps.build.outputs.digest }}"
    assert "needs.build.outputs.digest" in yaml.safe_dump(jobs["publish"])
    assert not any("buildx build" in run_of(step) for step in steps(jobs["publish"]))


def test_no_mutable_tag_names_the_image(jobs):
    build = next(step for step in steps(jobs["build"]) if "buildx build" in run_of(step))
    body = run_of(build)
    assert body.count("--tag") == 1, "one image, named once"
    assert '"' + IMAGE + ":" + LANDED + '"' in body, (
        "the human tag is the commit, never a branch or latest"
    )
    for job in jobs.values():
        for step in steps(job):
            assert ":latest" not in run_of(step)
            assert IMAGE + ":main" not in run_of(step)


def test_the_verdict_is_written_from_the_subject_and_verified_before_it_is_published(jobs):
    publish = steps(jobs["publish"])
    bodies = [run_of(step) for step in publish]
    written = next(index for index, body in enumerate(bodies) if "verdict.mjs --write" in body)
    verified = next(index for index, body in enumerate(bodies) if "verdict.mjs --verify" in body)
    published = next(
        index for index, step in enumerate(publish) if uses_of(step).startswith("actions/upload-artifact")
    )
    assert "DK_SUBJECT=" in bodies[written], "the document is composed from the verified subject"
    assert written < verified < published
    # A step whose body is one command already fails on its exit code; a multi-line block must say so.
    for index in (written, verified):
        lines = [line for line in bodies[index].splitlines() if line.strip()]
        if len(lines) > 1:
            assert lines[0].strip() == "set -euo pipefail", (
                f"{publish[index].get('name')} would swallow a failure"
            )


def test_every_action_is_pinned_and_the_three_jobs_exist(jobs):
    assert set(jobs) == {"verify", "build", "publish"}
    for job in jobs.values():
        for step in steps(job):
            uses = step.get("uses")
            if uses:
                assert re.search(r"@[0-9a-f]{40}$", str(uses)), uses


def test_the_smoke_can_prove_an_existing_digest_and_refuses_a_tag():
    """`--image repo@sha256:…` proves a manifest that already exists; a tag is never good enough to prove one.

    The publish workflow smokes the digest it just pushed, so the smoke must be able to run without a build, and the
    ref it is given must name bytes the record can name back: a tag is resolved by the registry at pull time.
    """
    script = SMOKE.read_text()

    assert "--image)" in script and "--image=*)" in script, "both spellings of the one flag are parsed"
    assert "--image <repository>@sha256:<64 hex>" in script, "the usage states the digest form it requires"
    assert 'step "pull the given digest' in script, "the given digest is pulled, never rebuilt"
    assert "a tag can be repointed after the proof" in script, "a tag-form ref is refused"
    # The build, and only the build, lives in the branch the flag skips.
    assert "if [ -n \"$IMAGE_REF\" ]" in script
    assert 'else\n  step "build apps/os-api/Dockerfile"' in script, (
        "the build is the mode the flag leaves behind, not something --image can also trigger"
    )
    assert "IMAGE_DIGEST=\"$IMAGE_MANIFEST\"" in script, (
        "under --image the record names the digest that was smoked"
    )


def test_the_build_smokes_the_digest_it_pushed_without_a_rebuild(jobs):
    build = steps(jobs["build"])
    bodies = [run_of(step) for step in build]
    pushed = next(index for index, body in enumerate(bodies) if "buildx build" in body)
    smoked = next(index for index, body in enumerate(bodies) if SMOKE_NAME in body)
    assert pushed < smoked, "the smoke runs on a digest the push produced, so it must follow the push"

    step = build[smoked]
    body = bodies[smoked]
    assert step["id"] == "compat", "the job output is the smoke's own result"
    assert step["env"]["DIGEST"] == "${{ steps.build.outputs.digest }}", (
        "the smoke proves the digest the build recorded"
    )
    assert IMAGE + "@${DIGEST}" in body, "the ref is <image>@<the pushed digest>"
    assert "--image" in body, "the smoke is told which manifest to prove"
    assert "buildx" not in body and "--push" not in body, (
        "a rebuild would prove a different manifest than the one the verdict names"
    )
    assert jobs["build"]["outputs"]["compat"] == "${{ steps.compat.outputs.compat }}"
    assert any(uses_of(step).startswith("astral-sh/setup-uv") for step in build), (
        "the smoke runs `dkify app check`, which needs the repo's uv environment"
    )


def test_a_failed_smoke_fails_the_job_instead_of_writing_a_compat(jobs):
    smoke = next(step for step in steps(jobs["build"]) if SMOKE_NAME in run_of(step))
    body = run_of(smoke)
    lines = [line for line in body.splitlines() if line.strip()]
    assert lines[0].strip() == "set -euo pipefail", "the step still stops on an unhandled error"

    guard = body.index('[ "${result}" != "pass" ]')
    exit_at = body.index("exit 1", guard)
    compat_at = body.index("compat=$(jq")
    written_at = body.index('>> "$GITHUB_OUTPUT"')
    assert guard < exit_at < compat_at < written_at, (
        "a non-pass result exits before a compat is composed or written"
    )
    assert "(.env) as $e | (.channel) as $c | (.result) as $r" in body, (
        "the compat is labelled by the record it came from, never typed here"
    )
    assert "for env in ${envs}" in body and '--environment "${env}"' in body, (
        "one smoke per environment the app declares and the pin describes, each labelled by its own record"
    )
    assert '.env // ""' in body and '[ "${proved}" != "${env}" ]' in body, (
        "a record labelled with another environment cannot lend its compat to this one"
    )
    assert "the ${env} smoke proved ${smoked}, the build pushed ${DIGEST}" in body, (
        "a record naming another digest cannot lend its compat to this one"
    )
    assert not any(step.get("continue-on-error") for step in steps(jobs["build"])), (
        "a smoke that cannot boot the image stops the pipeline"
    )


def test_the_verdict_merges_the_proved_compat_before_it_is_written(jobs):
    publish = steps(jobs["publish"])
    written_at = next(
        index for index, step in enumerate(publish) if "verdict.mjs --write" in run_of(step)
    )
    written = publish[written_at]
    body = run_of(written)

    assert written["env"]["COMPAT"] == "${{ needs.build.outputs.compat }}", (
        "the compat is the build's smoke result, not a value publish can choose"
    )
    assert "needs.build.outputs.compat" in yaml.safe_dump(jobs["publish"])
    assert '[ -n "${COMPAT}" ]' in body, "an absent smoke result fails, it is never defaulted"
    assert ".platform.compat = $compat" in body, "the compat is merged into the subject"
    assert body.index(".platform.compat = $compat") < body.index("verdict.mjs --write"), (
        "the merge happens before the document is written"
    )
    assert "subject.json" in body, "the verified subject is the base the merge extends"
    for literal in ('"pass"', "'pass'", '"fail"', '"skipped"'):
        assert literal not in body, f"the verdict cannot carry an invented compat value ({literal})"

    verified_at = next(
        index for index, step in enumerate(publish) if "verdict.mjs --verify" in run_of(step)
    )
    assert written_at < verified_at, "the written document is what --verify reads back"

