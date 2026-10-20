"""Black-box: `dkify feature rename` moves a feature and rewrites only what names its location, never the history
it quotes (#705). The repository plants three quoted facts: a captured fixture, a command in a quickstart and a
changelog line that records the branch a script made. A plain find-and-replace changes all three."""

from __future__ import annotations

import json
import re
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
RED = pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T007: `feature rename` does not exist yet")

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


@RED
def test_done_when_the_example_repository(tmp_path: Path) -> None:
    repo = rename_repo(tmp_path)
    before = repo.git("rev-list", "--count", "HEAD").strip()
    out = repo.dk("feature", "rename", OLD, NEW, expect=0).stdout
    assert not (repo.root / DIR).exists() and (repo.root / NEWDIR).is_dir()
    for name in ("spec.md", "plan.md", "tasks.md", "memory/context.md", "memory/changelog.md", "quickstart.md"):
        assert NEW in read(repo, f"{NEWDIR}/{name}").splitlines()[0]
    assert f"**Feature**: `{NEW}`   **Branch**: `{OLD}`" in read(repo, f"{NEWDIR}/spec.md")
    assert read(repo, FIXTURE) == FIXTURE_TEXT
    assert COMMAND in read(repo, f"{NEWDIR}/quickstart.md").splitlines()
    assert BRANCH_LINE in read(repo, f"{NEWDIR}/memory/changelog.md").splitlines()
    assert f"{FIXTURE}:1: " in out and f"{NEWDIR}/quickstart.md:6: {COMMAND}" in out
    assert f"{NEWDIR}/memory/changelog.md:3: {BRANCH_LINE}" in out
    assert out.index("\n  fixtures") < out.index("\n  docs")
    assert int(repo.git("rev-list", "--count", "HEAD").strip()) == int(before) + 1
    assert repo.git("log", "-1", "--format=%s").strip() == f"docs({NEW}): rename feature {OLD} to {NEW}"
    assert repo.git("log", "-1", "--format=%B").rstrip().endswith("Co-Authored-By: Dkify <dkify@datakinetic.com>")
    assert repo.git("log", "-1", "--format=%an <%ae>").strip() == "Dkify by Data Kinetic <dkify@datakinetic.com>"
    assert repo.git("status", "--porcelain").strip() == ""


@RED
def test_number_only_keeps_the_slug_and_none_takes_the_next_free(tmp_path: Path) -> None:
    repo = rename_repo(tmp_path)
    repo.dk("feature", "rename", "003", "004", expect=0)
    assert (repo.root / NEWDIR).is_dir() and not (repo.root / DIR).exists()
    repo.dk("feature", "rename", "004", expect=0)  # the old branch still holds 003; 004 is this folder's own
    assert (repo.root / ".dk/specs/005-team-reports").is_dir() and not (repo.root / NEWDIR).exists()
    assert "# Tasks: 005-team-reports" in read(repo, ".dk/specs/005-team-reports/tasks.md")


@RED
def test_paths_into_the_folder_follow_it(tmp_path: Path) -> None:
    repo = rename_repo(tmp_path)
    repo.write("scratch.md", f"untracked, outside: {DIR}/plan.md\n")
    repo.write(f"{DIR}/memory/build.json", f'{{"feature": "{OLD}", "plan": "{DIR}/plan.md"}}\n')
    out = repo.dk("feature", "rename", OLD, NEW, expect=0).stdout
    assert f"{NEWDIR}/research/one.md" in read(repo, f"{NEWDIR}/tasks.md")
    assert f"`{NEWDIR}/plan.md`" in read(repo, "docs/notes.md")
    assert read(repo, "src/app.py").splitlines() == [f"# see {NEWDIR}/plan.md", f'PLAN = "{DIR}/plan.md"']
    assert f'src/app.py:2: PLAN = "{DIR}/plan.md"  (quoted path)' in out
    assert f"{NEWDIR}/spec.md" in read(repo, ".dk/specs/001-other/memory/context.md")
    assert read(repo, "scratch.md") == f"untracked, outside: {DIR}/plan.md\n" and "scratch.md:1: " in out
    build = json.loads(read(repo, f"{NEWDIR}/memory/build.json"))
    assert build == {"feature": NEW, "plan": f"{NEWDIR}/plan.md"}
    assert not repo.git("ls-files", f"{NEWDIR}/memory/build.json").strip()  # still untracked
    assert repo.git("status", "--porcelain", "--untracked-files=no").strip() == ""


@RED
def test_a_folder_never_committed_moves_without_a_commit(tmp_path: Path) -> None:
    repo = rename_repo(tmp_path, committed=False)
    head = repo.head()
    repo.dk("feature", "rename", OLD, NEW, expect=0)
    assert repo.head() == head
    assert (repo.root / NEWDIR).is_dir() and not (repo.root / DIR).exists()
    assert f"**Feature**: `{NEW}`" in read(repo, f"{NEWDIR}/spec.md")
    assert not repo.git("ls-files", NEWDIR).strip()
    assert read(repo, FIXTURE) == FIXTURE_TEXT


@RED
def test_json_result_and_branch_commands(tmp_path: Path) -> None:
    repo = rename_repo(tmp_path)
    out = repo.dk("--json", "feature", "rename", OLD, NEW, expect=0).stdout
    result = [json.loads(line) for line in out.splitlines() if line.startswith("{")][-1]
    assert result["event"] == "result" and result["feature"] == NEW and result["from"] == OLD
    assert result["moved"] is True and re.fullmatch(r"[0-9a-f]{40}", result["commit"])
    assert {"path": f"{NEWDIR}/spec.md", "line": 3} in result["rewritten"]
    assert set(result["records"]) == {"attempts", "full_gates", "swarm_runs", "active"}
    assert set(result["matches"]) == {"fixtures", "tests", "docs", "code"}
    [hit] = result["matches"]["fixtures"]
    assert hit == {"path": FIXTURE, "line": 1, "text": FIXTURE_TEXT.strip(), "quoted": False}
    assert result["branch"] == OLD
    assert result["commands"] == [f"git switch -c {NEW}", f"git push -u origin {NEW}"]
    assert repo.git("branch", "--show-current").strip() == OLD
    assert not repo.git("branch", "--list", NEW).strip()
    human = rename_repo(tmp_path / "again").dk("feature", "rename", OLD, NEW, expect=0).stdout
    assert f"git switch -c {NEW}" in human and f"git push -u origin {NEW}" in human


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
