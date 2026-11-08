"""`dkify swarm pr`: a draft PR for the wave, ready at `stage close`, and no `gh` is a skip (FR-008).

The no-`gh` case is the one that has to hold: a wave must never fail to merge over a tool the merge does not need.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from dkify import swarm

STUB = """#!/bin/sh
printf '%s\\n' "$*" >> "$GH_LOG"
case "$1 $2" in
  "pr view")
    if [ "${GH_MODE:-missing}" = "existing" ]; then
      echo '{"number":7,"url":"https://example.test/pull/7","isDraft":true}'
      exit 0
    fi
    exit 1 ;;
  "pr create")
    echo 'https://example.test/pull/9'
    exit 0 ;;
  "pr ready")
    if [ "${GH_MODE:-}" = "ready-fails" ]; then echo 'cannot mark ready'; exit 1; fi
    echo 'already ready'
    exit 1 ;;
esac
exit 1
"""


TEMPLATE = """<!--
lane: null
hot_paths: null
intent: null
stage: null
size: {"files":null,"additions":null,"deletions":null}
gate: {"head":null,"result":"pending","receipt":null}
risk: null
-->

## Outcome
one imperative sentence

## Why now
one sentence

## Acceptance
the criteria

## Evidence
the commands and results

## Size and leftovers
the counts

## Rollback
the reversal
"""


@pytest.fixture
def world(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    (project / ".dk").mkdir()
    (project / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    subprocess.run(["git", "init", "-q", "--initial-branch=feat"], cwd=project, check=True)
    log = tmp_path / "gh.log"
    bindir = tmp_path / "bin"
    bindir.mkdir()
    gh = bindir / "gh"
    gh.write_text(STUB)
    gh.chmod(0o755)
    (project / ".github").mkdir()
    (project / ".github" / "pull_request_template.md").write_text(TEMPLATE)
    spec = project / ".dk" / "specs" / "006-replay-under-six"
    spec.mkdir(parents=True)
    (spec / "spec.md").write_text("# Feature specification: replay answers in six minutes\n")
    manifest = {"schema": "dk.swarm-run.v1", "run": "r1", "feature": "006-replay-under-six", "wave": "1",
                "lead_branch": "feat", "status": "merged", "tasks": ["T007"]}
    swarm.save_manifest(project, manifest)
    monkeypatch.setenv("GH_LOG", str(log))
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}")
    return project, manifest, log


def saved(project: Path) -> dict:
    return json.loads((project / ".dk" / "runs" / "r1" / "swarm.json").read_text())


def test_without_gh_the_step_is_skipped_and_the_push_stands(tmp_path, monkeypatch):
    project = tmp_path / "alone"
    project.mkdir()
    (project / ".dk").mkdir()
    (project / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    m = {"schema": "dk.swarm-run.v1", "run": "r1", "feature": "f", "wave": "1", "lead_branch": "feat",
         "status": "merged"}
    swarm.save_manifest(project, m)
    empty = tmp_path / "empty-path"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))

    assert swarm.pr(project, m) == 0, "a missing gh must not fail the step"
    assert "pr" not in saved(project), "nothing was created, so nothing is recorded as created"


def test_a_draft_pr_is_created_for_the_branch(world):
    project, m, log = world

    assert swarm.pr(project, m) == 0

    calls = log.read_text()
    assert "pr create --draft --head feat" in calls
    assert saved(project)["pr"]["draft"] is True and saved(project)["pr"]["url"].endswith("/pull/9")


def test_the_draft_body_is_the_review_template(world):
    project, m, log = world

    assert swarm.pr(project, m) == 0

    calls = log.read_text()
    for heading in ("## Outcome", "## Why now", "## Acceptance", "## Evidence", "## Size and leftovers", "## Rollback"):
        assert heading in calls, f"the repository's {heading} section is in the wave's body"
    assert "lane: null" in calls, "the repository's header keys are the renderer's"
    assert "Draft until the stage closes (FR-008)." in calls, "the wave's own line is kept"
    assert "Swarm run `r1`, wave `1`, tasks: T007." in calls, "the run, wave and tasks it already named are kept"


def test_without_the_review_template_the_wave_refuses(world):
    project, m, log = world
    (project / ".github" / "pull_request_template.md").unlink()

    with pytest.raises(swarm.SwarmError) as caught:
        swarm.pr(project, m)

    assert "pull_request_template.md" in str(caught.value)
    assert "pr create" not in log.read_text(), "nothing was opened"


def test_an_existing_pr_is_left_alone(world, monkeypatch):
    project, m, log = world
    monkeypatch.setenv("GH_MODE", "existing")

    assert swarm.pr(project, m) == 0

    calls = log.read_text()
    assert "pr create" not in calls, "a wave must not open a second PR"
    assert saved(project)["pr"]["number"] == 7


def test_ready_treats_already_ready_as_success(world):
    project, m, log = world

    assert swarm.pr(project, m, ready=True) == 0

    assert "pr ready feat" in log.read_text()
    assert saved(project)["pr"]["draft"] is False


def test_ready_reports_a_real_failure(world, monkeypatch):
    project, m, _log = world
    monkeypatch.setenv("GH_MODE", "ready-fails")

    with pytest.raises(swarm.SwarmError, match="cannot mark ready"):
        swarm.pr(project, m, ready=True)


def test_the_cli_opens_the_draft(world):
    project, _m, log = world

    done = subprocess.run([sys.executable, "-m", "dkify", "swarm", "pr", "--run", "r1"], cwd=project,
                          env={**os.environ, "DKIFY_HOME": str(project / "home")}, capture_output=True, text=True,
                          timeout=180)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "draft PR for feat" in done.stdout
    assert "pr create --draft" in log.read_text()


def test_mark_ready_is_skipped_without_gh(world, tmp_path, monkeypatch):
    project, _m, _log = world
    empty = tmp_path / "no-gh"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))

    status, detail = swarm.mark_ready(project, "feat")

    assert status == "skipped" and "gh is not on PATH" in detail


def test_mark_ready_counts_already_ready_as_done(world):
    project, _m, log = world

    status, _detail = swarm.mark_ready(project, "feat")

    assert status == "already ready", "gh exits non-zero for an already-ready PR; that is success here"
    assert "pr ready feat" in log.read_text()


def test_mark_ready_raises_on_a_real_failure(world, monkeypatch):
    project, _m, _log = world
    monkeypatch.setenv("GH_MODE", "ready-fails")

    with pytest.raises(swarm.SwarmError, match="cannot mark ready"):
        swarm.mark_ready(project, "feat")
