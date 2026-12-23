"""Black-box: what `dkify feature rename` (v3.9's, extended by 739) leaves undone, on one example repository (#705). It plants
three quoted facts: a captured fixture, a command in a quickstart and a changelog line that records the branch a script
made. A plain find-and-replace changes all three; the rename must not."""

from __future__ import annotations

import json
import re
import shlex
from pathlib import Path

import pytest
from test_task_loop import Repo, sh

OLD, NEW = "003-team-reports", "004-team-reports"
DIR, NEWDIR = f".dk/specs/{OLD}", f".dk/specs/{NEW}"
TITLE = "probe: board comment (feature 003)"
FIXTURE = "tests/fixtures/reports/board-comment-rpc.json"
FIXTURE_TEXT = f'{{"title": "{TITLE}", "spec": "{DIR}/"}}\n'
COMMAND = f'board card create --title "{TITLE}"'
BRANCH_LINE = f"- 2026-10-13 the script made the branch `feature/{OLD}`."
CONFIG = 'agents = ["claude"]\nattribution = "dkify"\n\n[gates]\npreset = "none"\n'
COMMIT = f'git commit -m "docs({NEW}): rename feature {OLD} to {NEW}" -- {DIR} {NEWDIR}'


def red(row: str, why: str):
    return pytest.mark.xfail(strict=True, raises=AssertionError, reason=f"red until {row}: {why}")

FILES = {
    f"{DIR}/spec.md": f"# Feature specification: team reports\n\n**Feature**: `{OLD}`   **Branch**: `{OLD}`\n",
    f"{DIR}/plan.md": f"# Implementation plan: team reports\n\n**Feature**: `{OLD}`   **Spec**: `spec.md`\n",
    f"{DIR}/tasks.md": f"# Tasks: {OLD}\n\n## Phase 1\n\n- [ ] T001 One — `{DIR}/research/one.md`\n",
    f"{DIR}/memory/context.md": f"# Feature memory: {OLD}\n",
    f"{DIR}/memory/changelog.md": f"# Changelog: {OLD}\n\n{BRANCH_LINE}\n",
    f"{DIR}/memory/auto.json": f'{{\n  "feature": "{OLD}"\n}}\n',
    f"{DIR}/quickstart.md": f"# Quickstart: {OLD}\n\nRun it:\n\n```bash\n{COMMAND}\n```\n",
}
OUTSIDE = {
    FIXTURE: FIXTURE_TEXT,
    "docs/notes.md": f"See `{DIR}/plan.md` for the plan.\n",
    "src/app.py": f'# see {DIR}/plan.md\nPLAN = "{DIR}/plan.md"\n',
    ".dk/specs/001-other/memory/context.md": f"# Feature memory: 001-other\n\nSee {DIR}/spec.md for the reports.\n",
}


def rename_repo(tmp_path: Path, *, committed: bool = True) -> Repo:
    root = tmp_path / "proj"
    root.mkdir(parents=True)
    repo = Repo(root, tmp_path / "home")
    repo.git("init", "-q", "-b", "main")
    repo.git("config", "user.name", "Test")
    repo.git("config", "user.email", "test@example.com")
    repo.git("config", "commit.gpgsign", "false")
    repo.dk("init", ".", "--agents", "claude", expect=0)
    (root / ".dk/config.toml").write_text(CONFIG)
    for rel, text in OUTSIDE.items():
        repo.write(rel, text)
    repo.commit_all("setup")
    for rel, text in FILES.items():
        repo.write(rel, text)
    if committed:
        repo.commit_all("feature 003")
    repo.git("switch", "-q", "-c", OLD)
    return repo


def read(repo: Repo, rel: str) -> str:
    return (repo.root / rel).read_text()


def groups(out: str) -> dict[str, list[str]]:
    """The human report's groups: a two-space `fixtures|tests|docs|code` header, then four-space `path:line: text` hits."""
    found: dict[str, list[str]] = {}
    current = None
    for line in out.splitlines():
        if line.strip() in ("fixtures", "tests", "docs", "code") and line.startswith("  ") and not line.startswith("   "):
            current = found.setdefault(line.strip(), [])
        elif current is not None and line.startswith("    "):
            current.append(line.strip())
        elif not line.startswith(" "):
            current = None
    return found


def has_hit(hits: list[str], path: str, line: int, text: str) -> bool:
    return f"{path}:{line}: {text}" in hits


def json_result(repo: Repo, *argv: str) -> dict:
    out = repo.dk("--json", *argv, expect=0).stdout
    return [json.loads(line) for line in out.splitlines() if line.startswith("{")][-1]


def test_quoted_history_stays(tmp_path: Path) -> None:
    """v3.9's rename rewrites only the folder's own Markdown, so the three planted facts and everything outside the folder stay."""
    repo = rename_repo(tmp_path)
    repo.dk("feature", "rename", OLD, NEW, expect=0)
    assert (repo.root / NEWDIR).is_dir() and not (repo.root / DIR).exists()
    assert read(repo, FIXTURE) == FIXTURE_TEXT
    assert COMMAND in read(repo, f"{NEWDIR}/quickstart.md").splitlines()
    assert BRANCH_LINE in read(repo, f"{NEWDIR}/memory/changelog.md").splitlines()
    touched = repo.git("diff", "--name-only", "--no-renames", "HEAD").split()
    assert touched and all(name.startswith((f"{DIR}/", f"{NEWDIR}/")) for name in touched), touched


def test_headers_follow_in_the_template_form(tmp_path: Path) -> None:
    repo = rename_repo(tmp_path)
    repo.dk("feature", "rename", OLD, NEW, expect=0)
    for name in ("tasks.md", "memory/context.md", "memory/changelog.md", "quickstart.md"):  # the files whose title names the feature
        assert read(repo, f"{NEWDIR}/{name}").splitlines()[0].endswith(NEW), name
    assert f"**Feature**: `{NEW}`   **Branch**: `{OLD}`" in read(repo, f"{NEWDIR}/spec.md")
    assert f"**Feature**: `{NEW}`" in read(repo, f"{NEWDIR}/plan.md")


def test_every_other_match_is_listed_by_group(tmp_path: Path) -> None:
    repo = rename_repo(tmp_path)
    repo.write("scratch.md", f"untracked, outside: {DIR}/plan.md\n")
    out = repo.dk("feature", "rename", OLD, NEW, expect=0).stdout
    assert "left as they are" in out
    found = groups(out)
    assert has_hit(found.get("fixtures", []), FIXTURE, 1, FIXTURE_TEXT.strip())
    assert has_hit(found.get("docs", []), f"{NEWDIR}/quickstart.md", 6, COMMAND)
    assert has_hit(found.get("docs", []), f"{NEWDIR}/memory/changelog.md", 3, BRANCH_LINE)
    assert has_hit(found.get("docs", []), "docs/notes.md", 1, f"See `{DIR}/plan.md` for the plan.")
    assert has_hit(found.get("docs", []), "scratch.md", 1, f"untracked, outside: {DIR}/plan.md")
    assert has_hit(found.get("code", []), "src/app.py", 1, f"# see {DIR}/plan.md")
    assert has_hit(found.get("code", []), "src/app.py", 2, f'PLAN = "{DIR}/plan.md"')
    repo2 = rename_repo(tmp_path / "again")
    result = json_result(repo2, "feature", "rename", OLD, NEW)
    assert set(result.get("matches", {})) == {"fixtures", "tests", "docs", "code"}
    [hit] = result["matches"]["fixtures"]
    assert hit == {"path": FIXTURE, "line": 1, "text": FIXTURE_TEXT.strip()}


def test_branch_is_left_alone_and_the_commands_are_printed(tmp_path: Path) -> None:
    repo = rename_repo(tmp_path)
    out = repo.dk("feature", "rename", OLD, NEW, expect=0).stdout
    assert repo.git("branch", "--show-current").strip() == OLD and not repo.git("branch", "--list", NEW).strip()
    commands = [COMMIT, f"git switch -c {NEW}", f"git push -u origin {NEW}"]
    assert all(command in out for command in commands), out
    result = json_result(rename_repo(tmp_path / "again"), "feature", "rename", OLD, NEW)
    assert result.get("branch") == OLD and result.get("commands") == commands


def test_printed_commands_commit_an_untracked_feature(tmp_path: Path) -> None:
    repo = rename_repo(tmp_path, committed=False)
    result = json_result(repo, "feature", "rename", OLD, NEW)
    for command in result["commands"]:
        argv = shlex.split(command)
        if argv[:2] in (["git", "add"], ["git", "commit"]):
            repo.git(*argv[1:])
    assert f"{NEWDIR}/spec.md" in repo.git("ls-files").splitlines()
    assert not repo.git("status", "--porcelain", "--", DIR, NEWDIR).strip()


def test_a_number_keeps_the_slug(tmp_path: Path) -> None:
    repo = rename_repo(tmp_path)
    repo.dk("feature", "rename", "003", "004", expect=0)
    assert (repo.root / NEWDIR).is_dir(), sorted(p.name for p in (repo.root / ".dk/specs").iterdir())


def test_a_taken_number_is_refused_naming_the_next_free(tmp_path: Path) -> None:
    repo = rename_repo(tmp_path)
    bare = tmp_path / "origin.git"
    sh(tmp_path, "git", "init", "-q", "--bare", str(bare))
    repo.git("remote", "add", "origin", str(bare))
    repo.git("switch", "-q", "-c", "topic/x", "main")
    repo.write(".dk/specs/004-elsewhere/spec.md", "# Spec\n")
    repo.commit_all("a spec on another branch")
    repo.git("push", "-q", "origin", "topic/x")
    repo.git("fetch", "-q", "origin")
    repo.git("switch", "-q", OLD)
    before = (repo.git("status", "--porcelain"), repo.git("ls-files", "-s"), repo.head())
    out = repo.dk("feature", "rename", OLD, NEW, expect=1)
    assert "number 004 is taken (a branch, the specs on a branch, or another worktree use it); the next free number is 005" \
        in out.stdout + out.stderr
    assert (repo.git("status", "--porcelain"), repo.git("ls-files", "-s"), repo.head()) == before
    assert (repo.root / DIR).is_dir() and not (repo.root / NEWDIR).exists()


def test_a_find_and_replace_would_break_these(tmp_path: Path) -> None:
    """The planted violation's control: a plain replacement of the name and of `feature 003` changes all three
    quoted facts, so a rename that rewrites more than the structural references fails the tests above."""
    repo = rename_repo(tmp_path)
    for path in sh(repo.root, "git", "ls-files").split():
        text = (repo.root / path).read_text()
        (repo.root / path).write_text(text.replace(OLD, NEW).replace("feature 003", "feature 004"))
    assert read(repo, FIXTURE) != FIXTURE_TEXT
    assert COMMAND not in read(repo, f"{DIR}/quickstart.md").splitlines()
    assert BRANCH_LINE not in read(repo, f"{DIR}/memory/changelog.md").splitlines()
