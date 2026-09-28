"""Second live incident: dkd's `grep` was plain `grep -rn`, capped at 200 matching
LINES. A matching line inside a `.transcript.jsonl` file is a whole JSON telemetry
event — tens of KB — so 200 of those is megabytes (one task cost $1.81 / 883k prompt
tokens this way). Two fixes on top of the directory exclusions and the whole-result cap:

1. Each matching line is truncated independently (`GREP_LINE_MAX_CHARS`), so one huge
   line cannot dominate the result even before the 200-line/20k-char caps apply.
2. Inside a git repo, `grep` prefers a `.gitignore`-aware search (`git grep -n
   --untracked`) over a bare recursive walk, falling back to the walk otherwise. The
   explicit exclusion list still applies to its output either way.

Fix round 1 (review): `git grep -E` on macOS (Homebrew git 2.52) silently matches
NOTHING for `\\b`/`\\w`/`\\s`/`\\S` (and `\\<`/`\\>`) — false evidence of absence for a
verify task. `grep()` now prefers `git grep -P` when this git supports it (probed once,
cached), and routes a PCRE-only pattern to the plain walk when it does not.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from dkd.agent.tools import GREP_LINE_MAX_CHARS, ToolContext, _needs_perl_regex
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


# --- fix round 1, item 1: \b, \w, \s, \S must actually match in a git repo ----------


def test_pcre_escapes_match_via_git_grep(tmp_path: Path) -> None:
    """The exact regression: `git grep -E` on macOS silently drops these, which would
    give a verify task false evidence of absence."""
    _init_repo(tmp_path)
    (tmp_path / "f.txt").write_text("hi there foo_bar x = 5\n")
    _git(tmp_path, "add", "f.txt")
    _git(tmp_path, "commit", "-q", "-m", "init")

    ctx = _ctx(tmp_path)
    assert ctx._git_grep_perl_supported() is True, "this test needs a -P-capable git"
    for pattern in (r"\bfoo_bar\b", r"\w+_bar", r"x\s+=", r"\S+"):
        out = ctx.grep(pattern, ".")
        assert out != "(no matches)", f"{pattern!r} should have matched f.txt"
        assert "f.txt" in out, pattern


def test_needs_perl_regex_detects_pcre_only_escapes() -> None:
    for pattern in (r"\bfoo\b", r"\w+", r"\s+", r"\S+", r"\B", r"\W", r"\<word", r"word\>"):
        assert _needs_perl_regex(pattern), pattern
    for pattern in ("plain", r"a.*b", r"[a-z]+", r"^start", r"end$", r"a{2,3}"):
        assert not _needs_perl_regex(pattern), pattern


def test_a_pcre_only_pattern_falls_back_to_the_plain_walk_when_git_lacks_dash_p(
    tmp_path: Path, monkeypatch
) -> None:
    """Without `-P` support, `\\b` must never reach `git grep -E` (silent false
    negative) — route it to the plain walk instead, which uses GNU/BSD grep's own `-E`
    (word-boundary support there is fine; this project's own `grep -E` already relies on
    it elsewhere)."""
    from dkd.agent import tools as tools_mod

    _init_repo(tmp_path)
    (tmp_path / "f.txt").write_text("hi there foo_bar\n")
    _git(tmp_path, "add", "f.txt")
    _git(tmp_path, "commit", "-q", "-m", "init")

    ctx = _ctx(tmp_path)
    monkeypatch.setattr(tools_mod.ToolContext, "_git_grep_perl_supported", lambda self: False)
    calls: list[list[str]] = []
    real_run = subprocess.run

    def spy(cmd, *a, **kw):
        calls.append(cmd)
        return real_run(cmd, *a, **kw)

    monkeypatch.setattr(tools_mod.subprocess, "run", spy)
    out = ctx.grep(r"\bfoo_bar\b", ".")
    assert "f.txt" in out
    assert not any(c[0] == "git" and "grep" in c for c in calls), calls


# --- fix round 1, item 2: case-insensitive filesystem cannot bypass the exclusion ----


def test_read_file_case_insensitive_bypass_is_still_excluded(tmp_path: Path) -> None:
    from dkd.agent.tools import EXCLUDED_PATH_MESSAGE

    (tmp_path / ".dk/telemetry/runs").mkdir(parents=True)
    (tmp_path / ".dk/telemetry/runs/abc.json").write_text("secret run data\n")
    ctx = _ctx(tmp_path)
    # Mixed/upper case spelling of a path that is, on a case-insensitive filesystem
    # (macOS default), the SAME on-disk file as `.dk/telemetry/runs/abc.json`.
    assert ctx.read_file(".DK/Telemetry/Runs/abc.json") == EXCLUDED_PATH_MESSAGE


def test_walk_pruning_is_case_insensitive(tmp_path: Path) -> None:
    (tmp_path / ".dk/Telemetry/runs").mkdir(parents=True)
    (tmp_path / ".dk/Telemetry/runs/abc.transcript.jsonl").write_text("NEEDLE\n")
    (tmp_path / "src").mkdir()
    (tmp_path / "src/real.py").write_text("NEEDLE\n")
    ctx = _ctx(tmp_path)
    out = ctx.grep("NEEDLE", ".")
    assert "src/real.py" in out
    assert "telemetry" not in out.lower()


# --- fix round 1, item 3: git grep excludes by pathspec, not only output filtering --


def test_git_grep_passes_exclude_pathspecs(tmp_path: Path, monkeypatch) -> None:
    from dkd.agent import tools as tools_mod

    _init_repo(tmp_path)
    (tmp_path / "f.txt").write_text("NEEDLE\n")
    _git(tmp_path, "add", "f.txt")
    _git(tmp_path, "commit", "-q", "-m", "init")

    ctx = _ctx(tmp_path)
    seen: list[list[str]] = []
    real_run = subprocess.run

    def spy(cmd, *a, **kw):
        if len(cmd) > 2 and cmd[0] == "git" and "grep" in cmd:
            seen.append(cmd)
        return real_run(cmd, *a, **kw)

    monkeypatch.setattr(tools_mod.subprocess, "run", spy)
    ctx.grep("NEEDLE", ".")
    assert seen, "expected a git grep invocation"
    argv = seen[-1]
    assert ":(exclude).dk/telemetry" in argv
    assert ":(exclude).dk/runs" in argv
    assert ":(exclude).dk/.venv" in argv
    assert ":(exclude).dk/distributor/.venv" in argv
    assert any("node_modules" in a for a in argv)


def test_git_grep_times_out_falls_back_to_plain_walk(tmp_path: Path, monkeypatch) -> None:
    from dkd.agent import tools as tools_mod

    _init_repo(tmp_path)
    (tmp_path / "f.txt").write_text("NEEDLE\n")
    _git(tmp_path, "add", "f.txt")
    _git(tmp_path, "commit", "-q", "-m", "init")

    ctx = _ctx(tmp_path)
    real_run = subprocess.run

    def flaky(cmd, *a, **kw):
        if len(cmd) > 2 and cmd[0] == "git" and "grep" in cmd:
            raise subprocess.TimeoutExpired(cmd=cmd, timeout=30)
        return real_run(cmd, *a, **kw)

    monkeypatch.setattr(tools_mod.subprocess, "run", flaky)
    out = ctx.grep("NEEDLE", ".")
    assert "f.txt" in out


# --- fix round 1, item 4: a symlinked file into an excluded dir is still excluded ---


def test_plain_walk_grep_does_not_follow_a_symlink_into_an_excluded_dir(tmp_path: Path) -> None:
    telemetry = tmp_path / ".dk/telemetry/runs"
    telemetry.mkdir(parents=True)
    (telemetry / "abc.json").write_text("NEEDLE in telemetry\n")
    (tmp_path / "src").mkdir()
    (tmp_path / "src/link.json").symlink_to(telemetry / "abc.json")
    (tmp_path / "src/real.py").write_text("NEEDLE in real code\n")

    ctx = _ctx(tmp_path)
    assert not (tmp_path / ".git").exists()  # exercises the plain walk
    out = ctx.grep("NEEDLE", ".")
    assert "real.py" in out
    assert "link.json" not in out
