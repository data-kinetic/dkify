"""The merge rules — `blockers.md` is an append-only log, so both sides' appends survive.

Found live by DK-OS-v3: a verify task's agent appended a note to
`.dk/specs/<f>/memory/blockers.md` in its worktree while the engine recorded B010 in main's
copy. Both appended after B009, the merge-back failed with `conflict: memory/blockers.md`,
and a green task was reported as "did not land". Git's built-in `union` driver keeps every
line from both sides, which is exactly the semantics of an append-only log.
"""

import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold.init import GITATTRIBUTES_ENTRIES, ensure_gitattributes

runner = CliRunner()

RULE = ".dk/specs/*/memory/blockers.md merge=union"
BLOCKERS = ".dk/specs/001-x/memory/blockers.md"
REPO = Path(__file__).resolve().parents[1]


def _git(root, *args):
    out = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return out.stdout


def _init(tmp_path: Path) -> None:
    result = runner.invoke(
        app, ["init", "demo", "--ai", "claude", "--profile", "dev", "--no-git"])
    assert result.exit_code == 0, result.output


# ---------- the scaffold ----------

def test_the_union_rule_is_declared():
    assert RULE in [e.strip() for e in GITATTRIBUTES_ENTRIES]


def test_init_writes_the_union_rule(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    assert RULE in (tmp_path / ".gitattributes").read_text().splitlines()


def test_ensure_gitattributes_is_idempotent(tmp_path):
    assert ensure_gitattributes(tmp_path) == [RULE]
    before = (tmp_path / ".gitattributes").read_text()
    assert ensure_gitattributes(tmp_path) == []
    assert (tmp_path / ".gitattributes").read_text() == before


def test_ensure_gitattributes_appends_and_never_clobbers(tmp_path):
    """A user's attributes are theirs: kept byte-for-byte, the rule appended after them."""
    user = "* text=auto eol=lf\n*.png binary"  # no trailing newline, on purpose
    (tmp_path / ".gitattributes").write_text(user)
    assert ensure_gitattributes(tmp_path) == [RULE]
    text = (tmp_path / ".gitattributes").read_text()
    assert text.startswith(user + "\n")
    assert RULE in text.splitlines()


def test_a_users_own_rule_for_the_pattern_is_respected(tmp_path):
    """If the user already set attributes for this pattern, appending ours would override
    theirs (later lines win in .gitattributes). Leave it alone."""
    (tmp_path / ".gitattributes").write_text(".dk/specs/*/memory/blockers.md -merge\n")
    assert ensure_gitattributes(tmp_path) == []
    assert (tmp_path / ".gitattributes").read_text() == ".dk/specs/*/memory/blockers.md -merge\n"


def test_upgrade_backfills_the_rule_into_an_existing_project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    (tmp_path / ".gitattributes").write_text("*.sh text eol=lf\n")
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    text = (tmp_path / ".gitattributes").read_text()
    assert "*.sh text eol=lf" in text
    assert RULE in text.splitlines()


def test_dkify_own_repo_carries_the_rule():
    """dkify dogfoods `.dk/specs`; its own blockers logs merge the same way."""
    assert (REPO / ".dk" / "specs").is_dir()
    assert RULE in (REPO / ".gitattributes").read_text().splitlines()


# ---------- real git ----------

@pytest.fixture
def repo(tmp_path):
    _git(tmp_path, "init", "-b", "main")
    _git(tmp_path, "config", "user.name", "T")
    _git(tmp_path, "config", "user.email", "t@example.com")
    ensure_gitattributes(tmp_path)
    (tmp_path / ".gitignore").write_text(".dk/telemetry/\n")
    path = tmp_path / BLOCKERS
    path.parent.mkdir(parents=True)
    path.write_text("# Blockers\n- B009 — earlier\n")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    return tmp_path


def _append(root: Path, line: str, message: str) -> None:
    path = root / BLOCKERS
    path.write_text(path.read_text() + line + "\n")
    _git(root, "commit", "-qam", message)


def test_concurrent_blocker_appends_merge_cleanly(repo):
    _git(repo, "checkout", "-qb", "task")
    _append(repo, "- B002–B007 verified", "agent note")
    _git(repo, "checkout", "-q", "main")
    _append(repo, "- B010 — engine blocker", "engine blocker")

    merged = subprocess.run(["git", "merge", "--no-ff", "-m", "merge", "task"],
                            cwd=repo, capture_output=True, text=True)
    assert merged.returncode == 0, merged.stdout + merged.stderr
    text = (repo / BLOCKERS).read_text()
    assert "- B002–B007 verified" in text and "- B010 — engine blocker" in text
    assert "<<<<<<<" not in text


def test_without_the_rule_the_same_appends_conflict(repo):
    """The control: this is the DK-OS-v3 failure, and the rule is what removes it."""
    (repo / ".gitattributes").write_text("")
    _git(repo, "commit", "-qam", "drop rule")
    _git(repo, "checkout", "-qb", "task")
    _append(repo, "- B002–B007 verified", "agent note")
    _git(repo, "checkout", "-q", "main")
    _append(repo, "- B010 — engine blocker", "engine blocker")
    merged = subprocess.run(["git", "merge", "--no-ff", "-m", "merge", "task"],
                            cwd=repo, capture_output=True, text=True)
    assert merged.returncode != 0


def test_concurrent_blocker_appends_rebase_cleanly(repo):
    """dkd lands a task by rebasing its branch onto main, then fast-forwarding (#305)."""
    _git(repo, "checkout", "-qb", "task")
    _append(repo, "- B002–B007 verified", "agent note")
    _git(repo, "checkout", "-q", "main")
    _append(repo, "- B010 — engine blocker", "engine blocker")
    _git(repo, "checkout", "-q", "task")
    rebased = subprocess.run(["git", "rebase", "main"], cwd=repo, capture_output=True, text=True)
    assert rebased.returncode == 0, rebased.stdout + rebased.stderr
    text = (repo / BLOCKERS).read_text()
    assert "- B002–B007 verified" in text and "- B010 — engine blocker" in text


def test_dkd_merge_back_lands_concurrent_blocker_appends(repo):
    """The real #305 path: `merge_back` rebases inside the task worktree, then ff's main."""
    sys.path.insert(0, str(REPO / "templates/scaffold-distributor/src"))
    worktree = pytest.importorskip("dkd.git.worktree")

    wt = worktree.create_worktree(repo, run_id="r1", parent_branch="main")
    _append(wt.path, "- B002–B007 verified", "agent note")
    _append(repo, "- B010 — engine blocker", "engine blocker")

    worktree.merge_back(repo, wt)
    text = (repo / BLOCKERS).read_text()
    assert "- B002–B007 verified" in text and "- B010 — engine blocker" in text
    # Linear: main fast-forwarded to the rebased task commit.
    assert _git(repo, "rev-parse", "main").strip() == _git(repo, "rev-parse", wt.branch).strip()
