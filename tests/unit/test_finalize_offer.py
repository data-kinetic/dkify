"""`gh pr create` waits until the developer has answered the /dk-finalize offer for this work."""
import subprocess
from pathlib import Path

import pytest

from dkify import hooks


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def project(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "t@example.com")
    git(tmp_path, "config", "user.name", "t")
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.toml").write_text("")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "base")
    git(tmp_path, "checkout", "-qb", "001-thing")
    (tmp_path / ".dk" / "specs" / "001-thing" / "memory").mkdir(parents=True)
    (tmp_path / "a.txt").write_text("a")
    git(tmp_path, "add", "a.txt")
    git(tmp_path, "commit", "-qm", "work")
    return tmp_path


def call(root: Path, command: str) -> dict:
    return {"tool_name": "Bash", "cwd": str(root), "tool_input": {"command": command}}


def answer(root: Path, text: str) -> None:
    (root / ".dk" / "specs" / "001-thing" / "memory" / "finalize-offer").write_text(text)


@pytest.mark.parametrize("command", ["gh pr create --fill", "git push && gh pr create", "gh -R o/r pr new"])
def test_a_pr_waits_for_an_answer(project, command, capsys):
    assert hooks.plan_gate(project, call(project, command)) == hooks.BLOCK
    assert "/dk-finalize" in capsys.readouterr().err


@pytest.mark.parametrize("word", ["run", "skip", "skip unattended"])
def test_any_answer_lets_it_through(project, word):
    answer(project, f"{git(project, 'rev-parse', 'HEAD')} {word}\n")
    assert hooks.plan_gate(project, call(project, "gh pr create --fill")) == 0


@pytest.mark.parametrize("command", ['echo "gh pr create"', "gh pr view 3", "gh pr creates", "ls"])
def test_anything_else_is_left_alone(project, command):
    assert hooks.plan_gate(project, call(project, command)) == 0


def test_an_answer_stands_for_later_commits_on_the_branch(project):
    answer(project, f"{git(project, 'rev-parse', 'HEAD')} skip\n")
    git(project, "commit", "-q", "--allow-empty", "-m", "more")
    assert hooks.plan_gate(project, call(project, "gh pr create")) == 0


def test_the_next_pr_is_asked_again_once_the_answer_has_merged(project):
    answer(project, f"{git(project, 'rev-parse', 'HEAD')} skip\n")
    git(project, "checkout", "-q", "main")
    git(project, "merge", "-q", "--ff-only", "001-thing")
    git(project, "checkout", "-q", "001-thing")
    assert hooks.plan_gate(project, call(project, "gh pr create")) == hooks.BLOCK


def test_a_sha_this_branch_does_not_hold_is_no_answer(project):
    answer(project, "0000000000000000000000000000000000000000 skip\n")
    assert hooks.plan_gate(project, call(project, "gh pr create")) == hooks.BLOCK


def test_off_turns_it_off(project):
    (project / ".dk" / "config.toml").write_text('[finalize]\noffer = "off"\n')
    assert hooks.plan_gate(project, call(project, "gh pr create")) == 0


def test_a_branch_with_no_feature_is_not_asked(project):
    git(project, "checkout", "-qb", "chore-thing")
    assert hooks.plan_gate(project, call(project, "gh pr create")) == 0
