"""`dkify pack add` signals the pack deprecation on stderr only (spec 015 US-9, FR-030).

The install, stdout and the exit code are what they were before the notice: the notice
is one line on stderr, printed on every invocation, success or failure.
"""
from __future__ import annotations

import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.packs import PACK_DEPRECATION
from dkify.scaffold import manifest as mf

runner = CliRunner()
NOTICE = "packs are deprecated and will be removed in dkify 4.0"


def test_notice_text():
    assert PACK_DEPRECATION == ("packs are deprecated and will be removed in dkify 4.0; "
                                "move app tooling to harness/<name>/harness.yaml")


def test_pack_add_installs_as_before_and_warns_on_stderr(scaffold_factory):
    root = scaffold_factory(agents=("claude", "codex", "goose"))
    result = runner.invoke(app, ["pack", "add", "cap", "--yes"])

    assert result.exit_code == 0, result.output
    assert result.stderr.strip() == PACK_DEPRECATION
    assert NOTICE not in result.stdout
    assert "installed pack cap" in result.stdout

    config = yaml.safe_load((root / ".dk/config.yaml").read_text())
    assert "cap" in config["packs"]
    rows = {rel for rel, e in mf.load(root).entries.items() if e.owner == "pack:cap"}
    assert ".claude/skills/cap-setup/SKILL.md" in rows
    assert ".codex/skills/cap-setup/SKILL.md" in rows
    assert ".goose/recipes/cap-setup.yaml" in rows
    for rel in rows:
        assert (root / rel).exists(), rel


def test_unknown_pack_keeps_its_exit_code(scaffold_factory):
    root = scaffold_factory()
    before = mf.tree_hash(root)
    result = runner.invoke(app, ["pack", "add", "no-such-pack", "--yes"])
    assert result.exit_code == 1
    assert NOTICE in result.stderr and NOTICE not in result.stdout
    assert mf.tree_hash(root) == before


def test_outside_a_project_keeps_its_exit_code(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["pack", "add", "cap", "--yes"])
    assert result.exit_code == 1
    assert "No .dk/ here" in result.stdout
    assert NOTICE in result.stderr
