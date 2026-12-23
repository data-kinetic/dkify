"""#889: a Codex shell call names a `workdir` in another checkout (an isolated worktree on a planned feature),
but plan-gate judged its relative writes in the session's checkout, whose branch had no plan."""

from __future__ import annotations

from pathlib import Path

from _entries import env, git, project  # noqa: F401
from dkify import hooks


def checkouts(project: Path, tmp_path: Path) -> Path:
    """The session's checkout on an unplanned branch, and a worktree on a planned feature beside it."""
    spec = project / ".dk" / "specs" / "002-planned"
    spec.mkdir(parents=True)
    (spec / "spec.md").write_text("# Spec\n")
    (spec / "plan.md").write_text("# Plan\n")
    git(project, "add", "-A")
    git(project, "commit", "-qm", "planned feature")
    git(project, "branch", "-M", "main")
    wt = tmp_path / "isolated"
    git(project, "worktree", "add", "-q", "-b", "002-planned", str(wt))
    git(project, "switch", "-q", "-c", "fix/unplanned")  # off a feature, with no intent: the branch rule blocks
    return wt


def shell(project: Path, command: str, **tool_input: str) -> dict:
    return {"cwd": str(project), "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": command, **tool_input}}


def test_a_relative_write_is_judged_in_the_workdir(project, tmp_path):
    wt = checkouts(project, tmp_path)
    assert hooks.plan_gate(project, shell(project, "echo x > src/app.py", workdir=str(wt))) == 0


def test_a_relative_workdir_joins_the_session_cwd(project, tmp_path):
    checkouts(project, tmp_path)
    assert hooks.plan_gate(project, shell(project, "echo x > src/app.py", workdir="../isolated")) == 0


def test_without_a_workdir_the_session_checkout_still_decides(project, tmp_path, capsys):
    checkouts(project, tmp_path)
    assert hooks.plan_gate(project, shell(project, "echo x > src/app.py")) == hooks.BLOCK
    assert "no plan for this branch (fix/unplanned)" in capsys.readouterr().err
