"""Build provenance survives archives/worktrees without trusting changed bytes. [NOLOG]"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def stamp(root: Path, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(root / "scripts/stamp-build.py"), *args],
        capture_output=True, text=True, env=env,
    )


@pytest.fixture
def checkout(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    for name in (".dockerignore", "LICENSE", "README.md", "deploy/dkify/Dockerfile"):
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("fixture\n")
    (root / "pyproject.toml").write_text('[project]\nversion = "2.1.0"\n')
    (root / "scripts").mkdir()
    shutil.copy2(ROOT / "scripts/stamp-build.py", root / "scripts/stamp-build.py")
    for name in ("src/dkify/__init__.py", "templates/command.md", "schemas/test.json"):
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("fixture\n")
    (root / ".gitignore").write_text("src/dkify/_build.json\n**/__pycache__/\n*.pyc\n")
    git(root, "init", "--quiet")
    git(root, "add", ".")
    git(root, "-c", "user.name=Dkify by Data Kinetic", "-c", "user.email=dkify@datakinetic.com",
        "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Provenance test fixture")
    return root


def archive(root: Path, target: Path) -> Path:
    target.mkdir()
    tar = target.parent / "source.tar"
    subprocess.run(["git", "-C", str(root), "archive", "--format=tar", "HEAD", "-o", str(tar)], check=True)
    with tarfile.open(tar) as source:
        source.extractall(target, filter="data")
    shutil.copy2(root / "src/dkify/_build.json", target / "src/dkify/_build.json")
    return target


def test_clean_checkout_stamps_and_exact_archive_verifies_without_git(checkout, tmp_path):
    sha = git(checkout, "rev-parse", "HEAD")
    assert stamp(checkout, "--sha", sha).returncode == 0
    context = archive(checkout, tmp_path / "archive")
    result = stamp(context, "--verify", "--sha", sha, env={**os.environ, "PATH": ""})
    assert result.returncode == 0, result.stderr
    marker = json.loads((context / "src/dkify/_build.json").read_text())
    assert marker["sha"] == sha and marker["source_digest"].startswith("sha256:")


def test_host_stamp_resolves_a_worktree_git_pointer(checkout, tmp_path):
    worktree = tmp_path / "worktree"
    git(checkout, "worktree", "add", "--detach", str(worktree), "HEAD")
    assert (worktree / ".git").is_file()
    sha = git(worktree, "rev-parse", "HEAD")
    assert stamp(worktree, "--sha", sha).returncode == 0
    context = archive(worktree, tmp_path / "archive")
    assert stamp(context, "--verify", "--sha", sha).returncode == 0


def test_explicit_sha_cannot_stamp_a_different_or_dirty_checkout(checkout):
    sha = git(checkout, "rev-parse", "HEAD")
    assert "does not match" in stamp(checkout, "--sha", "f" * 40).stderr
    (checkout / "src/dkify/__init__.py").write_text("unreviewed\n")
    assert "dirty source" in stamp(checkout, "--sha", sha).stderr


def test_untracked_packaged_inputs_cannot_claim_the_commit(checkout):
    (checkout / "src/dkify/untracked.py").write_text("unreviewed\n")
    result = stamp(checkout)
    assert result.returncode != 0 and "untracked" in result.stderr


@pytest.mark.parametrize("change", ["source", "version", "sha", "executable", "missing"])
def test_container_verification_rejects_changed_inputs_or_metadata(checkout, tmp_path, change):
    sha = git(checkout, "rev-parse", "HEAD")
    assert stamp(checkout).returncode == 0
    context = archive(checkout, tmp_path / "archive")
    if change == "source":
        (context / "src/dkify/__init__.py").write_text("changed after verification\n")
    elif change == "version":
        (context / "pyproject.toml").write_text('[project]\nversion = "0.0.0"\n')
    elif change == "executable":
        (context / "src/dkify/__init__.py").chmod(0o755)
    elif change == "missing":
        (context / "src/dkify/_build.json").unlink()
    else:
        sha = "f" * 40
    result = stamp(context, "--verify", "--sha", sha)
    assert result.returncode != 0 and "provenance" in result.stderr


def test_arbitrary_archive_cannot_mint_its_own_stamp(checkout, tmp_path):
    assert stamp(checkout).returncode == 0
    context = archive(checkout, tmp_path / "archive")
    result = stamp(context, "--sha", git(checkout, "rev-parse", "HEAD"))
    assert result.returncode != 0 and "Git checkout" in result.stderr


def test_pr_image_gate_cannot_publish_and_main_publishes_only_the_scanned_image():
    # BaseLoader preserves the YAML key "on" and expression strings.
    workflow = yaml.load((ROOT / ".github/workflows/build-runner.yaml").read_text(), Loader=yaml.BaseLoader)
    assert "pull_request" in workflow["on"]
    assert workflow["permissions"] == {"contents": "read"}
    build = workflow["jobs"]["build"]
    assert "permissions" not in build
    docker = next(step for step in build["steps"] if step.get("uses", "").startswith("docker/build-push-action@"))
    assert docker["with"]["push"] == "false" and docker["with"]["load"] == "true"
    checkout_step = build["steps"][0]
    assert checkout_step["with"] == {"ref": "${{ github.sha }}", "persist-credentials": "false"}
    scan = next(step for step in build["steps"] if step.get("uses", "").startswith("aquasecurity/trivy-action@"))
    assert scan["with"]["severity"] == "CRITICAL" and scan["with"]["exit-code"] == "1"
    assert not any("docker/login-action" in step.get("uses", "") for step in build["steps"])
    publish = workflow["jobs"]["publish"]
    assert publish["needs"] == "build"
    assert publish["if"] == "github.event_name != 'pull_request' && (github.ref == 'refs/heads/main' || startsWith(github.ref, 'refs/tags/v'))"
    assert workflow["on"]["push"]["tags"] == ["v*"]
    assert not any("build-push-action" in step.get("uses", "") for step in publish["steps"])
    assert 'docker push "$IMAGE:$SOURCE_SHA"' in publish["steps"][-1]["run"]
