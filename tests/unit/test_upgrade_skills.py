"""Canonical upgrade skill adapter contracts; semantic review needs a real session."""

from pathlib import Path

import pytest

from dkify import render

COMMANDS = Path(__file__).resolve().parents[2] / "src/dkify/share/commands"


@pytest.fixture
def upgrade_source():
    path = COMMANDS / "dk-upgrade.md"
    meta, body = render.split_frontmatter(path.read_text(encoding="utf-8"))
    return render.Source("dk-upgrade", "packaged", path, meta, body)


@pytest.mark.parametrize("agent", render.AGENTS)
def test_upgrade_skill_renders_native_handoffs(upgrade_source, agent):
    """One canonical source supplies all supported surfaces without extra metadata.

    A by-name agent has no slash command: its skill carries no `argument-hint`, and its body calls a
    sibling as `$dk-<name>` rather than `/dk-<name>`. `render.BY_NAME` is that set — codex and agy.
    """
    text = render.skill(upgrade_source, agent)
    meta, body = render.split_frontmatter(text)
    assert meta["name"] == "dk-upgrade"
    assert meta["description"] == upgrade_source.meta["description"]
    assert set(meta) == ({"name", "description"} if agent in render.BY_NAME else
                         {"name", "description", "argument-hint"})
    assert render.invocation("dk-memory-audit", agent) in body
    assert ("/dk-memory-audit" not in body) if agent in render.BY_NAME else ("$dk-memory-audit" not in body)
    assert "`dkify --json doctor`" in body
    assert body.rstrip().endswith("$ARGUMENTS")


def test_upgrade_skill_discovered_from_resolved_canonical_source(monkeypatch, tmp_path):
    """Discovery does not depend on installation of the optional sibling audit skill."""
    source = COMMANDS / "dk-upgrade.md"
    selected = []

    def shared(subdir, project, suffix):
        selected.append((subdir, project, suffix))
        return {source.name: ("packaged", source)}

    monkeypatch.setattr(render.paths, "list_shared", shared)
    sources = render.load_sources("commands", tmp_path)
    assert selected == [("commands", tmp_path, ".md")]
    assert [s.name for s in sources] == ["dk-upgrade"]
    assert sources[0].path == source
    assert sources[0].layer == "packaged"
