"""OMP is the default agent (D-20261226): the shipped order and lane models, and OMP's own skill text."""

from __future__ import annotations

import pytest

from dkify import config, lane, render


def test_every_default_lane_runs_on_omp_through_openrouter():
    defaults = config.read_toml(config.DEFAULTS)
    assert defaults["agents"][0] == "omp"
    for name in defaults["lanes"]:
        resolved = lane.resolve(defaults, name)
        assert resolved is not None and resolved.agent == "omp", name
        assert resolved.model.startswith("openrouter/"), name


@pytest.mark.parametrize(("agents", "dirs"), [
    (["omp"], [(".agents/skills", "omp")]),
    (["claude", "omp"], [(".claude/skills", "claude"), (".omp/skills", "omp")]),
    (["omp", "codex"], [(".agents/skills", "codex"), (".omp/skills", "omp")]),
    (["omp", "claude", "codex"], [(".claude/skills", "claude"), (".agents/skills", "codex"), (".omp/skills", "omp")]),
    (["claude", "codex"], [(".claude/skills", "claude"), (".agents/skills", "codex")]),
])
def test_omp_gets_its_own_skill_dir_only_beside_another_agent(agents, dirs):
    assert render.skill_dirs_for(agents) == dirs


def test_omp_beside_claude_is_told_to_use_its_own_task_tool(tmp_path):
    files = render.render_all(tmp_path, {"agents": ["omp", "claude"]}, lock_entries={}, hydrate=False)
    omp, claude = (files[f"{base}/dk-swarm/SKILL.md"][0] for base in (".omp/skills", ".claude/skills"))
    assert "Use the `task` tool" in omp and "subagent_type" not in omp
    assert "subagent_type" in claude


def test_only_omps_skills_are_ignored():
    """OMP skips a gitignored extension, so nothing else under .omp/ may be ignored."""
    globs = [g for g in render.owned_globs({"agents": ["omp", "claude"]}) if g.startswith(".omp/")]
    assert globs == [".omp/skills/dk-*/", ".omp/skills/lessons-learned/"]
