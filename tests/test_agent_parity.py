"""Six agents are registered. Every dk capability must reach all six, or say why not.

The registry (`INTEGRATIONS`) is the only list allowed to name agents. Everything else — the
CLI probe in `check`, the lessons-learned skill, the context block — is derived from it, and
these tests are parametrized over it so that adding a seventh agent extends the coverage
automatically rather than passing silently.

The pattern being closed: three separate capabilities had each grown a hand-maintained,
Claude-shaped implementation. A hardcoded `agent_tools` map in `check.py` that had already lost
`opencode`; a `lessons-learned` skill written only to `.claude/skills/`; a session brief
delivered only through `.claude/settings.json`. Each looked fine because the one agent anybody
tested with was Claude.
"""

from __future__ import annotations

import shutil
import subprocess

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from tests.catalog import ALL_COMMANDS as COMMANDS
from dkify.agents import INTEGRATIONS
from tests.conftest import make_fake_venv
from dkify.agents.base import SHARED_SKILLS

runner = CliRunner()
AGENTS = list(INTEGRATIONS)


def _init(tmp_path, monkeypatch, agent: str, *extra: str):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    result = runner.invoke(
        app,
        ["init", "demo", "--profile", "full", "--ai", agent, "--profile", "full", "--no-git", "--no-interactive", "--distributor", "off",
         *extra],
    )
    assert result.exit_code == 0, result.output
    return result


# ---------- 2.2: the CLI probe ----------


@pytest.mark.parametrize("agent", AGENTS)
def test_every_registered_agent_declares_its_cli(agent):
    """`check.py` held a map of five agents for a registry of six.

    `opencode` was missing and the probe worked only because the lookup fell back to the agent's
    own key. The next agent whose binary differs from its key would have been probed under the
    wrong name, reporting on a program nobody has — with nothing anywhere to catch it.
    """
    binary = INTEGRATIONS[agent]().cli_binary
    assert binary and isinstance(binary, str)


def test_the_cli_probe_reads_the_integration_not_a_local_map(tmp_path, monkeypatch):
    """Renaming an agent's binary must change what `check` looks for, with no edit to check.py."""
    _init(tmp_path, monkeypatch, "opencode")
    monkeypatch.setattr(
        type(INTEGRATIONS["opencode"]()),
        "cli_binary",
        property(lambda self: "opencode-nightly"),
    )
    result = runner.invoke(app, ["check"])
    assert "opencode-nightly CLI" in result.output


def test_a_missing_agent_cli_does_not_dent_the_check_ratio(tmp_path, monkeypatch):
    """The probe incremented `checks_total` for an outcome its own message calls optional.

    So a laptop without the goose binary showed "58/59 checks passed" on a project with nothing
    wrong with it, and a ratio that drops for a non-failure teaches people to ignore the ratio.
    """
    _init(tmp_path, monkeypatch, "gemini")
    # DK-OS-v3: `check` FAILs a venv-bound gate whose tool isn't an executable in
    # `.dk/.venv` (this suite never builds it — see conftest.DKIFY_SKIP_RUNTIME_SETUP).
    # `make_fake_venv` (executable stubs, not just present files) also sidesteps an
    # unrelated interaction: this test replaces `shutil.which` process-wide with a
    # single-arg stub, and `gates.venv_findings` never calls `shutil.which` at all (unlike
    # the old preflight-based check it replaced), so there's nothing left for that global
    # patch to collide with.
    make_fake_venv(tmp_path)
    monkeypatch.setattr(shutil, "which", lambda _n: None)
    result = runner.invoke(app, ["check"])
    assert result.exit_code == 0, result.output
    assert "NOT FOUND" in result.output
    assert "all good" in result.output


# ---------- lessons-learned: a dk capability, not a Claude one ----------


@pytest.mark.parametrize("agent", AGENTS)
def test_every_agent_gets_the_shared_skills_in_its_native_shape(agent, tmp_path, monkeypatch):
    """`lessons-learned` shipped as `.claude/skills/lessons-learned/SKILL.md` and nowhere else.

    `.dk/memory/lessons.md` is a dk file governed by a dk rule; five of six agents had no route
    to it. Rendered through `render_command` like every other command, it lands as a SKILL.md
    for claude/codex, a recipe for goose, a `.toml` for gemini/qwen, a flat `.md` for opencode.
    """
    _init(tmp_path, monkeypatch, agent)
    integration = INTEGRATIONS[agent]()
    for skill_name, _, _ in SHARED_SKILLS:
        path = integration.command_path(tmp_path, skill_name)
        assert path.is_file(), f"{agent}: {skill_name} missing at {path}"
        assert ".dk/memory/lessons.md" in path.read_text()


def test_the_lessons_skill_body_is_not_double_wrapped(tmp_path, monkeypatch):
    """The body used to carry its own YAML frontmatter, which `render_command` also adds."""
    _init(tmp_path, monkeypatch, "claude")
    body = (tmp_path / ".claude" / "skills" / "lessons-learned" / "SKILL.md").read_text()
    assert body.count("---\n") == 2, body[:200]


@pytest.mark.parametrize("agent", AGENTS)
def test_check_notices_a_missing_shared_skill(agent, tmp_path, monkeypatch):
    _init(tmp_path, monkeypatch, agent)
    integration = INTEGRATIONS[agent]()
    target = integration.command_path(tmp_path, SHARED_SKILLS[0][0])
    target.unlink()
    result = runner.invoke(app, ["check"])
    assert "lessons-learned" in result.output


# ---------- the whole surface, per agent ----------


@pytest.mark.parametrize("agent", AGENTS)
def test_a_registered_agent_is_wired_everywhere(agent, tmp_path, monkeypatch):
    """One gate for the class: commands, shared skills, context block, MCP path, CLI, extras.

    Two paths were registry-driven and the rest were not, which is how a capability ends up
    reaching one agent for a year without anybody noticing.
    """
    _init(tmp_path, monkeypatch, agent)
    integration = INTEGRATIONS[agent]()

    for cmd_name, _ in COMMANDS:
        assert integration.command_path(tmp_path, cmd_name).is_file(), f"{agent}:{cmd_name}"
    for skill_name, _, _ in SHARED_SKILLS:
        assert integration.command_path(tmp_path, skill_name).is_file(), f"{agent}:{skill_name}"

    context = integration.context_file_path(tmp_path)
    assert context.is_file()
    assert "dk:generated:begin" in context.read_text()

    mcp = integration.mcp_config_path(tmp_path)
    assert mcp is not None, f"{agent} declares no MCP config path"
    assert mcp.is_absolute()

    assert integration.cli_binary
    integration.scaffold_extras(tmp_path)  # must not raise on a scaffolded project

    # DK-OS-v3: `check` FAILs a venv-bound gate whose tool isn't an executable in
    # `.dk/.venv` (this suite never builds it — see conftest.DKIFY_SKIP_RUNTIME_SETUP);
    # stand one in so this stays a test of per-agent wiring, not of the unrelated venv
    # finding.
    make_fake_venv(tmp_path)
    result = runner.invoke(app, ["check"])
    assert result.exit_code == 0, result.output
    assert f"{integration.cli_binary} CLI" in result.output


# ---------- 3.2 / 4.2: check names the agents that receive the brief ----------


def test_check_names_who_receives_the_session_brief(tmp_path, monkeypatch):
    """`check` reported the FLAG. A flag is not a delivery.

    On a `--ai goose,codex` project with the hook enabled, the flag was true, `check` said
    configured, and nothing reached either agent — the hook writes into `.claude/settings.json`.
    """
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    result = runner.invoke(
        app,
        ["init", "demo", "--profile", "full", "--ai", "goose,codex", "--no-git", "--no-interactive",
         "--distributor", "on"],
    )
    assert result.exit_code == 0, result.output

    out = runner.invoke(app, ["check"]).output
    assert "brief — goose (`/dk-status` recipe)" in out
    assert "brief — codex: no session-hook surface" in out


# ---------- #233: an interactive run is recorded against the agent that ran it ----------


@pytest.mark.parametrize("agent", AGENTS)
def test_each_agents_dk_implement_names_itself_on_the_interactive_verbs(agent, tmp_path, monkeypatch):
    """`implement next` used to default `--agent` to claude, so a codex or cursor session
    running /dk-implement was logged as Claude. Each rendered body now passes its own key."""
    _init(tmp_path, monkeypatch, agent)
    integration = INTEGRATIONS[agent]()
    body = integration.command_path(tmp_path, "dk-implement").read_text()

    assert f"dkify implement next --agent {agent}" in body, agent
    for other in AGENTS:
        if other != agent:
            assert f"--agent {other} " not in body, f"{agent}'s body names {other}"


@pytest.mark.parametrize("agent", AGENTS)
def test_each_agents_dk_auto_names_itself_on_the_interactive_verb(agent, tmp_path, monkeypatch):
    """Same #233 hole as implement: interactive auto next must record the calling agent."""
    _init(tmp_path, monkeypatch, agent)
    integration = INTEGRATIONS[agent]()
    body = integration.command_path(tmp_path, "dk-auto").read_text()

    assert f"dkify auto next --agent {agent}" in body, agent
    assert f"dkify auto run --agent {agent}" in body, agent
