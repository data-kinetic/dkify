"""create-new-feature.sh and the feature branch (#245).

`git checkout -b … || git checkout … || true` meant a branch that could be neither
created nor switched to was ignored: the spec was written to whatever branch was checked
out, silently. And there was no way to keep the spec on the current branch.
"""

import json
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "templates" / "scripts" / "create-new-feature.sh"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                          check=True).stdout.strip()


def _repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@e")
    _git(tmp_path, "config", "user.name", "T")
    (tmp_path / "README.md").write_text("hi\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "init")
    return tmp_path


def _run(cwd: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(SCRIPT), "--json", "--short-name", "x", *extra, "brief"],
                          cwd=cwd, capture_output=True, text=True)


def _payload(result: subprocess.CompletedProcess) -> dict:
    return json.loads(result.stdout[result.stdout.index("{"):])


def test_a_new_feature_gets_its_own_branch(tmp_path):
    repo = _repo(tmp_path)
    result = _run(repo)
    assert result.returncode == 0, result.stderr
    assert _git(repo, "branch", "--show-current") == "feature/001-x"
    assert _payload(result)["BRANCH_NAME"] == "feature/001-x"


def test_no_branch_keeps_the_spec_on_the_current_branch(tmp_path):
    repo = _repo(tmp_path)
    _git(repo, "checkout", "-q", "-b", "feat/agent-build")
    result = _run(repo, "--no-branch")
    assert result.returncode == 0, result.stderr
    assert _git(repo, "branch", "--show-current") == "feat/agent-build"
    assert (repo / ".dk" / "specs" / "001-x" / "spec.md").is_file()
    assert _payload(result)["BRANCH_NAME"] == "feat/agent-build"
    assert "feature/001-x" not in _git(repo, "branch", "--list")


def test_a_branch_that_cannot_be_reached_stops_before_writing_anything(tmp_path):
    """The branch exists but is checked out in another worktree, so it can be neither
    created nor switched to. That used to be ignored; now it is an error, and no spec is
    written onto the wrong branch."""
    repo = _repo(tmp_path)
    _git(repo, "branch", "feature/001-x")
    _git(repo, "worktree", "add", "-q", str(tmp_path.parent / f"{tmp_path.name}-wt"),
         "feature/001-x")

    result = _run(repo)

    assert result.returncode != 0
    assert "feature/001-x" in result.stderr and "--no-branch" in result.stderr
    assert _git(repo, "branch", "--show-current") == "main"
    assert not (repo / ".dk" / "specs" / "001-x").exists()


def test_outside_a_git_repository_the_feature_is_still_created(tmp_path):
    result = _run(tmp_path)
    assert result.returncode == 0, result.stderr
    assert (tmp_path / ".dk" / "specs" / "001-x" / "spec.md").is_file()
