"""830-unclosed-stage-signal FR-007: the stage skills tell an agent to act on the `unclosed` signal."""

from __future__ import annotations

from pathlib import Path

COMMANDS = Path(__file__).resolve().parents[2] / "src" / "dkify" / "share" / "commands"
NEEDS = {"dk-stage": ["unclosed", "--stage"], "dk-build": ["unclosed"]}


def _gaps(name: str, body: str) -> list[str]:
    """What a stage skill body lacks of the unclosed-stage guidance; empty when it has all of it."""
    return [need for need in NEEDS[name] if need not in body]


def test_stage_skills_name_the_unclosed_signal():
    for name in NEEDS:
        assert _gaps(name, (COMMANDS / f"{name}.md").read_text(encoding="utf-8")) == [], name


def test_a_body_without_the_signal_fails_the_helper():
    assert _gaps("dk-stage", "close the current stage") == ["unclosed", "--stage"]
    assert _gaps("dk-build", "close the stage") == ["unclosed"]
    assert _gaps("dk-stage", "lists it as unclosed; dkify stage close --stage 2") == []
