"""Step kinds: the index from the lock and the cache, input checks, and result validation."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from _entries import env, git, project  # noqa: F401
from dkify import gitsrc, lock, stepkind

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "steps"


def kind(name: str = "echo") -> stepkind.Kind:
    found, problems = stepkind.load_kinds(FIXTURE, "demo")
    assert problems == []
    return found[f"demo.{name}"]


def test_the_declared_kinds_are_indexed():
    found, problems = stepkind.load_kinds(FIXTURE, "demo")
    assert problems == []
    assert sorted(found) == ["demo.echo", "demo.mismatch"]
    echo = found["demo.echo"]
    assert (echo.plugin, echo.kind, echo.entry) == ("demo", "echo", "dk-plugin-demo")
    assert echo.inputs["required"] == ["text"]
    assert echo.outputs["required"] == ["echoed"]


def test_a_kind_can_declare_its_own_entry(tmp_path):
    root = tmp_path / "demo"
    shutil.copytree(FIXTURE, root)
    manifest = (root / "plugin.yaml").read_text().replace(
        "    outputs: schemas/echo.output.json",
        "    outputs: schemas/echo.output.json\n    entry: dk-plugin-demo-echo")
    (root / "plugin.yaml").write_text(manifest)
    found, problems = stepkind.load_kinds(root, "demo")
    assert problems == []
    assert found["demo.echo"].entry == "dk-plugin-demo-echo"


def test_an_unsupported_schema_keyword_is_refused(tmp_path):
    root = tmp_path / "demo"
    shutil.copytree(FIXTURE, root)
    schema = root / "schemas" / "echo.input.json"
    doc = json.loads(schema.read_text())
    doc["minimum"] = 1
    schema.write_text(json.dumps(doc))
    found, problems = stepkind.load_kinds(root, "demo")
    assert found == {}
    assert any("unsupported keyword \"" + "minimum" in problem for problem in problems)


def test_a_schema_path_outside_the_plugin_is_refused(tmp_path):
    root = tmp_path / "demo"
    shutil.copytree(FIXTURE, root)
    manifest = (root / "plugin.yaml").read_text()
    manifest = manifest.replace("schemas/mismatch.input.json", "../out.json")
    (root / "plugin.yaml").write_text(manifest)
    (tmp_path / "out.json").write_text("{}")
    found, problems = stepkind.load_kinds(root, "demo")
    assert found == {}
    assert any("must name a file inside the plugin" in problem for problem in problems)


def test_step_inputs_must_match_the_kind_schema():
    echo = kind()
    mapping, problems = stepkind.inputs_for(echo, ["text=hi"])
    assert (mapping, problems) == ({"text": "hi"}, [])
    _mapping, problems = stepkind.inputs_for(echo, [])
    assert problems == ['demo.echo requires "text"']
    _mapping, problems = stepkind.inputs_for(echo, ["text=hi", "extra=1"])
    assert problems == ['"extra" is not declared by demo.echo']
    _mapping, problems = stepkind.inputs_for(echo, ["nonsense"])
    assert problems == ['input "nonsense" must be NAME=VALUE']


def test_a_result_must_match_its_output_schema():
    echo = kind()
    assert stepkind.outcome(echo, 0, 'log line\n{"echoed": "hi"}\n') == stepkind.Outcome("ran", 0)
    refused = stepkind.outcome(echo, 0, '{"echoed": 1}')
    assert (refused.state, refused.reason) == ("failed", "output")
    assert '"echoed" must be string' in refused.detail
    assert stepkind.outcome(echo, 0, "no json here").reason == "output"
    assert stepkind.outcome(echo, 0, "").reason == "output"
    exited = stepkind.outcome(echo, 3, '{"echoed": "hi"}')
    assert (exited.state, exited.exit, exited.reason) == ("failed", 3, "output")


def test_an_unknown_kind_names_the_plugin():
    installed = stepkind.Index({}, frozenset({"demo"}))
    _found, why = stepkind.resolve(installed, "demo.nope")
    assert why == 'plugin demo declares no step kind "nope"'
    _found, why = stepkind.resolve(stepkind.Index({}, frozenset()), "qbo.reconcile")
    assert why == 'no installed plugin declares kind "qbo.reconcile"; qbo is not installed'


def test_index_reads_the_lock_and_the_cache(project):  # noqa: F811
    sha = "a" * 40
    files = [gitsrc.TreeFile(rel, data) for rel, data in gitsrc.dir_files(FIXTURE)]
    _cache, digest = gitsrc.store("demo", sha, files, {"kind": "plugin"})
    lock.write(project, {"demo": lock.row("plugin", "local", "demo", "0.1.0", sha, digest)})
    loaded = stepkind.index(project)
    assert loaded.problems == ()
    assert sorted(loaded.kinds) == ["demo.echo", "demo.mismatch"]
    assert loaded.plugins == frozenset({"demo"})


def test_an_uncached_plugin_is_a_refusal_not_a_fetch(project):  # noqa: F811
    lock.write(project, {"demo": lock.row("plugin", "local", "demo", "0.1.0", "b" * 40,
                                          "sha256:" + "0" * 64)})
    loaded = stepkind.index(project)
    assert loaded.kinds == {}
    assert any("is not in this machine's cache" in problem for problem in loaded.problems)


def test_core_ships_no_step_kind(project):  # noqa: F811
    assert stepkind.index(project).kinds == {}
