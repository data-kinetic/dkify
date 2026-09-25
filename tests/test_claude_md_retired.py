"""#299: dkify renders no CLAUDE.md. AGENTS.md is the one complete context file.

Claude Code reads AGENTS.md itself when a project has no CLAUDE.md (v2.1.277), so a full
copy of the block in CLAUDE.md is a duplicate that drifts — and, while it exists, it is what
Claude reads INSTEAD of AGENTS.md. The settled scope (issue comments):

  1. claude lists AGENTS.md as its context file; no CLAUDE.md is rendered;
  2. a deleted CLAUDE.md is never recreated and leaves the manifest;
  3. `claude.context_file: CLAUDE.md` keeps rendering it for an older Claude Code;
  4. the block stops saying each per-agent file exists because each CLI loads it AUTOMATICALLY;
  5. `dkify doctor` flags a leftover duplicate CLAUDE.md.
"""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from dkify.cli import app
from dkify.doctor import collect
from dkify.scaffold import manifest as mf
from dkify.scaffold.context import BEGIN_MARKER, END_MARKER, render_generated_block

runner = CliRunner()


def _init(root: Path, monkeypatch, ai: str = "claude") -> Path:
    monkeypatch.chdir(root)
    result = runner.invoke(
        app, ["init", "demo", "--ai", ai, "--no-git", "--no-runtime", "--no-interactive"]
    )
    assert result.exit_code == 0, result.output
    return root


def _old_full_block(root: Path) -> str:
    """What a 2.x `init` wrote into CLAUDE.md: the whole generated block, owner-narrowed."""
    return render_generated_block("demo", ["claude"], (), config={}, project_root=root)


def _as_2x_project(root: Path, claude_md: str) -> None:
    """A project scaffolded by 2.x: CLAUDE.md on disk and recorded in the manifest."""
    (root / "CLAUDE.md").write_text(claude_md)
    m = mf.load(root)
    m.entries["CLAUDE.md"] = mf.Entry(
        sha256=mf.sha256_file(root / "CLAUDE.md"), cls="merge",
        source="dkify.scaffold.context:render_generated_block", owner="core", agent="claude",
    )
    mf.save(root, m, dkify_version="2.5.1")


def test_init_renders_agents_md_and_no_claude_md(tmp_path, monkeypatch):
    root = _init(tmp_path, monkeypatch)
    assert not (root / "CLAUDE.md").exists()
    body = (root / "AGENTS.md").read_text()
    assert "plan-before-edit.sh" in body, "claude's discipline line is in the one file"
    assert (root / ".claude" / "skills" / "dk-plan" / "SKILL.md").is_file(), "skills unchanged"
    assert "CLAUDE.md" not in mf.load(root).entries


def test_upgrade_does_not_create_claude_md(tmp_path, monkeypatch):
    """The acceptance line: `dkify upgrade` on a project with no CLAUDE.md does not create one,
    and `.claude/skills/` rendering is unchanged."""
    root = _init(tmp_path, monkeypatch)
    skills = {p: p.read_bytes() for p in (root / ".claude" / "skills").rglob("*") if p.is_file()}

    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert not (root / "CLAUDE.md").exists()
    after = {p: p.read_bytes() for p in (root / ".claude" / "skills").rglob("*") if p.is_file()}
    assert after == skills


def test_a_2x_claude_md_holding_only_the_block_is_retired(tmp_path, monkeypatch):
    root = _init(tmp_path, monkeypatch)
    _as_2x_project(root, _old_full_block(root))

    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1, check.output
    assert "would remove" in check.output and "CLAUDE.md" in check.output
    assert (root / "CLAUDE.md").exists(), "--check writes nothing"

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert not (root / "CLAUDE.md").exists()
    assert "CLAUDE.md" not in mf.load(root).entries
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0


def test_a_deleted_claude_md_is_never_recreated_and_leaves_the_manifest(tmp_path, monkeypatch):
    """Item 2: absence is a decline. Before, CLAUDE.md was a `merge` artifact and an absent
    merge file was re-merged on every upgrade and `context refresh`."""
    root = _init(tmp_path, monkeypatch)
    _as_2x_project(root, _old_full_block(root))
    (root / "CLAUDE.md").unlink()

    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert not (root / "CLAUDE.md").exists()
    assert "CLAUDE.md" not in mf.load(root).entries
    assert runner.invoke(app, ["context", "refresh"]).exit_code == 0
    assert not (root / "CLAUDE.md").exists()


def test_a_claude_md_with_the_projects_notes_keeps_every_byte_and_imports_agents_md(
    tmp_path, monkeypatch
):
    """Never delete what is outside the markers. The file stays; its stale full block becomes
    the one-line import, because while CLAUDE.md exists Claude reads it instead of AGENTS.md."""
    from dkify.scaffold.context import CLAUDE_BRIDGE_BLOCK

    root = _init(tmp_path, monkeypatch)
    notes = "# House rules\n\nNever push to main.\n\n"
    tail = "\n## Appendix\n\nMine.\n"
    _as_2x_project(root, notes + _old_full_block(root) + tail)

    assert any(f.code == "DK028" for f in collect(root))
    assert runner.invoke(app, ["upgrade"]).exit_code == 0

    body = (root / "CLAUDE.md").read_text()
    # Byte for byte outside the markers: what preceded the old block, and everything after
    # its end marker (the block's own trailing newline, then the appendix).
    assert body == notes + CLAUDE_BRIDGE_BLOCK.rstrip("\n") + "\n" + tail
    assert body.count(BEGIN_MARKER) == 1 and body.count(END_MARKER) == 1
    assert "## Commands" not in body, "no second copy of the block"
    assert not any(f.code == "DK028" for f in collect(root))
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0


def test_doctor_flags_a_leftover_duplicate(tmp_path, monkeypatch):
    root = _init(tmp_path, monkeypatch)
    assert not any(f.code == "DK028" for f in collect(root))
    (root / "CLAUDE.md").write_text(_old_full_block(root))

    [finding] = [f for f in collect(root) if f.code == "DK028"]
    assert finding.level == "warn"
    assert "duplicate" in finding.title
    assert finding.remedy.startswith("dkify upgrade")


def test_the_switch_keeps_claude_md_for_an_older_claude_code(tmp_path, monkeypatch):
    """Item 3: `claude.context_file: CLAUDE.md`."""
    root = _init(tmp_path, monkeypatch)
    set_ = runner.invoke(app, ["config", "set", "claude.context_file", "CLAUDE.md"])
    assert set_.exit_code == 0, set_.output

    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    body = (root / "CLAUDE.md").read_text()
    assert "## Commands" in body and "plan-before-edit.sh" in body
    assert not any(f.code == "DK028" for f in collect(root))
    assert "`CLAUDE.md` carries a copy of this block" in (root / "AGENTS.md").read_text()
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0


def test_agents_md_is_the_union_even_when_cursor_writes_it(tmp_path, monkeypatch):
    """Item 2 of the issue body: the early return in `refresh_canonical_context` left AGENTS.md
    owner-narrowed to cursor, so Claude's hook and goose's `/dk-status` never reached it."""
    root = _init(tmp_path, monkeypatch, ai="cursor,claude,goose")
    body = (root / "AGENTS.md").read_text()
    assert "plan-before-edit.sh" in body
    assert "/dk-status" in body
    assert "`cursor`" in body
    assert "AUTOMATICALLY" not in body
    assert not (root / "CLAUDE.md").exists()
    assert runner.invoke(app, ["context", "refresh"]).exit_code == 0
    assert (root / "AGENTS.md").read_text() == body, "no flip between the two routes"
