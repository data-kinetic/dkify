"""A plugin declares the step kinds a workflow may name; what dkify cannot enforce is refused."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from _entries import Market, env, git, plugin_files, project, use_sources, write_tree  # noqa: F401
from dkify import cli, gitsrc, install, validate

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


def installed(root: Path) -> None:
    """The fixture plugin, published to a local marketplace and installed into `root`."""
    files = {rel: data.decode("utf-8") for rel, data in gitsrc.dir_files(FIXTURE)}
    market = Market(root.parent / "market")
    market.release("demo", "plugin", files, "0.1.0")
    use_sources(root, str(market.root))
    assert cli.main(["plugin", "add", "demo"]) == 0


def test_exec_runs_a_declared_kind(project, monkeypatch, capsys):  # noqa: F811
    installed(project)
    seen = {}

    def fake(project_, name, args, *, stdin=None, timeout=None, kind=None):
        seen.update(name=name, args=args, kind=kind, stdin=stdin, timeout=timeout)
        return 0, 'a log line\n{"echoed": "hello"}\n'

    monkeypatch.setattr(install, "plugin_exec", fake)
    assert cli.main(["plugin", "exec", "demo", "echo", "--input", "text=hello"]) == 0
    assert (seen["name"], seen["kind"], seen["args"]) == ("demo", "echo", [])
    assert json.loads(seen["stdin"]) == {"text": "hello"}
    assert '{"echoed": "hello"}' in capsys.readouterr().out


def test_exec_fails_when_the_result_mismatches(project, monkeypatch, capsys):  # noqa: F811
    installed(project)
    monkeypatch.setattr(install, "plugin_exec", lambda *a, **k: (0, '{"count": "not an integer"}'))
    assert cli.main(["plugin", "exec", "demo", "mismatch"]) == 1
    assert '"count" must be integer' in capsys.readouterr().out


def test_exec_refuses_inputs_the_kind_does_not_declare(project, monkeypatch, capsys):  # noqa: F811
    installed(project)
    called = []

    def fake(*args, **kwargs):
        called.append(args)
        return 0, "{}"

    monkeypatch.setattr(install, "plugin_exec", fake)
    assert cli.main(["plugin", "exec", "demo", "echo", "--input", "extra=1"]) == 1
    assert called == []
    assert '"extra" is not declared by demo.echo' in capsys.readouterr().out


def test_exec_names_a_kind_the_plugin_does_not_declare(project, capsys):  # noqa: F811
    installed(project)
    assert cli.main(["plugin", "exec", "demo", "nope", "--input", "text=hi"]) == 1
    assert 'plugin demo declares no step kind "nope"' in capsys.readouterr().out


def test_a_first_argument_the_plugin_does_not_declare_stays_raw(project, monkeypatch):  # noqa: F811
    installed(project)
    seen = {}

    def fake(project_, name, args, **kwargs):
        seen.update(args=args, kwargs=kwargs)
        return 0

    monkeypatch.setattr(install, "plugin_exec", fake)
    assert cli.main(["plugin", "exec", "demo", "status", "extra"]) == 0
    assert seen == {"args": ["status", "extra"], "kwargs": {}}


def test_the_legacy_form_still_passes_raw_arguments(project, monkeypatch):  # noqa: F811
    installed(project)
    seen = {}

    def fake(project_, name, args, **kwargs):
        seen.update(args=args, kwargs=kwargs)
        return 0

    monkeypatch.setattr(install, "plugin_exec", fake)
    assert cli.main(["plugin", "exec", "demo", "--", "--flag"]) == 0
    assert seen == {"args": ["--flag"], "kwargs": {}}
