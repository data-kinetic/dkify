"""Operator signals (#757): the skills and the stage-status template name the signals that
`dkify stage status` reads — due lines in verification notes, and the stale-signal report."""

from pathlib import Path

SHARE = Path(__file__).resolve().parents[2] / "src" / "dkify" / "share"
COMMANDS = SHARE / "commands"
TEMPLATE = SHARE / "templates" / "stage-status.md"


def test_skills_name_the_stage_signals():
    """contracts/operator-signals.md §4, #757: each body names its sentence's key terms."""
    defer = (COMMANDS / "dk-stage.md").read_text(encoding="utf-8")
    assert "- [ ] Due" in defer
    assert "<UTC time>" in defer
    assert "node's update row" in defer
    assert "`dkify stage status` lists the open ones" in defer

    parser = TEMPLATE.read_text(encoding="utf-8")
    assert "- [ ] Due <ISO time>" in parser
    assert "verification/<TID>.md" in parser
    assert "`stage status`" in parser

    build = (COMMANDS / "dk-build.md").read_text(encoding="utf-8")
    assert "`dkify stage status` says it does not name a task" in build
    assert "stage status" in build
    assert "due items" in build
    assert "stale signals" in build
