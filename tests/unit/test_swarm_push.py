"""`dkify swarm push`: one push per wave, from the merged head (FR-007).

The refusals matter as much as the push: a remote that receives a dirty tree or a wave that never merged is worse than
a remote one run behind.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from dkify import swarm


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=T", *args], cwd=cwd,
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def world(tmp_path):
    """A project on `feat` with one commit, and a bare remote it can push to."""
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
    project = tmp_path / "project"
    project.mkdir()
    (project / ".dk").mkdir()
    (project / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    (project / ".gitignore").write_text(".dk/runs/\n")  # the manifest lives there and is not work in the way
    git(project, "init", "-q", "--initial-branch=feat")
    (project / "a.txt").write_text("one\n")
    git(project, "add", "-A")
    git(project, "commit", "-qm", "base")
    git(project, "remote", "add", "origin", str(remote))
    return project, remote


def manifest(project: Path, *, status: str = "merged", branch: str = "feat") -> dict:
    m = {"schema": "dk.swarm-run.v1", "run": "r1", "feature": "006-replay-under-six", "wave": "1",
         "lead_branch": branch, "status": status}
    from dkify import config

    m["full_gates"] = {"head": git(project, "rev-parse", "HEAD").strip(), "verdict": "pass",
                       "identity": swarm.verification_identity(project, config.load(project)[0])}
    swarm.save_manifest(project, m)
    return m


def remote_head(remote: Path, branch: str = "feat") -> str:
    """Empty when the remote has no such branch: `rev-parse` echoes the argument otherwise, which reads as a success."""
    done = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], cwd=remote,
                          capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else ""


def test_one_push_sends_the_merged_head(world):
    project, remote = world
    m = manifest(project)
    head = git(project, "rev-parse", "HEAD")

    assert swarm.push(project, m) == 0

    assert remote_head(remote) == head, "the wave's head is on the remote"
    saved = json.loads((project / ".dk" / "runs" / "r1" / "swarm.json").read_text())
    assert saved["pushed"]["sha"] == head and saved["pushed"]["branch"] == "feat"


def test_a_dirty_tree_refuses_before_anything_leaves(world):
    project, remote = world
    m = manifest(project)
    (project / "half-finished.txt").write_text("not committed\n")

    with pytest.raises(swarm.SwarmError, match="uncommitted or untracked"):
        swarm.push(project, m)

    assert remote_head(remote) == "", "nothing may reach the remote from a dirty tree"


def test_the_wrong_branch_refuses(world):
    project, _remote = world
    m = manifest(project, branch="somewhere-else")

    with pytest.raises(swarm.SwarmError, match="somewhere-else, but feat"):
        swarm.push(project, m)


def test_a_wave_that_did_not_merge_refuses(world):
    project, remote = world
    m = manifest(project, status="prepared")

    with pytest.raises(swarm.SwarmError, match="merge the wave first"):
        swarm.push(project, m)

    assert remote_head(remote) == ""


def test_the_cli_pushes_the_run(world):
    project, remote = world
    manifest(project)
    head = git(project, "rev-parse", "HEAD")

    done = subprocess.run([sys.executable, "-m", "dkify", "swarm", "push", "--run", "r1"], cwd=project,
                          env={**os.environ, "DKIFY_HOME": str(project / "home")}, capture_output=True, text=True,
                          timeout=180)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "one push for the wave" in done.stdout
    assert remote_head(remote) == head


def test_policy_or_build_drift_prevents_push(world):
    project, remote = world
    m = manifest(project)
    m["full_gates"]["identity"] = "0" * 64
    with pytest.raises(swarm.SwarmError, match="configuration or build"):
        swarm.push(project, m)
    assert not remote_head(remote)


def test_unverified_push_is_refused(world):
    project, remote = world
    with pytest.raises(swarm.SwarmError, match="unverified"):
        swarm.push(project, manifest(project, status="unverified"))
    assert not remote_head(remote)


def test_merge_refreshes_invalidated_receipt_before_push(world):
    project, remote = world
    m = manifest(project)
    head = git(project, "rev-parse", "HEAD").strip()
    m.update(tasks=["T001"], base=head)
    identity = m["full_gates"]["identity"]
    m["full_gates"]["identity"] = "old"
    swarm.save_manifest(project, m)
    with pytest.raises(swarm.SwarmError, match="swarm merge"):
        swarm.push(project, m)
    assert swarm.merge(project, m) == 0
    assert m["full_gates"]["identity"] == identity
    assert m["full_gates"]["head"] == head
    assert swarm.push(project, m) == 0 and remote_head(remote) == head
