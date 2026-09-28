"""Cached scaffolds match a real init and remain independent. [NOLOG]"""

import hashlib
import json
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app


def _tree(root: Path) -> dict[str, str]:
    result = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file() or ".git" in path.relative_to(root).parts:
            continue
        if path.name == "dkify.sqlite" or "__pycache__" in path.parts:
            continue
        relative = path.relative_to(root).as_posix()
        if relative == ".goose/slash-commands.yaml":
            continue
        content = path.read_bytes()
        if relative == ".dk/manifest.json":
            manifest = json.loads(content)
            manifest["entries"][".goose/slash-commands.yaml"]["sha256"] = "<volatile>"
            content = json.dumps(manifest, sort_keys=True).encode()
        result[relative] = hashlib.sha256(content).hexdigest()
    return result


def test_factory_copy_matches_a_fresh_init(scaffold_factory, tmp_path, monkeypatch):
    cached = scaffold_factory(profile="full", agents=("claude", "goose"), distributor="on")
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    monkeypatch.chdir(fresh)
    result = CliRunner().invoke(
        app, ["init", "demo", "--ai", "claude,goose", "--profile", "full",
              "--distributor", "on", "--no-git", "--no-interactive"]
    )
    assert result.exit_code == 0, result.output
    assert _tree(cached) == _tree(fresh)
    paths = yaml.safe_load((cached / ".goose/slash-commands.yaml").read_text())
    assert all(str(cached) in row["recipe_path"] for row in paths["slash_commands"])


def test_factory_copies_are_independent(scaffold_factory):
    first = scaffold_factory()
    (first / ".dk/memory/lessons.md").write_text("mutated\n")
    second = scaffold_factory()
    assert first != second
    assert (second / ".dk/memory/lessons.md").read_text() != "mutated\n"


def test_a_failed_build_leaves_no_cache_entry(scaffold_factory, _scaffold_cache, monkeypatch):
    """A build that raises is not cached, half-made or whole; the next call rebuilds (#498)."""
    from dkify import commands

    # A `pre_init` file no other test uses gives this test its own cache key, so the build
    # really runs here whatever this worker has already cached.
    inputs = {"pre_init": {"regression-498.txt": "cache poison\n"}}
    root = _scaffold_cache["root"]
    before = sorted(p.name for p in root.iterdir()) if root.exists() else []
    trees = dict(_scaffold_cache["trees"])

    def broken(templates_dir):
        raise RuntimeError("catalog unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(commands, "load_catalog", broken)
        with pytest.raises(AssertionError, match="catalog unavailable"):
            scaffold_factory(**inputs)

    assert sorted(p.name for p in root.iterdir()) == before
    assert _scaffold_cache["trees"] == trees

    project = scaffold_factory(**inputs)
    assert (project / ".dk/manifest.json").is_file()
    assert (project / "regression-498.txt").read_text() == "cache poison\n"
    assert len(_scaffold_cache["trees"]) == len(trees) + 1


def test_rc1_fixture_is_an_rc1_consumer(rc1_project):
    config = yaml.safe_load((rc1_project / ".dk/config.yaml").read_text())
    assert config["version"] == "3.0.0rc1"
    assert (rc1_project / ".dk/distributor/src/dkd/cli.py").is_file()
    assert (rc1_project / ".dk/commands/dk-plan.md").is_file()
