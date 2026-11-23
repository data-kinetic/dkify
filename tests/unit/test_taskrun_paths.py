"""#970: a project inside a git subtree names its own paths. The changed set a row is checked against must be
project-relative — the git root's `packages/pkg/src/a.py` never matches the row's `src/a.py`, so verify reported
"0 changed file(s)" and left the real files "outside T001's declared paths"."""

from __future__ import annotations

import subprocess
from pathlib import Path

from dkify import gates, taskrun


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def test_changed_paths_are_project_relative_in_a_subtree(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    sub = root / "packages" / "pkg"
    (sub / "src").mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    (sub / "src" / "a.py").write_text("x = 1\n")
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-qm", "init")
    pre = git(root, "rev-parse", "HEAD")
    (sub / "src" / "a.py").write_text("x = 2\n")

    changes = taskrun.changes(sub, {"pre_sha": pre, "untracked": [], "dirty": {}}, ["src/a.py"], "new")
    assert changes.files == ["src/a.py"] and changes.tracked == ["src/a.py"]
    assert gates.working_changes(sub, pre) == ["src/a.py"]
