"""828-swarm-wave-integrity FR-012: the dk-swarm skill states the wave rules a lead must follow."""

from __future__ import annotations

from pathlib import Path

from dkify.render import for_agent, split_frontmatter

COMMANDS = Path(__file__).resolve().parents[2] / "src" / "dkify" / "share" / "commands"
NEEDS = [
    "dkify swarm amend",  # the way past a blocked lane file
    "files a lane declares",  # the blocked lane files
    "do not commit to the lead branch",
    "adopts a lane's edit to its own row",  # the own-row rule
    "applies recorded amendments",
]


def _gaps(body: str) -> list[str]:
    """What a dk-swarm body lacks of the wave rules; empty when it states all of them."""
    return [need for need in NEEDS if need not in body]


def test_swarm_guidance_states_the_wave_rules():
    raw = split_frontmatter((COMMANDS / "dk-swarm.md").read_text(encoding="utf-8"))[1]
    for agent in ("claude", "codex"):
        assert _gaps(for_agent(raw, agent)) == [], agent
    assert _gaps(raw) == []


def test_a_body_without_the_wave_rules_fails_the_helper():
    assert _gaps("keeps the target's `tasks.md`, ticks the merged tasks") == NEEDS
    assert _gaps("do not edit files a lane declares") == [n for n in NEEDS if n != "files a lane declares"]
