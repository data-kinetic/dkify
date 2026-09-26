"""#299: AGENTS.md is the one complete context file; CLAUDE.md is a thin dkify-managed pointer.

The pointer — `@AGENTS.md` between dkify's markers, nothing else of dkify's — exists because
Claude Code does not read AGENTS.md everywhere: not on Bedrock/Vertex/Foundry, not before
v2.1.277, not when `/config` restricts it to CLAUDE.md. Deleting CLAUDE.md (round 1) left
those users with no context at all.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.doctor import collect
from dkify.scaffold import manifest as mf
from dkify.scaffold.context import BEGIN_MARKER, END_MARKER, render_generated_block

runner = CliRunner()


@pytest.fixture(autouse=True)
def _cached_init(monkeypatch, scaffold_factory):
    monkeypatch.scaffold_factory = scaffold_factory


def _pointer() -> str:
    from dkify.scaffold.context import CLAUDE_POINTER_BLOCK

    return CLAUDE_POINTER_BLOCK


def _init(root: Path, monkeypatch, ai: str = "claude", *, fresh: bool = False) -> Path:
    if not fresh and not any(root.iterdir()):
        return monkeypatch.scaffold_factory(agents=tuple(ai.split(",")), distributor="on",
                                            destination=root)
    monkeypatch.chdir(root)
    result = runner.invoke(
        app, ["init", "demo", "--ai", ai, "--no-git", "--no-runtime", "--no-interactive"]
    )
    assert result.exit_code == 0, result.output
    return root


def _old_full_block(root: Path) -> str:
    """What a 2.x `init` wrote into CLAUDE.md: the whole generated block."""
    return render_generated_block("demo", ["claude"], (), config={}, project_root=root)


def _as_2x_project(root: Path, claude_md: str) -> None:
    (root / "CLAUDE.md").write_text(claude_md)
    m = mf.load(root)
    m.entries["CLAUDE.md"] = mf.Entry(
        sha256=mf.sha256_file(root / "CLAUDE.md"), cls="merge",
        source="dkify.scaffold.context:render_generated_block", owner="core", agent="claude",
    )
    mf.save(root, m, dkify_version="2.5.1")


def _dk028(root: Path) -> list:
    return [f for f in collect(root) if f.code == "DK028"]


def test_init_writes_the_pointer_and_agents_md_holds_the_block(tmp_path, monkeypatch):
    root = _init(tmp_path, monkeypatch, fresh=True)
    assert (root / "CLAUDE.md").read_text() == _pointer()
    body = (root / "AGENTS.md").read_text()
    assert "## Commands" in body and "plan-before-edit.sh" in body
    assert "CLAUDE.md" in mf.load(root).entries
    assert not _dk028(root)
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0


def test_upgrade_turns_a_2x_full_block_into_the_pointer(tmp_path, monkeypatch):
    root = _init(tmp_path, monkeypatch)
    _as_2x_project(root, _old_full_block(root))
    assert [f.title for f in _dk028(root)] == ["CLAUDE.md still carries the full old dkify block"]

    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 1
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert (root / "CLAUDE.md").read_text() == _pointer()
    assert not _dk028(root)
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0


def test_notes_outside_the_markers_are_kept_byte_for_byte(tmp_path, monkeypatch):
    root = _init(tmp_path, monkeypatch)
    notes, tail = "# House rules\n\nNever push to main.\n\n", "\n## Appendix\n\nMine.\n"
    _as_2x_project(root, notes + _old_full_block(root) + tail)

    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    body = (root / "CLAUDE.md").read_text()
    assert body == notes + _pointer().rstrip("\n") + "\n" + tail
    assert "## Commands" not in body


def test_a_hand_edited_block_is_replaced_with_a_warning(tmp_path, monkeypatch):
    """Inside the markers is dkify's (the marker contract), but an edit there is announced."""
    root = _init(tmp_path, monkeypatch)
    _as_2x_project(root, _old_full_block(root))
    path = root / "CLAUDE.md"
    path.write_text(path.read_text().replace("## Commands", "## Commands (edited by me)"))

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert "hand-edited dkify block" in " ".join(result.output.split())
    assert path.read_text() == _pointer()


def test_a_deleted_claude_md_comes_back_as_the_pointer_only(tmp_path, monkeypatch):
    root = _init(tmp_path, monkeypatch)
    (root / "CLAUDE.md").unlink()
    [finding] = _dk028(root)
    assert finding.level == "info" and "missing" in finding.title

    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert (root / "CLAUDE.md").read_text() == _pointer()


def test_notes_with_no_block_gain_the_pointer(tmp_path, monkeypatch):
    root = tmp_path
    (root / "CLAUDE.md").write_text("# mine\n")
    _init(root, monkeypatch)
    assert (root / "CLAUDE.md").read_text() == "# mine\n\n" + _pointer()


def test_crlf_is_kept(tmp_path, monkeypatch):
    root = tmp_path
    (root / "CLAUDE.md").write_bytes(b"# mine\r\nline two\r\n")
    _init(root, monkeypatch)
    raw = (root / "CLAUDE.md").read_bytes()
    assert raw.startswith(b"# mine\r\nline two\r\n\r\n")
    assert b"\n" not in raw.replace(b"\r\n", b""), "a bare LF crept into a CRLF file"
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert (root / "CLAUDE.md").read_bytes() == raw, "idempotent"


def test_two_dkify_blocks_collapse_to_one_pointer(tmp_path, monkeypatch):
    root = _init(tmp_path, monkeypatch)
    block = _old_full_block(root)
    (root / "CLAUDE.md").write_text("top\n\n" + block + "\nmiddle\n\n" + block + "\nbottom\n")

    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    body = (root / "CLAUDE.md").read_text()
    assert body.count(BEGIN_MARKER) == 1 and body.count(END_MARKER) == 1
    assert "@AGENTS.md" in body and "## Commands" not in body
    for kept in ("top", "middle", "bottom"):
        assert kept in body


def test_a_symlink_to_agents_md_is_never_written_through(tmp_path, monkeypatch):
    """Critical: the pointer spliced through `CLAUDE.md -> AGENTS.md` replaced AGENTS.md's
    whole block with an import of itself."""
    root = tmp_path
    os.symlink("AGENTS.md", root / "CLAUDE.md")
    _init(root, monkeypatch)
    agents_md = (root / "AGENTS.md").read_text()
    assert "## Commands" in agents_md and "\n@AGENTS.md\n" not in agents_md
    assert (root / "CLAUDE.md").is_symlink()

    for argv in (["context", "refresh", "--agent", "claude"], ["context", "refresh"],
                 ["upgrade"], ["upgrade"]):
        result = runner.invoke(app, argv)
        assert result.exit_code == 0, (argv, result.output)
        assert (root / "AGENTS.md").read_text() == agents_md, argv
    assert (root / "CLAUDE.md").is_symlink()
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0
    assert not _dk028(root)


def test_the_escape_hatch_renders_the_full_block(tmp_path, monkeypatch):
    root = _init(tmp_path, monkeypatch)
    assert runner.invoke(app, ["config", "set", "claude.context_file", "CLAUDE.md"]).exit_code == 0
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    body = (root / "CLAUDE.md").read_text()
    assert "## Commands" in body and "\n@AGENTS.md\n" not in body
    assert not _dk028(root)
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0


def test_agents_md_is_the_union_even_when_cursor_writes_it(tmp_path, monkeypatch):
    root = _init(tmp_path, monkeypatch, ai="cursor,claude,goose")
    body = (root / "AGENTS.md").read_text()
    assert "plan-before-edit.sh" in body and "/dk-status" in body and "`cursor`" in body
    assert "AUTOMATICALLY" not in body
    assert runner.invoke(app, ["context", "refresh", "--agent", "claude"]).exit_code == 0
    assert (root / "AGENTS.md").read_text() == body, "--agent must not narrow AGENTS.md"
    assert runner.invoke(app, ["context", "refresh"]).exit_code == 0
    assert (root / "AGENTS.md").read_text() == body


# ---------- round 2: `AGENTS.md -> CLAUDE.md`, and one symlink rule for every context file ----------

import pytest  # noqa: E402

from dkify.scaffold.context import CANONICAL_CONTEXT_REL  # noqa: E402


def _agents_link_layout(root: Path, *, notes: str = "") -> None:
    """The 2.x layout: a real CLAUDE.md holding the block, AGENTS.md a symlink to it."""
    (root / "CLAUDE.md").write_text(notes + _old_full_block(root))
    (root / "AGENTS.md").unlink(missing_ok=True)
    os.symlink("CLAUDE.md", root / "AGENTS.md")


def _no_self_import(root: Path) -> str:
    body = (root / "AGENTS.md").read_text()
    assert "## Commands" in body, "AGENTS.md lost the block"
    assert "\n@AGENTS.md\n" not in body, "AGENTS.md became a self-import"
    return body


@pytest.mark.parametrize("entry", ["init", "refresh", "upgrade"])
def test_agents_link_to_a_block_only_claude_md_is_repaired(tmp_path, monkeypatch, entry):
    root = tmp_path
    if entry == "init":
        _agents_link_layout(root)
        _init(root, monkeypatch)
    else:
        _init(root, monkeypatch)
        _agents_link_layout(root)
        if entry == "upgrade":
            check = runner.invoke(app, ["upgrade", "--check"])
            assert check.exit_code == 1, check.output
            assert (root / "AGENTS.md").is_symlink(), "--check wrote"
        result = runner.invoke(app, ["context", "refresh"] if entry == "refresh" else ["upgrade"])
        assert result.exit_code == 0, result.output

    assert not (root / "AGENTS.md").is_symlink()
    body = _no_self_import(root)
    assert (root / "CLAUDE.md").read_text() == _pointer()
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0
    assert (root / "AGENTS.md").read_text() == body, "idempotent"
    assert not _dk028(root)


@pytest.mark.parametrize("entry", ["init", "refresh", "upgrade"])
def test_agents_link_to_a_claude_md_with_notes_is_left_alone(tmp_path, monkeypatch, entry):
    root = tmp_path
    notes = "# Our rules\n\nNever push to main.\n\n"
    if entry == "init":
        _agents_link_layout(root, notes=notes)
        _init(root, monkeypatch)
    else:
        _init(root, monkeypatch)
        _agents_link_layout(root, notes=notes)
    before = (root / "CLAUDE.md").read_text()
    for argv in (["context", "refresh"], ["upgrade"], ["upgrade"]):
        assert runner.invoke(app, argv).exit_code == 0, argv
    assert (root / "AGENTS.md").is_symlink()
    assert (root / "CLAUDE.md").read_text() == before, "wrote through the link"
    _no_self_import(root)
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0
    [finding] = _dk028(root)
    assert "holds your notes" in finding.title and "rm AGENTS.md" in finding.remedy


def test_symlinks_in_both_directions_cannot_loop(tmp_path, monkeypatch):
    root = _init(tmp_path, monkeypatch)
    (root / "AGENTS.md").unlink()
    (root / "CLAUDE.md").unlink()
    os.symlink("CLAUDE.md", root / "AGENTS.md")
    os.symlink("AGENTS.md", root / "CLAUDE.md")
    for argv in (["context", "refresh"], ["upgrade"], ["upgrade", "--check"]):
        result = runner.invoke(app, argv)
        assert result.exception is None or isinstance(result.exception, SystemExit), (
            argv, result.output, result.exception)
    assert (root / "AGENTS.md").is_symlink() and (root / "CLAUDE.md").is_symlink()
    assert "AGENTS.md is a symlink loop" in [f.title for f in _dk028(root)]
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0


def test_the_rule_covers_every_agents_own_file(tmp_path, monkeypatch):
    """GEMINI.md -> AGENTS.md is a fine layout: left alone, AGENTS.md intact, nothing reported.
    `.goosehints` -> elsewhere is never written through, and is reported."""
    root = _init(tmp_path, monkeypatch, ai="claude,gemini,goose")
    (root / "GEMINI.md").unlink()
    os.symlink(CANONICAL_CONTEXT_REL, root / "GEMINI.md")
    (root / "notes.txt").write_text("mine\n")
    (root / ".goosehints").unlink()
    os.symlink("notes.txt", root / ".goosehints")
    agents_md = (root / "AGENTS.md").read_text()

    for argv in (["context", "refresh"], ["upgrade"]):
        assert runner.invoke(app, argv).exit_code == 0, argv
    assert (root / "AGENTS.md").read_text() == agents_md
    assert (root / "notes.txt").read_text() == "mine\n"
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0
    assert [f.title for f in _dk028(root)] == [".goosehints is a symlink"]


# ---------- round 3: a partial refresh repairs the whole layout or none of it ----------


@pytest.mark.parametrize("agent", ["gemini", "goose", "claude"])
def test_a_partial_refresh_completes_the_layout_repair(tmp_path, monkeypatch, agent):
    """Bugbot on 19f331d: `--agent gemini` replaced the 2.x link with a real AGENTS.md but left
    CLAUDE.md holding the full block and AGENTS.md un-rendered — half a layout."""
    root = _init(tmp_path, monkeypatch, ai="claude,gemini,goose")
    expected_agents_md = (root / "AGENTS.md").read_text()
    _agents_link_layout(root)

    result = runner.invoke(app, ["context", "refresh", "--agent", agent])
    assert result.exit_code == 0, result.output

    assert not (root / "AGENTS.md").is_symlink()
    assert (root / "AGENTS.md").read_text() == expected_agents_md, "AGENTS.md not re-rendered"
    assert (root / "CLAUDE.md").read_text() == _pointer(), "CLAUDE.md kept the full block"
    assert not _dk028(root)
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0


def test_a_partial_refresh_leaves_a_notes_layout_untouched(tmp_path, monkeypatch):
    root = _init(tmp_path, monkeypatch, ai="claude,gemini")
    _agents_link_layout(root, notes="# ours\n\n")
    before = (root / "CLAUDE.md").read_bytes()
    assert runner.invoke(app, ["context", "refresh", "--agent", "gemini"]).exit_code == 0
    assert (root / "AGENTS.md").is_symlink()
    assert (root / "CLAUDE.md").read_bytes() == before


def test_an_init_rerun_completes_the_layout_repair(tmp_path, monkeypatch):
    """Audit: `init --force` over the 2.x link lands in the 3.0 layout in one go."""
    root = _init(tmp_path, monkeypatch, ai="claude,gemini", fresh=True)
    _agents_link_layout(root)
    result = runner.invoke(app, ["init", "demo", "--ai", "claude,gemini", "--no-git",
                                 "--no-runtime", "--no-interactive", "--force"])
    assert result.exit_code == 0, result.output
    assert not (root / "AGENTS.md").is_symlink()
    _no_self_import(root)
    assert (root / "CLAUDE.md").read_text() == _pointer()
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0


def test_dk028_names_the_real_reason_when_claude_is_not_configured(tmp_path, monkeypatch):
    """Review: with claude not configured, a block-only CLAUDE.md was reported as "holds your
    notes" — the refusal was about the agent list, not notes."""
    root = _init(tmp_path, monkeypatch, ai="gemini")
    (root / "CLAUDE.md").write_text(_old_full_block(root))
    (root / "AGENTS.md").unlink()
    os.symlink("CLAUDE.md", root / "AGENTS.md")

    [finding] = _dk028(root)
    assert "claude is not configured" in finding.title
    assert "notes" not in finding.title
    assert finding.remedy.startswith("rm AGENTS.md && dkify upgrade")
