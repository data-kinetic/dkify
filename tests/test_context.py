"""The generated context block — what it must contain, and what it must never destroy.

Two classes of test here, and they are not the same kind of thing:

  * COMPLETENESS. The block is built from `init.COMMANDS` and each pack's `pack.yaml`, so it
    cannot fall behind them. These tests pin that by comparing against the source of truth
    rather than against a list written out again here — a hardcoded expectation would be a
    third list to keep in sync and would rot the same way the old hardcoded body did.
  * THE SPLICE. A context file is somebody's hand-written CLAUDE.md. Appending to it, replacing
    inside it, and REFUSING to touch it are the three outcomes, and the refusal is the one that
    matters: the alternative to raising is a write that truncates the file at the opening marker
    and looks like a success.
"""

from __future__ import annotations

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold.context import (
    BEGIN_MARKER,
    END_MARKER,
    ContextBlockError,
    context_owners,
    refresh_context,
    render_generated_block,
    splice,
)
from tests.catalog import ALL_COMMANDS as COMMANDS
from dkify.agents import INTEGRATIONS

runner = CliRunner()


@pytest.fixture(autouse=True)
def _cached_init(monkeypatch, scaffold_factory):
    monkeypatch.scaffold_factory = scaffold_factory


def _init(tmp_path, monkeypatch, agents: str, *extra: str):
    flags = list(extra)
    distributor = "on"
    if "--distributor" in flags:
        index = flags.index("--distributor")
        distributor = flags[index + 1]
        del flags[index:index + 2]
    monkeypatch.scaffold_factory(profile="full", agents=tuple(agents.split(",")),
                                 distributor=distributor, extra=flags,
                                 destination=tmp_path)


# ---------- completeness: the block cannot go stale ----------


def test_block_names_every_core_command():
    """THE DEFECT: the context file listed 13 of 21 commands.

    Missing were `dk-allocate dk-bind dk-business dk-distribute dk-mesh dk-stage dk-sweep
    dk-tag` — the mesh and the distributor among them. An agent cannot invoke what it has never
    been told exists, so those features were shipped and unreachable from the one file every CLI
    reads first. Compared against the catalog itself, so adding a command and forgetting the
    context file is impossible rather than merely unlikely.

    Asserted against `full`, because the block describes what the project HAS: on a `dev`
    install `/dk-plane` is absent on purpose, and naming it would send an agent at a command
    that was never written. The profile-scoped case is `test_block_names_only_the_profiles_commands`.
    """
    block = render_generated_block("demo", ["claude"], (), config={"profile": "full"})
    missing = [name for name, _ in COMMANDS if f"`/{name}`" not in block]
    assert not missing, f"context block omits: {missing}"


def test_block_names_only_the_profiles_commands():
    """The other half. A `dev` install must not advertise the commands it did not install."""
    from tests.catalog import names_for

    block = render_generated_block("demo", ["claude"], (), config={"profile": "dev"})
    for name in names_for("dev"):
        assert f"`/{name}`" in block, f"dev install omits {name}"
    # Checked against the catalog LISTING, not the whole block: prose elsewhere may name a
    # command in passing, and a bare substring test would make that unfixable.
    listed = {
        line.split("`")[1].lstrip("/")
        for line in block.splitlines()
        if line.startswith("- `/")
    }
    for name in set(names_for("full")) - set(names_for("dev")):
        assert name not in listed, f"dev install lists {name}, which it does not have"
    assert "profile: **dev**" in block


def test_block_names_every_command_of_every_installed_pack():
    """The block never mentioned packs at all, so `cf.spend` was as invisible as the mesh."""
    manifest = {
        "slug": "demo",
        "summary": "A demo pack",
        "commands": [
            {"name": "demo.setup", "description": "Set the pack up."},
            {"name": "demo.run", "description": "Run it."},
        ],
    }
    block = render_generated_block("proj", ["claude"], [manifest], config={})
    assert "`/demo.setup`" in block
    assert "`/demo.run`" in block
    assert "A demo pack" in block


def test_block_says_so_when_no_packs_are_installed():
    block = render_generated_block("proj", ["claude"], (), config={})
    assert "None installed" in block


def test_block_states_mesh_and_distributor_state():
    """3.2/4.2: the two features whose existence the context file never admitted."""
    config = {
        "mesh": {"mode": "on-local", "tag": "team-a"},
        "distributor": {"mode": "on"},
    }
    block = render_generated_block("proj", ["codex"], (), config=config)
    assert "on-local" in block
    assert "team-a" in block
    assert "dkify mesh status --brief" in block
    assert "dkify distributor status --brief" in block


def test_block_tells_a_hookless_agent_to_fetch_the_brief_itself():
    """A `--ai codex` project sets `session_start_hook` and codex receives nothing.

    The hook writes into `.claude/settings.json`; codex has no SessionStart surface at all. The
    honest answer is not a flag but a sentence telling codex to run the commands itself.
    """
    config = {"distributor": {"mode": "on", "session_start_hook": True}}
    block = render_generated_block("proj", ["codex"], (), config=config)
    assert "no session-hook surface" in block


def test_block_routes_goose_to_its_status_recipe():
    config = {"mesh": {"mode": "on-local", "session_start_hook": True}}
    block = render_generated_block("proj", ["goose"], (), config=config)
    assert "/dk-status" in block


def test_block_states_plan_before_edit_for_agents_that_cannot_enforce_it():
    """Claude blocks an unplanned edit with a hook. The other five can only be told."""
    enforced = render_generated_block("proj", ["claude"], (), config={})
    assert "plan-before-edit.sh" in enforced

    stated = render_generated_block("proj", ["qwen"], (), config={})
    assert "plan-before-edit.sh" not in stated
    assert "write the plan first" in stated


def test_block_summarizes_a_paragraph_length_description():
    """`dk-plane`'s description is 500 characters. Verbatim, it buries the other twenty."""
    block = render_generated_block("demo", ["claude"], (), config={"profile": "full"})
    plane_line = next(line for line in block.splitlines() if line.startswith("- `/dk-plane`"))
    assert len(plane_line) < 200, plane_line


# ---------- the splice: three outcomes, one of them a refusal ----------


def test_splice_appends_when_neither_marker_is_present():
    """EVERY project that predates this code is in this state. Prose must survive intact."""
    existing = "# my-project\n\nHand-written notes that took someone an afternoon.\n"
    out = splice(existing, f"{BEGIN_MARKER}\nblock\n{END_MARKER}\n")
    assert "Hand-written notes that took someone an afternoon." in out
    assert out.count(BEGIN_MARKER) == 1
    assert out.index("Hand-written") < out.index(BEGIN_MARKER)


def test_splice_replaces_between_markers_and_keeps_prose_on_both_sides():
    existing = (
        "above the block\n\n"
        f"{BEGIN_MARKER}\nstale content\n{END_MARKER}\n\n"
        "below the block\n"
    )
    out = splice(existing, f"{BEGIN_MARKER}\nfresh content\n{END_MARKER}\n")
    assert "above the block" in out
    assert "below the block" in out
    assert "fresh content" in out
    assert "stale content" not in out
    assert out.count(BEGIN_MARKER) == 1


def test_splice_recognizes_a_marker_whose_wording_changed():
    """The begin marker carries prose we reserve the right to reword.

    If an older marker were not recognised, the "neither marker" branch would append a SECOND
    block below the first, and the file would collect one stale copy per release.
    """
    existing = "<!-- dk:generated:begin — some older sentence -->\nold\n" + END_MARKER + "\n"
    out = splice(existing, f"{BEGIN_MARKER}\nnew\n{END_MARKER}\n")
    assert out.count("dk:generated:begin") == 1
    assert "old" not in out


def test_orphan_opening_marker_raises_rather_than_truncating():
    """THE ONE UNRECOVERABLE FAILURE.

    With no closing marker, a splice that "replaces from the opening marker to the end" deletes
    everything below it — and reports success. The file is a hand-written CLAUDE.md. So: refuse.
    """
    existing = f"prose above\n\n{BEGIN_MARKER}\nblock body\n\nprose someone added below\n"
    with pytest.raises(ContextBlockError):
        splice(existing, "anything")


def test_orphan_closing_marker_raises():
    """A stray closing marker makes the NEXT regeneration splice against the wrong bounds."""
    with pytest.raises(ContextBlockError):
        splice(f"prose\n{END_MARKER}\nmore prose\n", "anything")


def test_refresh_context_writes_nothing_when_the_markers_are_broken(tmp_path):
    """Refusing is only a safety property if the bytes on disk are actually untouched."""
    integration = INTEGRATIONS["claude"]()
    path = tmp_path / "AGENTS.md"   # claude's context file since #299
    original = f"notes\n\n{BEGIN_MARKER}\nhalf a block\n"
    path.write_text(original)

    with pytest.raises(ContextBlockError):
        refresh_context(
            tmp_path, integration, project_name="demo", agents=["claude"], packs=[], config={}
        )
    assert path.read_text() == original


def test_refresh_context_is_idempotent(tmp_path):
    integration = INTEGRATIONS["claude"]()
    kwargs = dict(project_name="demo", agents=["claude"], packs=[], config={})

    assert refresh_context(tmp_path, integration, **kwargs) is True
    assert refresh_context(tmp_path, integration, **kwargs) is False
    assert (tmp_path / "AGENTS.md").read_text().count(BEGIN_MARKER) == 1
    assert not (tmp_path / "CLAUDE.md").exists()


def test_refresh_context_appends_to_a_pre_existing_file(tmp_path):
    integration = INTEGRATIONS["claude"]()
    (tmp_path / "AGENTS.md").write_text("# legacy\n\nRules this team wrote by hand.\n")
    refresh_context(
        tmp_path, integration, project_name="demo", agents=["claude"], packs=[], config={}
    )
    body = (tmp_path / "AGENTS.md").read_text()
    assert "Rules this team wrote by hand." in body
    # `/dk-plan` rather than `/dk-mesh`: this test is about the block being APPENDED without
    # eating the prose above it, so its witness should be a command present in every profile.
    # `dk-mesh` is `full`-only, and this call passes no profile.
    assert "`/dk-plan`" in body


# ---------- AGENTS.md is shared: the block is keyed on the file, not the agent ----------


def test_shared_agents_md_block_names_both_owners(tmp_path):
    """2.3: codex and opencode both write AGENTS.md, and the block is now agent-aware.

    Written per-agent with per-agent content, whichever ran second would erase the first one's
    line. The block is therefore a function of the FILE — every configured agent that resolves
    to that path is an owner and is named — so writing it twice is a no-op instead of a race.
    """
    codex, opencode = INTEGRATIONS["codex"](), INTEGRATIONS["opencode"]()
    agents = ["codex", "opencode"]
    assert context_owners(tmp_path, codex, agents) == agents

    refresh_context(
        tmp_path, codex, project_name="demo", agents=agents, packs=[], config={}
    )
    first = (tmp_path / "AGENTS.md").read_text()
    # The second writer produces identical bytes — that is the property, not the ordering.
    assert (
        refresh_context(
            tmp_path, opencode, project_name="demo", agents=agents, packs=[], config={}
        )
        is False
    )
    assert (tmp_path / "AGENTS.md").read_text() == first
    assert "`codex`" in first and "`opencode`" in first


def test_a_shared_file_still_names_every_configured_agent_in_its_header(tmp_path):
    """Owners get the per-agent lines; the header still lists the whole project's agents."""
    refresh_context(
        tmp_path,
        INTEGRATIONS["codex"](),
        project_name="demo",
        agents=["claude", "codex", "opencode"],
        packs=[],
        config={},
    )
    body = (tmp_path / "AGENTS.md").read_text()
    assert "claude, codex, opencode" in body
    # #299: claude reads AGENTS.md too, and it is the one complete file — so claude's hook is
    # named in it whichever agent wrote it.
    assert "plan-before-edit.sh" in body


# ---------- end to end ----------


@pytest.mark.parametrize("agent", list(INTEGRATIONS))
def test_init_writes_a_marker_delimited_block_for_every_agent(agent, tmp_path, monkeypatch):
    _init(tmp_path, monkeypatch, agent, "--distributor", "off")
    path = INTEGRATIONS[agent]().context_file_path(tmp_path)
    body = path.read_text()
    assert BEGIN_MARKER in body and END_MARKER in body
    missing = [name for name, _ in COMMANDS if f"`/{name}`" not in body]
    assert not missing, f"{agent}: {missing}"


def test_init_context_block_lists_the_packs_it_just_installed(tmp_path, monkeypatch):
    """The block is written AFTER the packs are scaffolded — before them there is nothing to read.

    Ordering is the whole test: `refresh_context` reads each pack's installed `pack.yaml`, so
    running it in the per-agent loop (which happens before packs land) would produce a context
    file describing a project with no packs, on a project that has one.
    """
    _init(tmp_path, monkeypatch, "claude", "--distributor", "off", "--packs", "cap")
    body = (tmp_path / "AGENTS.md").read_text()
    assert "`/cap.run`" in body


def test_reinit_with_force_keeps_prose_outside_the_block(tmp_path, monkeypatch):
    """`init --force` used to write the whole context file, discarding the project's own notes."""
    _init(tmp_path, monkeypatch, "claude", "--distributor", "off")
    path = tmp_path / "AGENTS.md"
    path.write_text(path.read_text() + "\n## House rules\n\nNever push to main.\n")

    result = runner.invoke(
        app,
        ["init", "demo", "--profile", "full", "--ai", "claude", "--profile", "full", "--no-git", "--no-interactive", "--force"],
    )
    assert result.exit_code == 0, result.output
    body = path.read_text()
    assert "Never push to main." in body
    assert body.count(BEGIN_MARKER) == 1


def test_upgrade_refreshes_a_stale_block_without_eating_the_prose(tmp_path, monkeypatch):
    """The block was written once at `init` and never again — so it described dk on day one.

    It is a `merge` artifact now, which is what lets `dkify upgrade` rewrite it while leaving
    everything outside the markers alone.
    """
    _init(tmp_path, monkeypatch, "claude", "--distributor", "off")
    path = tmp_path / "AGENTS.md"
    path.write_text(
        "# demo\n\nTeam notes.\n\n"
        f"{BEGIN_MARKER}\nsomething from three releases ago\n{END_MARKER}\n"
    )

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    body = path.read_text()
    assert "Team notes." in body
    assert "something from three releases ago" not in body
    assert "`/dk-distribute`" in body


def test_upgrade_survives_a_context_file_with_a_broken_marker_pair(tmp_path, monkeypatch):
    """The refusal must not become an aborted upgrade.

    `refresh.apply` calls the merge function with nothing around it, so a raised
    `ContextBlockError` would end the run and leave every artifact after it unwritten. The
    artifact catches it and returns the file unchanged; `dkify check` is where it gets reported.
    """
    _init(tmp_path, monkeypatch, "claude", "--distributor", "off")
    path = tmp_path / "AGENTS.md"
    broken = f"notes\n\n{BEGIN_MARKER}\nhalf a block, no end marker\n"
    path.write_text(broken)

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert path.read_text() == broken

    check = runner.invoke(app, ["check"])
    assert "dk:generated:end" in check.output


def test_goose_status_recipe_is_a_valid_recipe_with_tools(tmp_path, monkeypatch):
    """3.2: goose is the one non-Claude agent with a surface for the session brief.

    The `extensions` block is load-bearing — a recipe without it loads, reads instructions that
    say "run these two shell scripts", and has no shell. goose does not report that; it just
    produces prose.
    """
    _init(tmp_path, monkeypatch, "goose", "--distributor", "off")
    recipe = yaml.safe_load((tmp_path / ".goose" / "recipes" / "dk-status.yaml").read_text())
    assert recipe["title"] == "dk-status"
    assert {"type": "builtin", "name": "developer", "timeout": 300, "bundled": True} in recipe[
        "extensions"
    ]
    assert "mesh-status-brief.sh" in recipe["instructions"]
    assert "distributor-status-brief.sh" in recipe["instructions"]

    snippet = yaml.safe_load((tmp_path / ".goose" / "slash-commands.yaml").read_text())
    assert "dk-status" in {c["command"] for c in snippet["slash_commands"]}


# --------------------------------------------------------------- session naming (plan 5.4)


def test_block_carries_the_session_naming_convention():
    """Plan 5.4. One function renders CLAUDE.md, AGENTS.md, GEMINI.md and .goosehints, so a
    rule placed here reaches every agent surface and cannot drift between them."""
    block = render_generated_block("proj", ["claude"], (), config={})
    assert "## Session naming" in block
    assert "<org>/[<program>/]<project>/<focus>[+<role>][#<n>]" in block
    assert "dkify namespace name --focus" in block


def test_session_naming_reaches_every_agent_surface():
    """A convention that only Claude is told about is not a convention. The failure it
    prevents — an unreadable roster — is shared by every agent that holds a session."""
    for agent in ("claude", "goose", "codex", "gemini", "qwen", "cursor", "opencode"):
        block = render_generated_block("proj", [agent], (), config={})
        assert "## Session naming" in block, agent


def test_session_naming_states_the_rules_that_carry_the_failures():
    """Each of these maps to an observed 2026-09-19 failure, not to taste. If one is dropped
    from the block, the failure it prevents comes back."""
    block = render_generated_block("proj", ["claude"], (), config={})
    assert "never the current working directory" in block   # `Dkify upgrade`: 1 name, 3 repos
    assert "will this still be true when the session ends?" in block  # activity-shaped names
    assert "NEW session, not a rename" in block              # renames burned provenance
    assert "One session per working tree" in block           # two sessions, one carbon tree


def test_session_naming_offers_both_session_kinds():
    """Plan 6.10: a spawn suggestion offering only one kind has made the human's decision for
    them. Background stalls silently; interactive lingers. Both were observed."""
    block = render_generated_block("proj", ["claude"], (), config={})
    assert "Background" in block and "interactive" in block
    assert "exit criteria" in block


def test_session_naming_names_no_machine_specific_vocabulary():
    """The registry is user-level and this block is committed to a repo that travels between
    machines. Baking one developer's org into everyone's checkout is exactly the drift the
    user-level registry exists to avoid."""
    block = render_generated_block("proj", ["claude"], (), config={})
    naming = block.split("## Session naming", 1)[1].split("##", 1)[0]
    for machine_specific in ("dk/dkos", "blai/", "carbon-stack", "~/.dk/namespace.yaml"):
        assert machine_specific not in naming, machine_specific
