"""Antigravity (agy) renders into the directories the CLI actually loads."""

from pathlib import Path

from dkify import render


def test_agy_skills_use_slash_commands_in_agents_skills():
    assert "agy" in render.AGENTS
    assert render.skill_dirs_for(["agy"]) == [(".agents/skills", "agy")]
    assert render.skill_dirs_for(["codex", "agy"]) == [(".agents/skills", "codex")]
    assert render.invocation("dk-specify", "agy") == "/dk-specify"


def test_agy_worker_is_an_antigravity_agent_markdown():
    src = render.Source(
        "dk-worker", "packaged", Path("dk-worker.md"),
        {"description": "Implements one task.", "lanes": ["mid"]},
        "Work only inside the worktree.\n",
    )
    files = render.worker_files(src, "agy", {})
    text = files[".agents/agents/dk-worker/agent.md"]
    assert text.startswith("---\n")
    assert 'name: "dk-worker"' in text
    lanes = render.worker_files(
        render.Source("dk-worker", "packaged", Path("dk-worker.md"),
                      {"description": "Implements one task.", "lanes": ["fast", "mid", "premium"]},
                      "Work only inside the worktree.\n"),
        "agy", {},
    )
    assert ".agents/agents/dk-worker-mid/agent.md" in lanes
    assert "subagent: true" in text
    assert "mainAgent: false" in text
    assert "Work only inside the worktree." in text


def test_agy_implement_skill_names_invoke_subagent():
    path = Path(__file__).resolve().parents[2] / "src/dkify/share/commands/dk-implement.md"
    meta, body = render.split_frontmatter(path.read_text(encoding="utf-8"))
    text = render.skill(render.Source("dk-implement", "packaged", path, meta, body), "agy")
    assert "invoke_subagent" in text
    assert "spawn_agent" not in text
    assert "finish.\nWhen it returns" in text
