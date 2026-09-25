"""Absent is not empty. [NOLOG]

Reported by a peer session on 2026-09-25: `dkify implement status` printed
`0 pending task(s)` for a feature with no `tasks.md`, which is byte-identical to what it
prints when every row is ticked. An agent loop told to "drive pending rows, else continue
plan-driven" took the second branch for ~25 consecutive cycles — the first was
unreachable, and nothing said so.

The same root cause produced a `dk_stage_status` whose `next_action` was `""` exactly when
`exists` was `false`: every field said "nothing here" and the one field that could say
what to do about it was blank.

This is the defect class the 2026-09-20 stack review named — a state that cannot be
distinguished from its opposite because nothing was built to distinguish it.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.pipeline.implement import has_task_list, pending_tasks
from dkify.pipeline.stage import read_stage_status
from tests.test_implement_engine import project  # noqa: F401  (fixture)

runner = CliRunner()


def feature(tmp_path: Path, name: str, tasks: str | None) -> Path:
    d = tmp_path / ".dk" / "specs" / name
    d.mkdir(parents=True)
    (d / "spec.md").write_text("# spec\n")
    if tasks is not None:
        (d / "tasks.md").write_text(tasks)
    return tmp_path


ALL_DONE = "# Tasks\n\n- [x] T001 done one\n- [x] T002 done two\n"


# ---------- the predicate that makes the two distinguishable ----------


def test_pending_tasks_alone_cannot_tell_the_two_apart(tmp_path):
    """The premise, pinned. If this ever stops being true the predicate is redundant."""
    absent = feature(tmp_path / "a", "005-no-list", None)
    complete = feature(tmp_path / "b", "006-all-done", ALL_DONE)

    assert pending_tasks(absent, "005-no-list") == []
    assert pending_tasks(complete, "006-all-done") == []


def test_has_task_list_tells_them_apart(tmp_path):
    assert has_task_list(feature(tmp_path / "b", "006-all-done", ALL_DONE), "006-all-done")
    assert not has_task_list(feature(tmp_path / "a", "005-no-list", None), "005-no-list")


# ---------- the CLI surfaces the peer actually hit ----------


@pytest.mark.parametrize("command", ["status", "next"])
def test_a_feature_with_no_task_list_says_so(project, command):  # noqa: F811
    """The peer's exact repro: spec and plan present, no `tasks.md`."""
    d = project / ".dk" / "specs" / "005-complete-mvp-delivery"
    d.mkdir(parents=True)
    (d / "spec.md").write_text("# spec\n")
    (d / "plan.md").write_text("# plan\n")

    out = runner.invoke(app, ["implement", command, "--feature", "005-complete-mvp-delivery"])
    text = " ".join(out.output.split())

    assert "no tasks.md" in text, text
    assert "dk-tasks" in text, "the message must name the remedy"
    assert "0 pending task(s)" not in text, (
        "absent is still reported as an empty list — the defect this test exists for"
    )


def test_a_completed_task_list_still_reads_as_completed(project):  # noqa: F811
    """The control. The fix must not relabel 'finished' as 'never started'."""
    d = project / ".dk" / "specs" / "006-all-done"
    d.mkdir(parents=True)
    (d / "tasks.md").write_text(ALL_DONE)

    text = " ".join(runner.invoke(app, ["implement", "status", "--feature", "006-all-done"]).output.split())
    assert "0 pending task(s)" in text, text
    assert "no tasks.md" not in text


# ---------- dk_stage_status ----------


def test_stage_status_names_an_action_when_there_is_no_file(tmp_path):
    status = read_stage_status(tmp_path / "005-complete-mvp-delivery")
    assert status.exists is False
    assert status.next_action, (
        "next_action was blank exactly when every other field said 'nothing here'"
    )
    assert "dk-stage" in status.next_action


def test_the_remedy_uses_the_canonical_dashed_command_names():
    """The report suggested `/dk.tasks` and `/dk.stage`; this repo renamed to dashed.

    Pinned because a remedy naming a command that does not resolve is worse than no
    remedy — it sends the reader somewhere that fails silently.
    """
    status = read_stage_status(Path("/nonexistent-feature-dir"))
    assert "/dk-stage" in status.next_action
    assert "/dk.stage" not in status.next_action
