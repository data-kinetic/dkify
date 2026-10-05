"""DKOSPLAT-64 (3.5 port): parallel work never loses memory entries; blocker ids stay task-scoped."""

from __future__ import annotations

import subprocess
from pathlib import Path

from dkify import swarm

try:  # the rule module (DKOSPLAT-61); on 3eb8210 the same object lived in taskrun, for the red run
    from dkify.attribution import Attribution
    NO_RULE = Attribution(trailer="", banned=())
except ImportError:
    from dkify.taskrun import Attribution
    NO_RULE = Attribution()

BLOCKERS = ".dk/specs/001-x/memory/blockers.md"


def _git(root: Path, *args: str) -> str:
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x.io", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x.io",
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"}
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True, env=env).stdout


def _lanes(tmp_path: Path, ours_tail: str, theirs_tail: str, base: str = "# Blockers\n") -> Path:
    root = tmp_path / "repo"
    (root / ".dk/specs/001-x/memory").mkdir(parents=True)
    (root / BLOCKERS).write_text(base)
    (root / ".dk/specs/001-x/tasks.md").write_text("- [ ] T010 a\n- [ ] T011 b\n")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    _git(root, "switch", "-q", "-c", "lane")
    (root / BLOCKERS).write_text(theirs_tail(base) if callable(theirs_tail) else base + theirs_tail)
    _git(root, "commit", "-qam", "lane T011")
    _git(root, "switch", "-q", "main")
    (root / BLOCKERS).write_text(ours_tail(base) if callable(ours_tail) else base + ours_tail)
    _git(root, "commit", "-qam", "lane T010 (merged first)")
    return root


def _merge(root: Path):
    m = {"wave": 1, "run": "R1"}
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x.io", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x.io"}
    return swarm.merge_lane(root, m, "T011", "lane", ".dk/specs/001-x/tasks.md", NO_RULE, env)


def test_two_lanes_appending_blockers_both_merge(tmp_path: Path) -> None:
    """Planted violation: on 3eb8210 the second lane came back `conflict` and was aborted."""
    root = _lanes(tmp_path, "\n## T010-B001 — a (2026-09-29)\n**Status**: Active\n",
                  "\n## T011-B001 — b (2026-09-29)\n**Status**: Active\n")
    state, sha, paths = _merge(root)
    assert state == "merged", paths
    text = (root / BLOCKERS).read_text()
    assert "## T010-B001 — a" in text and "## T011-B001 — b" in text and text.startswith("# Blockers\n")


def test_overlapping_edits_still_abort(tmp_path: Path) -> None:
    base = "# Blockers\n\n## T001-B001 — x\n**Status**: Active\n"
    root = _lanes(tmp_path, lambda b: b.replace("Active", "Resolved (ours)"),
                  lambda b: b.replace("Active", "Resolved (theirs)"), base=base)
    state, _, paths = _merge(root)
    assert state == "conflict" and paths == [BLOCKERS]
    assert "Resolved (ours)" in (root / BLOCKERS).read_text()  # the abort left our side as it was


def test_task_verify_renumbers_agent_written_blocker_ids(tmp_path: Path) -> None:
    """Planted violation: on 3eb8210 `task verify` committed `## B076` (a duplicate) and `## B077` as written."""
    import os
    import sys

    root = tmp_path / "proj"
    root.mkdir()
    env = {**os.environ, "DKIFY_HOME": str(tmp_path / "home"), "PYTHONDONTWRITEBYTECODE": "1",
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_AUTHOR_NAME": "t",
           "GIT_AUTHOR_EMAIL": "t@x.io", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x.io"}
    for key in ("VIRTUAL_ENV", "PYTHONPATH", "CLAUDECODE"):
        env.pop(key, None)
    dk = lambda *a: subprocess.run([sys.executable, "-m", "dkify", *a], cwd=root, env=env, capture_output=True, text=True)
    git = lambda *a: subprocess.run(["git", *a], cwd=root, env=env, check=True, capture_output=True, text=True).stdout
    git("init", "-q", "-b", "main")
    assert dk("init", ".", "--agents", "claude").returncode == 0
    (root / ".dk/config.toml").write_text((root / ".dk/config.toml").read_text()
                                          + '\n[gates]\npreset = "none"\nextra = [{ name = "ok", run = "true" }]\n')
    spec = root / ".dk/specs/001-demo"
    (spec / "memory").mkdir(parents=True)
    (spec / "tasks.md").write_text("## Phase 1 — Core\n\n- [ ] T005 Add a — `a.py`\n")
    (spec / "memory/blockers.md").write_text("# Blockers\n\n## B076 — old unscoped (2026-09-01)\n**Status**: Active\n")
    git("add", "-A")
    git("commit", "-q", "-m", "setup")
    assert dk("task", "begin", "T005", "--feature", "001-demo").returncode == 0
    (root / "a.py").write_text("a = 1\n")
    with (spec / "memory/blockers.md").open("a") as fh:
        fh.write("\n## B076 — duplicate id (2026-09-29)\n**Status**: Active\n\n## B077 — unscoped (2026-09-29)\n")
    done = dk("task", "verify", "T005", "--feature", "001-demo")
    assert done.returncode == 0, done.stdout + done.stderr
    committed = git("show", "HEAD:.dk/specs/001-demo/memory/blockers.md")
    assert "## B076 — old unscoped" in committed  # history is never rewritten
    assert "## T005-B001 — duplicate id" in committed and "## T005-B002 — unscoped" in committed
    assert "B076 renumbered to T005-B001" in done.stderr
