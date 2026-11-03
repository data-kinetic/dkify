"""`publish.yml` writes a verdict for the queue's proof and nothing else (FR-001, FR-006, FR-010).

The trigger is the whole feature's safety: a verdict for a `push` run would say "deployable" about a commit whose proof
never ran, and a mutable tag would name something other than what was judged. These assertions read the workflow as data,
so losing the gate — or moving the upload ahead of the verification — fails here.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[5] / ".github" / "workflows" / "publish.yml"


@pytest.fixture(scope="module")
def workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text())


@pytest.fixture(scope="module")
def steps(workflow) -> list[dict]:
    return workflow["jobs"]["verdict"]["steps"]


def run_of(step: dict) -> str:
    return str(step.get("run") or "")


def test_it_fires_on_ci_completion_for_main(workflow):
    trigger = (workflow.get("on") or workflow[True])["workflow_run"]  # YAML 1.1 reads `on:` as True
    assert trigger["workflows"] == ["ci"]
    assert trigger["types"] == ["completed"]
    assert trigger["branches"] == ["main"]


def test_the_verdict_requires_the_merge_queue_proof(workflow):
    condition = " ".join(str(workflow["jobs"]["verdict"]["if"]).split())
    assert "github.event.workflow_run.conclusion == 'success'" in condition
    assert "github.event.workflow_run.event == 'merge_group'" in condition
    assert "push" not in condition and "pull_request" not in condition, (
        "a push run carries only the replay; the proof runs in the merge queue"
    )


def test_the_artifact_is_named_for_the_commit(steps):
    upload = next(step for step in steps if str(step.get("uses", "")).startswith("actions/upload-artifact"))
    assert upload["with"]["name"] == "verdict-${{ github.event.workflow_run.head_sha }}"
    assert upload["with"]["path"] == "verdict.json"
    assert upload["with"]["if-no-files-found"] == "error"


def test_no_image_is_named_by_a_mutable_tag(steps):
    build = next(step for step in steps if "buildx build" in run_of(step))
    command = run_of(build)
    assert ":${GITHUB_SHA}" in command, "the human tag is the commit, never a branch or latest"
    assert "latest" not in command.lower()
    assert "--metadata-file" in command, "the digest comes from the build itself"


def test_the_verdict_is_written_then_verified_before_it_is_published(steps):
    names = [str(step.get("name", "")) for step in steps]
    write_at = next(index for index, step in enumerate(steps) if "verdict.mjs --write" in run_of(step))
    verify_at = next(index for index, step in enumerate(steps) if "verdict.mjs --verify" in run_of(step))
    upload_at = next(index for index, step in enumerate(steps) if str(step.get("uses", "")).startswith("actions/upload-artifact"))
    assert write_at < verify_at < upload_at, names
    # A step whose body is one command already fails on its exit code; a multi-line block must say so.
    for index in (write_at, verify_at):
        body = [line for line in run_of(steps[index]).splitlines() if line.strip()]
        if len(body) > 1:
            assert body[0].strip() == "set -euo pipefail", f"{names[index]} would swallow a failure"
    assert "verdict.mjs --verify" in run_of(steps[verify_at]).replace("  ", " ")


def test_every_action_and_the_base_image_are_pinned(workflow, steps):
    for step in steps:
        uses = step.get("uses")
        if uses:
            assert re.search(r"@[0-9a-f]{40}\b", uses), uses
    dockerfile = (WORKFLOW.parents[2] / "apps" / "os-api" / "Dockerfile").read_text()
    base = re.search(r"^ARG NODE_IMAGE=(\S+)$", dockerfile, re.M)
    assert base and re.search(r"@sha256:[0-9a-f]{64}$", base.group(1)), "PINIMG: the base image is a digest"
