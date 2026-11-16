"""Google Antigravity (`agy`) is a render target: the three surfaces `dkify sync` writes for it, the config
choice that enables it, and the doctor finding when its binary is missing.

The hook shape comes from a third party's reading of Antigravity's layout, so this proves what dkify writes,
not that Antigravity honours it; `.agents/rules/dkify.md` states that limit.
"""

from __future__ import annotations

import json

import pytest

from _entries import env, project  # noqa: F401
from dkify import config, doctor, render, scaffold


@pytest.fixture
def agy_project(project):
    (project / ".dk" / "config.toml").write_text('agents = ["agy"]\n')
    assert scaffold.sync(project) == 0
    return project


def test_config_accepts_agy_beside_the_other_agents():
    assert config.wrong("agents", ["agy"]) is None
    assert config.wrong("agents", ["claude", "agy", "codex"]) is None
    assert config.wrong("agents", ["antigravity"]) == "agents = ['antigravity'] is not a list of: claude, codex, agy, omp"


def test_render_names_the_two_agy_sources(project):
    files = render.render_all(project, {"agents": ["agy"]}, lock_entries={}, hydrate=False)
    assert files[".agents/rules/dkify.md"][1] == "packaged:hooks/agy-dkify.rules.md"
    assert files[".agents/hooks.json"][1] == "packaged:hooks/agy-dkify.hooks.json"
    assert ".agents/skills/dk-plan/SKILL.md" in files


def test_an_agy_only_project_gets_rules_skills_and_hooks_and_no_claude_dir(agy_project):
    rules = (agy_project / ".agents/rules/dkify.md").read_text()
    assert "`AGENTS.md`" in rules and "unverified" in rules
    skill = (agy_project / ".agents/skills/dk-plan/SKILL.md").read_text()
    assert "$dk-" in skill and "/dk-" not in skill.replace("$dk-", "")  # Codex's flavour, shared directory
    assert not (agy_project / ".claude").exists()
    assert not (agy_project / ".codex").exists()


def test_the_rendered_hooks_call_dkify_for_the_three_gates(agy_project):
    hooks = json.loads((agy_project / ".agents/hooks.json").read_text())["hooks"]
    commands = {event: [hook["command"] for group in groups for hook in group["hooks"]]
                for event, groups in hooks.items()}
    assert set(commands) == {"PreToolUse", "PostToolUse", "Stop"}
    assert {event: [c.rsplit("dkify ", 1)[-1] for c in found] for event, found in commands.items()} == {
        "PreToolUse": ["hook plan-gate --agent agy"],
        "PostToolUse": ["hook tag-gate --agent agy"],
        "Stop": ["hook stop --agent agy"],
    }
    assert all(h["type"] == "command" and h["timeout"] == 30 for groups in hooks.values()
               for group in groups for h in group["hooks"])


def test_agy_renders_are_idempotent_and_owned(agy_project):
    assert scaffold.sync(agy_project, check=True) == 0
    globs = render.owned_globs({"agents": ["agy"]})
    for rel in (".agents/rules/dkify.md", ".agents/hooks.json", ".agents/skills/dk-*/"):
        assert rel in globs


def test_doctor_warns_when_agy_is_not_on_path(project, monkeypatch):
    (project / ".dk" / "config.toml").write_text('agents = ["agy"]\n')
    which = doctor.shutil.which
    monkeypatch.setattr(doctor.shutil, "which", lambda name: None if name == "agy" else which(name))
    [finding] = [f for f in doctor.collect(project, include_sync=False) if f.code == "doctor.agent-missing"]
    assert finding.severity == "warning"
    assert "agent `agy` is configured but `agy` is not on PATH" in finding[1]
    assert "install agy" in finding[2]


def test_doctor_is_quiet_about_agy_when_the_binary_is_found(project, monkeypatch):
    (project / ".dk" / "config.toml").write_text('agents = ["agy"]\n')
    which = doctor.shutil.which
    monkeypatch.setattr(doctor.shutil, "which", lambda name: "/opt/agy" if name == "agy" else which(name))
    assert not [f for f in doctor.collect(project, include_sync=False) if f.code == "doctor.agent-missing"]
