"""A plugin declares the step kinds a workflow may name; what dkify cannot enforce is refused."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from _entries import plugin_files, write_tree
from dkify import validate

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "steps"


def copy_fixture(tmp_path: Path) -> Path:
    root = tmp_path / "demo"
    shutil.copytree(FIXTURE, root)
    return root


def test_the_fixture_plugin_loads_with_its_declared_kinds():
    entry, problems = validate.load_plugin(FIXTURE, name="demo")
    assert problems == []
    assert [(kind.name, kind.entry) for kind in entry.steps] == [
        ("demo.echo", "dk-plugin-demo"), ("demo.mismatch", "dk-plugin-demo")]
    assert entry.runtime == {"path": "runtime", "entry": "dk-plugin-demo"}


def test_an_unsupported_schema_keyword_refuses_the_manifest(tmp_path):
    root = copy_fixture(tmp_path)
    schema = root / "schemas" / "echo.input.json"
    doc = json.loads(schema.read_text())
    doc["minimum"] = 1
    schema.write_text(json.dumps(doc))
    entry, problems = validate.load_plugin(root, name="demo")
    assert entry is None
    assert any("unsupported keyword" in str(problem) for problem in problems)


def test_a_duplicate_kind_is_refused(tmp_path):
    root = copy_fixture(tmp_path)
    manifest = (root / "plugin.yaml").read_text()
    manifest += ("  - kind: echo\n"
                 "    description: The same kind twice.\n"
                 "    inputs: schemas/echo.input.json\n"
                 "    outputs: schemas/echo.output.json\n")
    (root / "plugin.yaml").write_text(manifest)
    entry, problems = validate.load_plugin(root, name="demo")
    assert entry is None
    assert any("duplicate kind" in str(problem) for problem in problems)


def test_a_kind_without_an_entry_is_refused(tmp_path):
    root = copy_fixture(tmp_path)
    manifest = (root / "plugin.yaml").read_text().replace(
        "runtime: {path: runtime, entry: dk-plugin-demo}\n", "")
    (root / "plugin.yaml").write_text(manifest)
    entry, problems = validate.load_plugin(root, name="demo")
    assert entry is None
    assert any("needs an entry" in str(problem) for problem in problems)


def test_a_plugin_without_steps_has_no_kinds(tmp_path):
    root = tmp_path / "plain"
    write_tree(root, plugin_files("plain"))
    entry, problems = validate.load_plugin(root, name="plain")
    assert problems == []
    assert entry.steps == ()
