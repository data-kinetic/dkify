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


def test_a_lane_names_what_the_lead_checkout_already_changed(tmp_path: Path, monkeypatch) -> None:
    """#840: a worker's relative paths resolved against the lead checkout, and the work landed where nothing verifies."""
    import json

    from dkify import paths, runlog

    lead = tmp_path / "lead"
    (lead / "src").mkdir(parents=True)
    git(lead, "init", "-q", "-b", "main")
    (lead / "src" / "a.py").write_text("x = 1\n")
    git(lead, "add", "-A")
    git(lead, "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-qm", "base")
    base = git(lead, "rev-parse", "HEAD")
    (lead / "src" / "a.py").write_text("x = 2\n")  # the lead's own uncommitted change
    run_log = runlog.runs_dir(lead) / "r1"
    run_log.mkdir(parents=True)
    (run_log / "swarm.json").write_text(json.dumps({"run": "r1", "base": base, "status": "prepared", "tasks": ["T1"]}))
    monkeypatch.setenv("DKIFY_SWARM_RUN", "r1")
    monkeypatch.setattr(paths, "connection_root", lambda p: lead)
    lane = tmp_path / "lane"
    lane.mkdir()
    assert taskrun.lead_edits(lane, ["src/a.py", "src/b.py"]) == ["src/a.py"]
    monkeypatch.delenv("DKIFY_SWARM_RUN")
    assert taskrun.lead_edits(lane, ["src/a.py"]) == []  # outside a swarm lane there is no lead to compare with


def test_an_omp_session_that_also_carries_claudecode_is_recorded_as_omp(monkeypatch) -> None:
    """#974: an attempt run by omp was attributed to claude because the shell carried both agents' variables."""
    monkeypatch.delenv("DKIFY_AGENT", raising=False)
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("OMP_SESSION_ID", "01a1b380")
    assert taskrun.detect_agent() == "omp"
    monkeypatch.delenv("OMP_SESSION_ID")
    assert taskrun.detect_agent() == "claude"


def test_a_features_build_record_is_never_the_tasks_to_commit(tmp_path: Path) -> None:
    """#936: two concurrent verifies both committed `memory/build.json`, so their merges conflicted on it."""
    root = tmp_path / "repo"
    (root / ".dk" / "specs" / "001-demo" / "memory").mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    (root / ".dk" / "specs" / "001-demo" / "memory" / "build.json").write_text("{}\n")
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-qm", "setup")
    pre = git(root, "rev-parse", "HEAD")
    record = ".dk/specs/001-demo/memory/build.json"
    (root / record).write_text('{"attempt": 2}\n')
    changes = taskrun.changes(root, {"pre_sha": pre, "untracked": [], "dirty": {}}, [record], "new")
    assert record in changes.touched and changes.files == []


def test_a_parallel_tick_merges_instead_of_conflicting(tmp_path: Path) -> None:
    """#936: two tasks ticking their own row each rewrote `tasks.md`; the scaffold marks it union-mergeable."""
    import subprocess

    from dkify import scaffold

    root = tmp_path / "p"
    root.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
    scaffold.init(root, ["claude"])
    attrs = (root / ".gitattributes").read_text()
    assert ".dk/specs/*/tasks.md merge=union" in attrs
