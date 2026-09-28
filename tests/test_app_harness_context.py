"""`## App commands` in the generated context block (spec 015 US-8, FR-022, T023).

The section names what `upgrade` renders: every command of every harness this dkify
accepts, sorted by harness then verb, with a repo-relative link to each declared `rules`
file and never its content. A project with no harness gets the block it got before
harnesses existed, byte for byte. [NOHRN]
"""
from __future__ import annotations

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import context as ctx
from dkify.scaffold import manifest as mf
from dkify.scaffold.context import render_generated_block
from tests.app_harness_fixtures import make_harness

runner = CliRunner()
AGENTS = ("claude", "codex", "goose")
RULES = "Never touch the production bucket. RULES-SENTINEL-7f3a\n"


def _block(root, agents=AGENTS) -> str:
    return render_generated_block(root.name, list(agents), (), config={}, project_root=root)


def _without_section(root, monkeypatch, agents=AGENTS) -> str:
    """The block with the section's builder removed: the pre-T023 renderer."""
    with monkeypatch.context() as m:
        m.setattr(ctx, "_app_command_lines", lambda *_a, **_k: [])
        return _block(root, agents)


def _section(block: str) -> str:
    start = block.index("## App commands")
    return block[start:block.index("## This project and the tool")]


# ---------- no harness: byte-identical ----------


def test_no_harness_dir_is_byte_identical(tmp_path, monkeypatch):
    block = _block(tmp_path)
    assert "## App commands" not in block
    assert block == _without_section(tmp_path, monkeypatch)


@pytest.mark.parametrize("setup", ["empty_dir", "no_manifest", "invalid_only"])
def test_no_valid_harness_is_byte_identical(tmp_path, monkeypatch, setup):
    before = _block(tmp_path)
    (tmp_path / "harness").mkdir()
    if setup == "no_manifest":
        (tmp_path / "harness" / "dataset").mkdir()
    elif setup == "invalid_only":
        make_harness(tmp_path, "dataset", extra={"version": 7, "skills": []})
    after = _block(tmp_path)
    assert after == before == _without_section(tmp_path, monkeypatch)


def test_block_without_a_project_root_is_unchanged():
    assert "## App commands" not in render_generated_block("demo", ["claude"], (), config={})


# ---------- the section ----------


def test_section_sits_between_domain_packs_and_the_orientation(tmp_path):
    make_harness(tmp_path, "dataset")
    block = _block(tmp_path)
    assert (block.index("## Domain packs") < block.index("## App commands")
            < block.index("## This project and the tool"))


def test_rows_sorted_by_harness_then_verb(tmp_path):
    make_harness(tmp_path, "zeta", skills={"retire": "r\n", "audit": "a\n"})
    make_harness(tmp_path, "alpha", skills={"status": {"description": "Show status."},
                                            "onboard": {"description": "Onboard it."}})
    section = _section(_block(tmp_path))
    ids = [line.split("`")[1] for line in section.splitlines() if line.startswith("- `")]
    assert ids == ["alpha-onboard", "alpha-status", "zeta-audit", "zeta-retire"]
    assert section.index("### `alpha`") < section.index("### `zeta`")
    assert "- `alpha-onboard` — Onboard it." in section
    assert "- `alpha-status` — Show status." in section


def test_ids_are_dashed_and_the_invocation_is_named_per_agent(tmp_path):
    make_harness(tmp_path, "dataset")
    section = _section(_block(tmp_path))
    assert "`/<id>` in claude and goose, `$<id>` in codex." in section
    assert "dataset.onboard" not in section
    only_claude = _section(_block(tmp_path, agents=("claude",)))
    assert "`/<id>` in claude." in only_claude and "$<id>" not in only_claude


def test_rules_are_linked_never_copied(tmp_path):
    make_harness(tmp_path, "dataset", rules=RULES)
    make_harness(tmp_path, "metrics")
    section = _section(_block(tmp_path))
    assert section.count("Rules: ") == 1
    assert "Rules: `harness/dataset/RULES.md`" in section
    assert "RULES-SENTINEL" not in section


def test_rules_link_is_normalized(tmp_path):
    hdir = make_harness(tmp_path, "dataset", extra={"rules": "./docs/rules.md"})
    (hdir / "docs").mkdir()
    (hdir / "docs" / "rules.md").write_text(RULES)
    assert "Rules: `harness/dataset/docs/rules.md`" in _section(_block(tmp_path))


def test_invalid_harness_is_omitted_not_raised(tmp_path):
    make_harness(tmp_path, "dataset")
    make_harness(tmp_path, "broken", extra={"skills": "not-a-list"})
    section = _section(_block(tmp_path))
    assert "dataset-onboard" in section
    assert "broken" not in section


def test_registry_refused_harness_is_omitted(tmp_path):
    # A003: `data` and `data-set` overlap on a dash prefix, so `data-set` is refused.
    make_harness(tmp_path, "data", skills={"set-x": "x\n"})
    make_harness(tmp_path, "data-set", skills={"y": "y\n"})
    section = _section(_block(tmp_path))
    assert "`data-set-x`" in section
    assert "data-set-y" not in section and "### `data-set`" not in section


def test_harness_whose_requires_excludes_this_dkify_is_omitted(tmp_path):
    make_harness(tmp_path, "dataset")
    make_harness(tmp_path, "future", extra={"requires": {"dkify": ">=99"}})
    section = _section(_block(tmp_path))
    assert "dataset-onboard" in section and "future" not in section


def test_a_failing_registry_omits_the_section(tmp_path, monkeypatch):
    from dkify.command_registry import Registry

    make_harness(tmp_path, "dataset")

    def boom(*_a, **_k):
        raise RuntimeError("catalog unreadable")

    monkeypatch.setattr(Registry, "build", classmethod(boom))
    assert "## App commands" not in _block(tmp_path)


def test_rendering_the_section_writes_nothing(tmp_path):
    make_harness(tmp_path, "dataset", rules=RULES)
    before = mf.tree_hash(tmp_path)
    _block(tmp_path)
    assert mf.tree_hash(tmp_path) == before


# ---------- US-8 black box ----------


def test_upgrade_puts_the_commands_in_every_context_copy(scaffold_factory):
    root = scaffold_factory(agents=AGENTS)
    make_harness(root, "dataset", skills={v: f"Do {v}.\n" for v in ("onboard", "status")},
                 rules=RULES)
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output

    agents_md = (root / "AGENTS.md").read_text()
    for text in (agents_md, (root / ".goosehints").read_text()):
        section = _section(text)
        assert "- `dataset-onboard` — The onboard command." in section
        assert "- `dataset-status` — The status command." in section
        assert "Rules: `harness/dataset/RULES.md`" in section

    # No per-agent rules file: the content lives only in the harness, nowhere else.
    for path in root.rglob("*"):
        rel = path.relative_to(root)
        if not path.is_file() or rel.parts[0] in ("harness", ".git"):
            continue
        assert "RULES-SENTINEL" not in path.read_text(errors="ignore"), rel
        assert "rules" not in path.name.lower() or rel.parts[0] == ".dk", rel

    again = runner.invoke(app, ["upgrade", "--check"])
    assert again.exit_code == 0, again.output


def test_removing_the_harness_removes_the_section(scaffold_factory):
    root = scaffold_factory(agents=AGENTS)
    pristine = (root / "AGENTS.md").read_bytes()
    make_harness(root, "dataset")
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert b"## App commands" in (root / "AGENTS.md").read_bytes()
    (root / "harness" / "dataset" / "harness.yaml").unlink()
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert (root / "AGENTS.md").read_bytes() == pristine
