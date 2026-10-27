"""#706: decisions and lessons take collision-free date-slug ids; the skills and seeds never ask for the next number."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

SHARE = Path(__file__).resolve().parents[2] / "src" / "dkify" / "share"
WRITERS = ["commands/dk-plan.md", "commands/dk-constitution.md", "commands/dk-stage.md", "commands/dk-build.md"]


@pytest.mark.parametrize("rel", WRITERS)
def test_skills_that_record_decisions_use_date_slug_ids(rel: str) -> None:
    text = (SHARE / rel).read_text()
    assert not re.search(r"next D-number|D-numbered|<D-numbers>", text), rel
    assert "D-YYYYMMDD-<slug>" in text, rel


def test_lessons_take_date_slug_ids_and_old_ones_keep_theirs() -> None:
    text = (SHARE / "commands/lessons-learned.md").read_text()
    assert "## L-20260131-<slug> — <short title naming the trap>" in text
    assert "an existing `L###` keeps its id" in text
    seed = (SHARE / "memory/lessons.md").read_text()
    assert "## L-YYYYMMDD-<slug> — " in seed and "`L###` keeps its id" in seed


def test_the_decisions_seed_shows_the_date_slug_form_and_keeps_old_ids() -> None:
    seed = (SHARE / "memory/decisions.md").read_text()
    assert "## D-YYYYMMDD-<slug> — <title>" in seed and "D001" not in seed and "Numbered" not in seed
    assert "an existing `D###` keeps its id and is never renumbered" in seed
    for rel in ("commands/dk-plan.md", "commands/dk-constitution.md"):
        assert "an existing `D###` keeps its id, never renumber it" in (SHARE / rel).read_text()
    assert "D-YYYYMMDD-<slug>" in (SHARE / "templates/stage-status.md").read_text()


def test_old_and_new_ids_split_alike() -> None:
    """Readers that split the log on `\\n## D` (test_plane_plugin_home) see both shapes as entries."""
    log = "# Decisions\n\n## D005 — old\nx\n\n## D-20261014-slack-ids-once — new\ny\n"
    assert [e.split(" — ")[0] for e in log.split("\n## ")[1:]] == ["D005", "D-20261014-slack-ids-once"]


RULE = "the format the file's existing headings use"
RULE_BODIES = [*WRITERS, "commands/lessons-learned.md", "memory/decisions.md", "memory/lessons.md", "templates/stage-status.md"]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T002: the bodies still prescribe date ids for every project (#878)")
@pytest.mark.parametrize("rel", RULE_BODIES)
def test_every_id_writer_states_the_format_rule(rel: str) -> None:
    """#878: a new id follows the format the file's existing headings use; the date form is the fallback."""
    text = (SHARE / rel).read_text()
    assert RULE in text, rel
    assert "D-YYYYMMDD-<slug>" in text or "L-YYYYMMDD-<slug>" in text, rel


def test_the_seeds_keep_the_date_example() -> None:
    assert "## D-YYYYMMDD-<slug> — <title>" in (SHARE / "memory/decisions.md").read_text()
    assert "## L-YYYYMMDD-<slug> — <short title>" in (SHARE / "memory/lessons.md").read_text()
