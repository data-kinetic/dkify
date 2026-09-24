"""Second live incident: dkd's `grep` was plain `grep -rn`, capped at 200 matching
LINES. A matching line inside a `.transcript.jsonl` file is a whole JSON telemetry
event — tens of KB — so 200 of those is megabytes (one task cost $1.81 / 883k prompt
tokens this way). Two fixes on top of the directory exclusions and the whole-result cap:

1. Each matching line is truncated independently (`GREP_LINE_MAX_CHARS`), so one huge
   line cannot dominate the result even before the 200-line/20k-char caps apply.
2. Inside a git repo, `grep` prefers a `.gitignore`-aware search (`git grep -n
   --untracked`) over a bare recursive walk, falling back to the walk otherwise. The
   explicit exclusion list still applies to its output either way.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from dkd.agent.tools import GREP_LINE_MAX_CHARS, ToolContext
from dkd.config import Sandbox


def _ctx(repo_root: Path) -> ToolContext:
    return ToolContext(repo_root=repo_root, sandbox=Sandbox(denylist_patterns=()))


def _git(repo_root: Path, *args: str) -> None:
    out = subprocess.run(["git", *args], cwd=repo_root, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr


def _init_repo(repo_root: Path) -> None:
    _git(repo_root, "init", "-q", "-b", "main")
    _git(repo_root, "config", "user.email", "t@e")
    _git(repo_root, "config", "user.name", "T")


# --- (d) a single huge matching line is truncated -----------------------------------


def test_a_single_huge_matching_line_is_truncated(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    huge_line = "NEEDLE " + ("x" * 50_000)
    (tmp_path / "big.jsonl").write_text(huge_line + "\n", encoding="utf-8")
    out = ctx.grep("NEEDLE", ".")
    lines = out.splitlines()
    assert len(lines) == 1
    assert len(lines[0]) <= GREP_LINE_MAX_CHARS + len("…[line truncated]")
    assert lines[0].endswith("…[line truncated]")


def test_a_short_matching_line_is_not_truncated(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    (tmp_path / "small.txt").write_text("NEEDLE here\n", encoding="utf-8")
    out = ctx.grep("NEEDLE", ".")
    assert out.endswith("small.txt:1:NEEDLE here")


# --- (e) prefer a .gitignore-aware search inside a git repo -------------------------


def test_git_grep_skips_gitignored_files(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    (tmp_path / ".gitignore").write_text("ignored.txt\n")
    (tmp_path / "ignored.txt").write_text("NEEDLE in an ignored file\n")
    (tmp_path / "tracked.txt").write_text("NEEDLE in a tracked file\n")
    _git(tmp_path, "add", "tracked.txt", ".gitignore")
    _git(tmp_path, "commit", "-q", "-m", "init")

    ctx = _ctx(tmp_path)
    out = ctx.grep("NEEDLE", ".")
    assert "tracked.txt" in out
    assert "ignored.txt" not in out


def test_git_grep_finds_untracked_but_not_ignored_files(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    (tmp_path / ".gitignore").write_text("ignored.txt\n")
    _git(tmp_path, "add", ".gitignore")
    _git(tmp_path, "commit", "-q", "-m", "init")
    # Never `git add`ed, and not gitignored — a brand-new file the task just wrote.
    (tmp_path / "new_untracked.txt").write_text("NEEDLE in a new file\n")

    ctx = _ctx(tmp_path)
    out = ctx.grep("NEEDLE", ".")
    assert "new_untracked.txt" in out


def test_git_grep_output_still_honors_the_explicit_exclusion_list(tmp_path: Path) -> None:
    """Not every project gitignores `.dk/telemetry` — the explicit exclusion list must
    still apply to a git-repo search's output, not just the fallback's."""
    _init_repo(tmp_path)
    (tmp_path / "src").mkdir()
    (tmp_path / "src/real.py").write_text("NEEDLE lives here\n")
    telemetry = tmp_path / ".dk/telemetry/runs"
    telemetry.mkdir(parents=True)
    (telemetry / "abc.transcript.jsonl").write_text('{"line": "NEEDLE too"}\n')
    # No .gitignore at all — both files are untracked-but-not-ignored from git's view.
    ctx = _ctx(tmp_path)
    out = ctx.grep("NEEDLE", ".")
    assert "src/real.py" in out
    assert "telemetry" not in out


def test_grep_falls_back_to_a_plain_walk_outside_a_git_repo(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("NEEDLE\n")
    ctx = _ctx(tmp_path)
    assert not (tmp_path / ".git").exists()
    out = ctx.grep("NEEDLE", ".")
    assert "a.txt" in out
