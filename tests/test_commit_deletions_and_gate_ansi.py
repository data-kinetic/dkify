"""Two DK-OS-v3 Stage 1 failures (batch 11).

1. A task that `git rm`s files (a "replace X with Y" task) failed at commit: the engine
   ran `git add -- <declared paths>`, and a path already staged as deleted matches
   nothing, so git refused the whole add and correct work was recorded `failed`.
2. A gate's test-count policy read 0 under FORCE_COLOR: Vitest/pytest print
   `\\x1b[32m6 passed`, and there is no word boundary between `m` and `6`.
"""

import subprocess
from pathlib import Path

from dkify.pipeline import gitops
from dkify.pipeline.gates import GateSpec, run_gate


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True,
                          check=True).stdout.strip()


def _repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@e")
    _git(tmp_path, "config", "user.name", "T")
    (tmp_path / "old.py").write_text("a\n")
    (tmp_path / "gone.py").write_text("b\n")
    (tmp_path / "keep.txt").write_text("k\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "base")
    return tmp_path


def test_a_task_that_git_rms_files_commits_the_deletions(tmp_path):
    repo = _repo(tmp_path)
    _git(repo, "rm", "-q", "old.py")          # staged deletion (the T021 case)
    (repo / "gone.py").unlink()               # unstaged deletion
    (repo / "new.ts").write_text("n\n")        # the replacement

    sha = gitops.commit(repo, "replace", author="Dkify by Data Kinetic <dkify@datakinetic.com>",
                        paths=["old.py", "gone.py", "new.ts"])

    assert sha is not None
    changed = _git(repo, "show", "--name-status", "--format=", "HEAD").splitlines()
    assert sorted(changed) == ["A\tnew.ts", "D\tgone.py", "D\told.py"]
    assert _git(repo, "status", "--porcelain") == ""


def test_the_test_count_policy_reads_through_ansi_colour(tmp_path):
    gate = GateSpec(name="unit", min_tests=1,
                    command=r"printf '\033[32m6 passed\033[39m\n'")
    result = run_gate(gate, tmp_path)
    assert result.exit_code == 0, result.stderr_tail


def test_a_new_dangling_symlink_is_committed(tmp_path):
    """#381 review: `exists()` is false for a dangling symlink, which dropped it from the
    add and failed the whole commit the same way a staged deletion did."""
    repo = _repo(tmp_path)
    (repo / "link").symlink_to("does-not-exist")
    sha = gitops.commit(repo, "link", author="Dkify by Data Kinetic <dkify@datakinetic.com>",
                        paths=["link"])
    assert sha is not None
    assert _git(repo, "show", "--name-status", "--format=", "HEAD") == "A\tlink"
