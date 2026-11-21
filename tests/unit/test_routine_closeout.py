"""dk#722 / feature 893: the closeout is a routine at the `file` ceiling, it begins at the tier it is given,
and one open run is the only one."""

from __future__ import annotations

import json

import pytest

from _entries import env, git, project  # noqa: F401
from dkify import routine, routine_file


def test_closeout_is_registered_at_the_file_ceiling(project):
    assert routine.CEILINGS["closeout"] == "file"
    assert "closeout" in routine.RUNNERS
    assert routine.ceiling(project, "closeout") == "file"


def test_a_runner_begins_at_the_tier_it_is_given(project):
    seen: dict[str, str] = {}

    def work(run: routine.Run) -> None:
        seen["tier"] = run.tier

    run = routine_file.run_routine(project, "closeout", "o/r", work, tier="read")
    assert seen == {"tier": "read"}
    assert run.state == "finished"
    record = json.loads((routine.store(project) / "closeout" / f"{run.run_id}.json").read_text(encoding="utf-8"))
    assert record["tier"] == "read"


def test_a_tier_above_the_ceiling_is_refused(project):
    with pytest.raises(routine.RoutineError, match="above routine closeout"):
        routine.begin(project, "closeout", tier="sweep", repo="o/r")


def test_a_second_run_is_refused_while_one_is_open(project):
    routine.begin(project, "closeout", tier="read", repo="o/r")
    with pytest.raises(routine.RoutineError, match="already has an open run"):
        routine_file.run_routine(project, "closeout", "o/r", lambda run: None)
