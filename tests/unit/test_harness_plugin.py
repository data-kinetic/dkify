"""Harness new/verify, rendering of entries, and plugin/harness install, remove, eject."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pytest

from _entries import Market, env, git, harness_files, plugin_files, project, tree, use_sources, write_tree  # noqa: F401
from dkify import harness, install, lock, scaffold


def _new(project, name="dataset", verbs=("onboard",), cli=None):
    args = argparse.Namespace(name=name, verb=list(verbs), cli=cli)
    return harness.cmd_new(args, project)


def _checks(report):
    return {c["label"]: c for c in report["checks"]}


# ----------------------------------------------------------------------------- harness new / verify

def test_harness_new_then_verify_is_green(project):
    assert _new(project, verbs=("onboard", "lint")) == 0
    assert (project / "harness/dataset/skills/onboard/SKILL.md").is_file()
    assert _new(project) == 1  # never overwrites
    assert scaffold.sync(project) == 0
    for base in (".claude/skills", ".agents/skills"):
        text = (project / base / "dataset-onboard/SKILL.md").read_text()
        assert text.startswith('---\nname: "dataset-onboard"')
    agents_md = (project / "AGENTS.md").read_text()
    assert "`/dataset-lint`" in agents_md and "harness/dataset/RULES.md" in agents_md
    [report] = harness.verify(project)
    assert all(c["status"] in ("pass", "n/a") for c in report["checks"]), report
    assert scaffold.sync(project, check=True) == 0


def test_harnesses_directory_is_a_harness_base(project):
    (project / "harnesses").mkdir()
    assert _new(project, verbs=("onboard",)) == 0
    assert (project / "harnesses/dataset/harness.yaml").is_file()
    assert not (project / "harness").exists()
    assert scaffold.sync(project) == 0
    [report] = harness.verify(project)
    assert report["harness"] == "dataset"
    assert all(c["status"] in ("pass", "n/a") for c in report["checks"]), report


def test_describe_accepts_dk_core_verbs(project):
    doc = {"contract": "dk.app-harness-cli.v1", "name": "dk-support", "verbs": [{"id": "dk-support-status"}]}
    assert harness.contract_problems(doc) == []
    assert [command["name"] for command in harness._commands(doc)] == ["status"]


@pytest.mark.parametrize("field", ["commands", "verbs"])
@pytest.mark.parametrize("value", ["bad", {"name": "status"}, None, 12, ["bad"], [None]])
def test_describe_rejects_malformed_command_fields(field, value):
    doc = {"contract": "dk.app-harness-cli.v1", field: value}
    assert harness.contract_problems(doc)


def test_describe_does_not_hide_invalid_commands_behind_valid_verbs():
    doc = {"contract": "dk.app-harness-cli.v1", "commands": "bad", "verbs": [{"id": "status"}]}
    assert harness.contract_problems(doc)


@pytest.mark.parametrize("verb", [{"name": "status"}, {"id": 12}, {"id": "status", "description": 12}])
def test_describe_validates_verb_id_and_description(verb):
    assert harness.contract_problems({"contract": "dk.app-harness-cli.v1", "verbs": [verb]})


def test_harness_new_refuses_reserved_names(project):
    assert _new(project, name="dk-x") == 2
    assert _new(project, name="plan") == 2
    assert not (project / "harness").exists()


def test_hand_edited_render_is_detected(project):
    _new(project)
    scaffold.sync(project)
    path = project / ".claude/skills/dataset-onboard/SKILL.md"
    path.write_text(path.read_text() + "\nmy edit\n")
    [report] = harness.verify(project)
    assert _checks(report)["renders"]["status"] == "fail"
    assert any("locally modified: .claude/skills/dataset-onboard/SKILL.md" in f for f in _checks(report)["renders"]["failures"])
    assert scaffold.sync(project) == 0 and "my edit" in path.read_text()  # kept, not clobbered


def test_edited_source_makes_renders_stale_until_sync(project):
    _new(project)
    scaffold.sync(project)
    src = project / "harness/dataset/skills/onboard/SKILL.md"
    src.write_text(src.read_text().replace("step by step", "differently"))
    [report] = harness.verify(project)
    assert any(f.startswith("stale:") for f in _checks(report)["renders"]["failures"])
    assert scaffold.sync(project, check=True) == 1
    scaffold.sync(project)
    assert _checks(harness.verify(project)[0])["renders"]["status"] == "pass"


def test_sync_render_and_verify_never_write_under_harness(project):
    _new(project, verbs=("onboard", "lint"))
    before = tree(project / "harness")
    scaffold.sync(project)
    scaffold.sync(project, check=True)
    harness.verify(project)
    scaffold.sync(project, force=True)
    assert tree(project / "harness") == before


def test_invalid_harness_blocks_sync_before_any_write(project):
    _new(project)
    (project / "harness/dataset/harness.yaml").write_text("name: dataset\nversion: 1\n")
    before = tree(project)
    assert scaffold.sync(project) == 1
    assert tree(project) == before


def test_symlink_inside_a_harness_blocks_sync(project):
    _new(project)
    (project / "harness/dataset/link").symlink_to("/etc/hosts")
    before = tree(project)
    assert scaffold.sync(project) == 1
    assert tree(project) == before


def test_removed_harness_is_reported_then_pruned(project):
    _new(project)
    scaffold.sync(project)
    (project / "harness/dataset/harness.yaml").unlink()
    [report] = harness.verify(project)
    assert report["vanished"] and any("would prune" in f for f in _checks(report)["renders"]["failures"])
    scaffold.sync(project)
    assert not (project / ".claude/skills/dataset-onboard").exists()
    assert harness.verify(project) == []


def test_ci_skip_token_fails_check_e(project):
    _new(project)
    src = project / "harness/dataset/skills/onboard/SKILL.md"
    src.write_text(src.read_text() + "\nCommit with [skip ci].\n")
    scaffold.sync(project)
    assert _checks(harness.verify(project)[0])["ci-skip"]["status"] == "fail"


def _describe_tool(project, commands, *, exit_code=0, extra=""):
    tool = project / "tool.py"
    doc = {"contract": "dk.app-harness-cli.v1", "commands": [{"name": c} for c in commands]}
    tool.write_text("import json, sys\n" + extra +
                    f"if sys.argv[1:] == ['--describe', '--json']:\n    print(json.dumps({doc!r}))\n"
                    f"    sys.exit({exit_code})\n")
    return [sys.executable, "tool.py"]


def test_cli_describe_contract_and_longest_prefix(project):
    argv = _describe_tool(project, ["catalog lint", "catalog", "onboard"])
    _new(project, verbs=("onboard",), cli=" ".join(argv))
    src = project / "harness/dataset/skills/onboard/SKILL.md"
    cmd = " ".join(argv)
    src.write_text(src.read_text() + f"\nThen `{cmd} catalog lint ds1` and `{cmd} --help`.\n")
    scaffold.sync(project)
    assert _checks(harness.verify(project)[0])["cli"]["status"] == "pass"
    src.write_text(src.read_text() + f"\nAnd `{cmd} publish now` too.\n")
    cli = _checks(harness.verify(project)[0])["cli"]
    assert cli["status"] == "fail" and "skill onboard: 'publish now' is not in --describe" in cli["failures"]


def test_cli_describe_failure_is_redacted_and_runs_with_no_stdin(project):
    token = "ghp_" + "Q" * 36
    argv = _describe_tool(project, [], exit_code=3,
                          extra=f"sys.stderr.write('boom {token}\\n'); assert sys.stdin.read() == ''\n")
    _new(project, cli=" ".join(argv))
    scaffold.sync(project)
    cli = _checks(harness.verify(project)[0])["cli"]
    assert cli["status"] == "fail" and "(exit 3)" in cli["failures"][0] and token not in cli["failures"][0]


def test_verify_usage_errors(project):
    with pytest.raises(harness.UsageError):
        harness.verify(project, "nope")


def test_named_commands_matcher():
    body = "Run `uv run dataset catalog lint ds1` --now; 'uv run dataset' --help and uv run dataset onboard ."
    assert harness.named_commands(body, ("uv", "run", "dataset")) == [["catalog", "lint", "ds1"], ["onboard"]]
    stub = "Run `uv run sgt annotate` and report what it printed. Or `uv run sgt` and say so."  # #786: the scaffold's own stub
    assert harness.named_commands(stub, ("uv", "run", "sgt")) == [["annotate"]]
    assert harness.longest_match(["catalog", "lint", "ds1"], [["catalog"], ["catalog", "lint"]]) == ["catalog", "lint"]


# ----------------------------------------------------------------------------- plugins from a marketplace

@pytest.fixture
def market(env, tmp_path):
    return Market(tmp_path / "market", visibility="private")


def test_plugin_add_renders_everywhere_and_locks_last(project, market):
    sha = market.release("demo", "plugin", plugin_files("demo", verbs=("setup", "sync")), "1.0.0")
    use_sources(project, str(market.root))
    assert install.add(project, "plugin", "demo") == 0
    row = lock.load(project)["demo"]
    assert row["sha"] == sha and row["ref"] == "demo--v1.0.0" and row["kind"] == "plugin"
    for base in (".claude/skills", ".agents/skills"):
        assert (project / base / "demo-setup/SKILL.md").is_file()
    assert (project / ".dk/plugins/demo/demo.yaml").read_text().startswith("base_url")
    owners = json.loads((project / ".dk/.sync.json").read_text())["owners"]
    rec = owners["plugin:demo"]
    assert rec["sha"] == sha and rec["visibility"] == "private" and rec["requires_env"] == ["DEMO_KEY"]
    assert "`/demo-setup`" in (project / "AGENTS.md").read_text()
    assert install.list_rows(project, "plugin")[0]["state"] == "ok"
    assert install.add(project, "plugin", "demo") == 0  # already locked: no-op
    assert scaffold.sync(project, check=True) == 0


def test_plugin_add_is_all_or_nothing(project, market, monkeypatch):
    market.release("demo", "plugin", plugin_files("demo"), "1.0.0")
    use_sources(project, str(market.root))
    before = tree(project)

    def boom(*a, **kw):
        raise OSError("disk full")

    monkeypatch.setattr(lock, "write", boom)  # fail at the very last step
    assert install.add(project, "plugin", "demo") == 1
    assert tree(project) == before


def test_plugin_add_refusals_change_nothing(project, market):
    market.release("demo", "plugin", plugin_files("demo", requires=">=9"), "1.0.0")
    market.release("tool", "harness", harness_files("tool"), "1.0.0")
    use_sources(project, str(market.root))
    before = tree(project)
    assert install.add(project, "plugin", "demo") == 1          # requires.dkify excludes 3.5.0
    assert install.add(project, "plugin", "tool") == 1          # a harness, not a plugin
    assert install.add(project, "plugin", "nope") == 1          # not found
    assert install.add(project, "plugin", "demo@2.0.0") == 1    # no such tag
    assert tree(project) == before


def test_plugin_found_in_two_sources_needs_source(project, env, tmp_path):
    a, b = Market(tmp_path / "a"), Market(tmp_path / "b")
    a.release("demo", "plugin", plugin_files("demo"), "1.0.0")
    b.release("demo", "plugin", plugin_files("demo"), "1.0.0")
    use_sources(project, str(a.root), str(b.root))
    assert install.add(project, "plugin", "demo") == 1
    assert install.add(project, "plugin", "demo", source=str(b.root)) == 0
    assert lock.load(project)["demo"]["source"] == str(b.root)


def test_plugin_update_and_moved_tag(project, market):
    market.release("demo", "plugin", plugin_files("demo"), "1.0.0")
    use_sources(project, str(market.root))
    install.add(project, "plugin", "demo")
    assert install.update(project, "plugin", []) == 0  # same version: no-op
    sha2 = market.release("demo", "plugin", plugin_files("demo", "1.1.0", verbs=("setup", "extra")), "1.1.0")
    assert install.update(project, "plugin", ["demo"]) == 0
    assert lock.load(project)["demo"]["sha"] == sha2
    assert (project / ".claude/skills/demo-extra/SKILL.md").is_file()
    # someone moves the published tag: refused, nothing changes
    git(market.root, "commit", "-q", "--allow-empty", "-m", "sneaky")
    git(market.root, "tag", "-f", "demo--v1.1.0")
    before = tree(project)
    assert install.update(project, "plugin", ["demo"]) == 1
    assert tree(project) == before


def test_plugin_remove_refuses_edits_then_force(project, market):
    market.release("demo", "plugin", plugin_files("demo"), "1.0.0")
    use_sources(project, str(market.root))
    install.add(project, "plugin", "demo")
    render = project / ".claude/skills/demo-setup/SKILL.md"
    render.write_text("edited\n")
    before = tree(project)
    assert install.remove(project, "plugin", "demo") == 1
    assert tree(project) == before
    assert install.remove(project, "plugin", "demo", force=True) == 0
    assert not render.exists() and not (project / lock.LOCK_REL).exists()
    assert (project / ".dk/plugins/demo/demo.yaml").is_file()  # the user's config is kept
    assert list((project / ".dk/runs/backup").rglob("*SKILL.md"))


def test_plugin_remove_all_or_nothing(project, market, monkeypatch):
    market.release("demo", "plugin", plugin_files("demo"), "1.0.0")
    use_sources(project, str(market.root))
    install.add(project, "plugin", "demo")
    before = tree(project)
    monkeypatch.setattr(lock, "write", lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    assert install.remove(project, "plugin", "demo") == 1
    assert tree(project) == before


def test_plugin_required_by_a_harness_cannot_be_removed(project, market):
    market.release("demo", "plugin", plugin_files("demo"), "1.0.0")
    use_sources(project, str(market.root))
    install.add(project, "plugin", "demo")
    write_tree(project / "harness/ops", harness_files("ops", requires_plugins=("demo",)))
    assert scaffold.sync(project) == 0
    assert install.remove(project, "plugin", "demo", force=True) == 1
    assert lock.load(project)["demo"]


def test_harness_requiring_a_missing_plugin_blocks(project):
    write_tree(project / "harness/ops", harness_files("ops", requires_plugins=("demo",)))
    assert scaffold.sync(project) == 1


def test_source_plugin_does_not_satisfy_runtime_requirement(project):
    write_tree(project / "plugins/demo", plugin_files("demo"))
    write_tree(project / "harness/ops", harness_files("ops", requires_plugins=("demo",)))
    assert scaffold.sync(project) == 1
    [report] = harness.verify(project)
    assert any("not installed" in failure for check in report["checks"] for failure in check["failures"])


@pytest.mark.parametrize("source_version, needs, ok", [("2.0.0", ">=2", False), ("0.1.0", ">=1,<2", True)])
def test_source_plugin_cannot_shadow_locked_version(project, market, source_version, needs, ok):
    market.release("demo", "plugin", plugin_files("demo"), "1.0.0")
    use_sources(project, str(market.root))
    assert install.add(project, "plugin", "demo") == 0
    write_tree(project / "plugins/demo", plugin_files("demo", source_version))
    write_tree(project / "harness/ops", _ranged("ops", '{demo: "' + needs + '"}'))
    assert scaffold.sync(project) == (0 if ok else 1)
    [report] = harness.verify(project, "ops")
    failures = [failure for check in report["checks"] for failure in check["failures"]]
    assert any("requires plugin demo" in failure for failure in failures) is not ok


def test_namespace_overlap_between_owners_blocks(project, market):
    market.release("data", "plugin", plugin_files("data"), "1.0.0")
    use_sources(project, str(market.root))
    write_tree(project / "harness/data-set", harness_files("data-set"))
    before = tree(project)
    assert install.add(project, "plugin", "data") == 1
    assert tree(project) == before


def test_cold_cache_hydrates_the_locked_pin_on_sync(project, market, env):
    """#725: a fresh clone (no cache, no .sync.json) fetches what the lock pins instead of dropping it."""
    import shutil

    from dkify import gitsrc

    market.release("demo", "plugin", plugin_files("demo"), "1.0.0")
    use_sources(project, str(market.root))
    install.add(project, "plugin", "demo")
    (project / ".dk" / ".sync.json").unlink(missing_ok=True)
    shutil.rmtree(project / ".claude/skills/demo-setup")
    shutil.rmtree(gitsrc.cache_root())
    assert scaffold.sync(project) == 0
    assert (project / ".claude/skills/demo-setup/SKILL.md").is_file()
    row = lock.load(project)["demo"]
    assert gitsrc.cached("demo", row["sha"], row["content_hash"]) is not None
    assert scaffold.sync(project, check=True) == 0


def test_cold_cache_with_an_unreachable_source_fails_closed_naming_the_plugin(project, market, env, capsys):
    import shutil

    from dkify import gitsrc

    market.release("demo", "plugin", plugin_files("demo"), "1.0.0")
    use_sources(project, str(market.root))
    install.add(project, "plugin", "demo")
    shutil.rmtree(gitsrc.cache_root())
    shutil.rmtree(market.root)
    capsys.readouterr()
    assert scaffold.sync(project) == 1
    assert "plugin:demo: demo is not in this machine's cache" in capsys.readouterr().out


def test_cold_cache_rebuilds_a_dir_source_pin_from_the_folder(project, market, env, capsys):
    """Review of #725's fix: a `dir:` entry has no tag to fetch, so a cold cache rebuilds it from the folder's
    tracked files, and only while they are still the content the lock pinned."""
    import shutil

    from dkify import gitsrc

    market.release("plane", "plugin", plugin_files("plane"), "0.1.0", tag=False)
    use_sources(project, f"dir:{market.root}")
    assert install.add(project, "plugin", "plane") == 0
    shutil.rmtree(gitsrc.cache_root())
    assert scaffold.sync(project) == 0
    row = lock.load(project)["plane"]
    assert gitsrc.cached("plane", row["sha"], row["content_hash"]) is not None
    shutil.rmtree(gitsrc.cache_root())
    skill = market.root / "plugins/plane/skills/setup/SKILL.md"
    skill.write_text(skill.read_text().replace("Do the thing.", "Do the new thing."))
    capsys.readouterr()
    assert scaffold.sync(project) == 1
    out = capsys.readouterr().out
    assert "plugin:plane" in out and "the folder changed since the lock" in out


def test_setup_keeps_the_entry_cache(project, market):
    from dkify import gitsrc

    market.release("demo", "plugin", plugin_files("demo"), "1.0.0")
    use_sources(project, str(market.root))
    install.add(project, "plugin", "demo")
    assert scaffold.setup() == 0
    row = lock.load(project)["demo"]
    assert gitsrc.cached("demo", row["sha"], row["content_hash"]) is not None


@pytest.mark.parametrize("sig, status", [("SIGINT", 130), ("SIGTERM", 143)])
@pytest.mark.parametrize("action", ["add", "update", "remove"])
def test_an_interrupted_plugin_command_restores_the_tree_and_exits_128_plus_the_signal(
        project, market, monkeypatch, capsys, action, sig, status):
    """A Ctrl-C (or a SIGTERM while a child ran) inside the transaction restores the tree, as before, and is
    the interruption it was: 128 + the signal. It used to be swallowed into exit 1."""
    import signal

    from dkify import cli, proc

    market.release("demo", "plugin", plugin_files("demo"), "1.0.0")
    use_sources(project, str(market.root))
    if action != "add":
        assert install.add(project, "plugin", "demo") == 0
        market.release("demo", "plugin", plugin_files("demo", "1.1.0"), "1.1.0")
    before = tree(project)

    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt if sig == "SIGINT" else proc.Signalled(signal.SIGTERM)

    monkeypatch.setattr(scaffold, "sync", interrupted)
    assert cli.main(["plugin", action, "demo"]) == status
    assert tree(project) == before
    assert f"warning: interrupted by {sig}" in capsys.readouterr().err


# ----------------------------------------------------------------------------- marketplace harnesses

def test_harness_add_then_eject(project, market):
    market.release("ops", "harness", harness_files("ops", verbs=("triage",)), "1.0.0")
    use_sources(project, str(market.root))
    assert install.add(project, "harness", "ops") == 0
    assert lock.load(project)["ops"]["kind"] == "harness"
    assert (project / ".dk/harnesses/ops/RULES.md").is_file()
    [report] = harness.verify(project, "ops")
    assert report["owner"] == "harness:ops" and all(c["status"] != "fail" for c in report["checks"]), report
    assert install.eject(project, "ops") == 0
    assert (project / "harness/ops/harness.yaml").is_file()
    assert not (project / lock.LOCK_REL).exists()
    assert not (project / ".dk/harnesses/ops/RULES.md").exists()
    rec = json.loads((project / ".dk/.sync.json").read_text())
    assert "app:ops" in rec["owners"] and "harness:ops" not in rec["owners"]
    assert rec["files"][".claude/skills/ops-triage/SKILL.md"]["source"].startswith("app:ops:")
    [report] = harness.verify(project)
    assert report["owner"] == "app:ops" and all(c["status"] != "fail" for c in report["checks"]), report
    assert install.eject(project, "ops") == 1  # nothing to eject any more


def test_harness_add_refuses_a_plugin_and_a_local_name(project, market):
    market.release("demo", "plugin", plugin_files("demo"), "1.0.0")
    market.release("ops", "harness", harness_files("ops"), "1.0.0")
    use_sources(project, str(market.root))
    assert install.add(project, "harness", "demo") == 1
    write_tree(project / "harness/ops", harness_files("ops"))
    assert install.add(project, "harness", "ops") == 1


def test_plugin_exec_runs_uv_in_its_own_environment(project, market, monkeypatch):
    from dkify import proc

    market.release("demo", "plugin", plugin_files("demo", runtime=True), "1.0.0")
    use_sources(project, str(market.root))
    install.add(project, "plugin", "demo")
    seen = {}

    def fake_run(argv, cwd=None, env=None, **kw):
        seen.update(argv=argv, cwd=cwd, env=env)
        return 7, b"", b"", False

    monkeypatch.setattr(proc, "run", fake_run)
    assert install.plugin_exec(project, "demo", ["status", "--all"]) == 7
    argv = seen["argv"]
    assert argv[1:3] == ["run", "--quiet"] and argv[-3:] == ["dk-demo", "status", "--all"]
    runtime = Path(argv[argv.index("--project") + 1])
    assert (runtime / "pyproject.toml").is_file() and "runtimes" in runtime.parts
    assert seen["env"]["DK_PLUGIN_CONFIG"].endswith(".dk/plugins/demo")
    assert seen["env"]["UV_PROJECT_ENVIRONMENT"].startswith(str(runtime))
    assert "VIRTUAL_ENV" not in seen["env"]


# ----------------------------------------------------------------------------- dkify#556: runtimes from git

SHA = "21333fd8cadcd6dc098c996023c24cbae3ebbdbf"
DK_CORE = f"dk-core[pg] @ git+https://github.com/data-kinetic/dk-os@{SHA}#subdirectory=python/dk-core"


def runtime_problems(tmp_path, pyproject: str) -> list[tuple[str, str]]:
    from dkify import validate

    (tmp_path / "pyproject.toml").write_text(pyproject)
    return validate.runtime_dependency_problems(tmp_path)


def test_a_runtime_may_depend_on_dk_core_from_dk_os_at_a_commit(tmp_path):
    ok = f'''[project]
name = "dk-plugin-plane"
version = "0.1.0"
requires-python = ">=3.12,<3.13"
dependencies = ["{DK_CORE}", "httpx>=0.28"]

[tool.uv.sources]
dk-rules = {{ git = "https://github.com/data-kinetic/dk-os", rev = "{SHA}", subdirectory = "python/dk-rules" }}
vendored = {{ path = "vendor/vendored" }}
'''
    assert runtime_problems(tmp_path, ok) == []


@pytest.mark.parametrize("dependency, source", [
    ("dk-core @ git+https://github.com/data-kinetic/dk-os@main#subdirectory=python/dk-core", None),
    ("dk-core @ git+https://github.com/data-kinetic/dk-os#subdirectory=python/dk-core", None),
    ("dk-core @ git+ssh://git@github.com/data-kinetic/dk-os#subdirectory=python/dk-core", None),
    (None, 'dk-core = { workspace = true }'),
    (None, 'dk-core = { git = "https://github.com/data-kinetic/dk-os", tag = "dk-core--v0.3.0" }'),
    (None, 'dk-core = { git = "https://github.com/data-kinetic/dk-os", branch = "main" }'),
    (None, 'dk-core = { path = "../../core" }'),
])
def test_a_runtime_that_cannot_resolve_from_its_copy_is_refused(tmp_path, dependency, source):
    text = f'[project]\nname = "x"\nversion = "0.1.0"\ndependencies = [{repr(dependency) if dependency else ""}]\n'
    if source:
        text += f"\n[tool.uv.sources]\n{source}\n"
    problems = runtime_problems(tmp_path, text)
    assert len(problems) == 1, problems
    assert "commit" in problems[0][1] or "inside the runtime" in problems[0][1], problems


def test_plugin_add_refuses_a_runtime_pinned_to_a_branch(project, market):
    bad = '[project]\nname = "dk-demo"\nversion = "0.1.0"\ndependencies = ["dk-core @ git+https://github.com/data-kinetic/dk-os@main"]\n'
    market.release("demo", "plugin", plugin_files("demo", runtime=True, runtime_pyproject=bad), "1.0.0")
    use_sources(project, str(market.root))
    assert install.add(project, "plugin", "demo") == 1
    assert not (project / ".dk" / "dkify.lock").exists() or "demo" not in (project / ".dk" / "dkify.lock").read_text()


@pytest.mark.parametrize("line,passed_on,json_mode", [
    (["plugin", "exec", "demo", "--", "status", "--json"], ["status", "--json"], False),   # the plugin's flag
    (["--json", "plugin", "exec", "demo", "--", "status"], ["status"], True),              # dkify's flag
    (["--json", "plugin", "exec", "demo", "--", "status", "--json", "--", "x"], ["status", "--json", "--", "x"], True),
    (["plugin", "exec", "demo", "--"], [], False),                                         # nothing after it
    (["plugin", "exec", "demo", "status", "--json"], ["status"], True),                    # no separator: as before
])
def test_plugin_exec_leaves_what_follows_the_separator_to_the_plugin(project, monkeypatch, line, passed_on, json_mode):
    """`plugin exec --help` says "arguments after --, passed to the entry". The planted violation is
    dkify taking a `--json` written after the `--` for itself: the plugin then never sees the flag and
    cannot print its envelope (found by dk-harnesses' end-to-end test of the plane plugin)."""
    from dkify import cli, emit

    monkeypatch.setattr(emit, "JSON", False)  # restored after the test
    seen = {}

    def fake_exec(_project, name, args, **_kw):
        seen.update(name=name, args=list(args), json=emit.JSON)
        return 0

    monkeypatch.setattr(install, "plugin_exec", fake_exec)
    assert cli.main(line) == 0
    assert seen == {"name": "demo", "args": passed_on, "json": json_mode}


def test_plugin_exec_lets_uv_fetch_private_git_with_the_gh_helper(project, market, monkeypatch):
    import shutil as _shutil

    from dkify import gitsrc, proc

    market.release("demo", "plugin", plugin_files("demo", runtime=True), "1.0.0")
    use_sources(project, str(market.root))
    install.add(project, "plugin", "demo")
    real_which = _shutil.which
    monkeypatch.setattr(gitsrc.shutil, "which", lambda cmd: "/usr/bin/gh" if cmd == "gh" else real_which(cmd))
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "core.autocrlf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "false")
    monkeypatch.setenv("UV_PYTHON", "3.14")
    seen = {}
    monkeypatch.setattr(proc, "run", lambda argv, cwd=None, env=None, **kw: seen.update(env=env) or (0, b"", b"", False))
    assert install.plugin_exec(project, "demo", []) == 0
    env = seen["env"]
    assert env["GIT_CONFIG_COUNT"] == "2" and env["GIT_CONFIG_KEY_0"] == "core.autocrlf"  # the user's pair kept
    assert env["GIT_CONFIG_KEY_1"] == "credential.https://github.com.helper"
    assert env["GIT_CONFIG_VALUE_1"] == "!gh auth git-credential" and env["GIT_TERMINAL_PROMPT"] == "0"
    assert "UV_PYTHON" not in env  # the runtime's requires-python decides (dk-core needs <3.13)
    assert env["DKIFY_BIN"]  # dkify#516: plugins call this dkify, not whatever is first on PATH
    assert not any("ghp_" in v or "github_pat_" in v for v in env.values())


def test_plugin_exec_scrubs_credentials_by_shape_not_name(project, market, monkeypatch):
    """#123: a token under a name nobody listed reached the plugin child, and the clean-proof run failed on it."""
    import shutil as _shutil

    from dkify import emit, gitsrc, proc

    market.release("demo", "plugin", plugin_files("demo", runtime=True), "1.0.0")
    use_sources(project, str(market.root))
    install.add(project, "plugin", "demo")
    real_which = _shutil.which
    monkeypatch.setattr(gitsrc.shutil, "which", lambda cmd: "/usr/bin/gh" if cmd == "gh" else real_which(cmd))
    classic = "gh" + "p_" + "a" * 36  # built here: no credential-shaped literal in the tree
    fine = "git" + "hub_pat_" + "b" * 30
    pem = "-----BEGIN " + "RSA PRIVATE KEY-----\nMIIEow\n-----END RSA PRIVATE KEY-----\n"
    monkeypatch.setenv("GITHUB_PAT", classic)  # the name clean-proof run 42459118507 tripped on
    monkeypatch.setenv("DKIFY_PAT", fine)
    monkeypatch.setenv("SOME_APP_KEY", pem)
    monkeypatch.setenv("NPM_TOKEN", "npm_" + "c" * 10)
    events: list[dict] = []
    monkeypatch.setattr(emit, "event", lambda kind, message="", /, **data: events.append({"event": kind, **data}))
    seen = {}
    monkeypatch.setattr(proc, "run", lambda argv, cwd=None, env=None, **kw: seen.update(env=env) or (0, b"", b"", False))
    assert install.plugin_exec(project, "demo", []) == 0
    env = seen["env"]
    for gone in ("GITHUB_PAT", "DKIFY_PAT", "SOME_APP_KEY"):
        assert gone not in env
    assert env["NPM_TOKEN"] == "npm_" + "c" * 10  # a non-credential survives
    assert not any(classic in v or fine in v or "PRIVATE KEY" in v for v in env.values())
    [dropped] = [e for e in events if e["event"] == "plugin.env"]
    assert {"GITHUB_PAT", "DKIFY_PAT", "SOME_APP_KEY"} <= set(dropped["dropped"])
    assert dropped["name"] == "demo"
    assert "a" * 36 not in json.dumps(events)  # names, never values


def test_child_env_drops_the_interpreter_and_a_connected_openrouter_key():
    source = {"PATH": "/usr/bin", "VIRTUAL_ENV": "/venv", "UV_PYTHON": "3.14", "OPENROUTER_API_KEY": "or-key",
              "GH_TOKEN": "any-value", "NPM_TOKEN": "npm_keep"}
    env, dropped = install.child_env(source, connected=True)
    assert env == {"PATH": "/usr/bin", "NPM_TOKEN": "npm_keep"}
    assert dropped == ["GH_TOKEN"]
    env, dropped = install.child_env(source, connected=False)
    assert env["OPENROUTER_API_KEY"] == "or-key" and dropped == ["GH_TOKEN"]


def test_no_gh_means_no_helper_and_no_git_config_change(monkeypatch):
    from dkify import gitsrc

    monkeypatch.setattr(gitsrc.shutil, "which", lambda cmd: None)
    assert gitsrc.credential_env({"GIT_CONFIG_COUNT": "3"}) == {}


def test_dk_category_names_follow_marketplace_dk_names(project):
    """#554: DK's own harnesses are named dk-<category>. Allowed with a data-kinetic source or in a
    data-kinetic repo (auto), or when forced; a core command's own name and bare `dk` never are."""
    from dkify import config, validate

    assert validate.reserved_reason("dk-o2c", validate.core_names(project), harness=True)  # auto: no DK source
    config.set_value(project / ".dk" / "config.toml", "marketplace.sources", ["data-kinetic/dk-harnesses"])
    core = validate.core_names(project)
    assert core.allow_dk and validate.reserved_reason("dk-o2c", core, harness=True) is None
    assert validate.reserved_reason("dk-plan", core, harness=True) == "is a core command"
    assert validate.reserved_reason("dk", core, harness=True)
    config.set_value(project / ".dk" / "config.toml", "marketplace.dk_names", False)
    assert not validate.core_names(project).allow_dk  # false wins over a DK source
    assert _new(project, name="dk-o2c") == 2
    config.set_value(project / ".dk" / "config.toml", "marketplace.dk_names", True)
    assert _new(project, name="dk-o2c") == 0 and (project / "harness" / "dk-o2c" / "harness.yaml").is_file()


def test_a_dk_category_entry_is_a_valid_lock_row():
    from test_entry_formats import ROW

    row = {**ROW, "ref": "dk-o2c--v" + ROW["ref"].split("--v", 1)[1]}
    assert "dk-o2c" in lock.serialize({"dk-o2c": row})


def _ranged(name: str, needs: str) -> dict[str, str]:
    files = harness_files(name)
    files["harness.yaml"] = files["harness.yaml"].replace('  dkify: ">=3.5.0,<4"\n', f'  dkify: ">=3.5.0,<4"\n  plugins: {needs}\n')
    return files


@pytest.mark.parametrize("needs, ok", [('{demo: ">=1,<2"}', True), ('{demo: ""}', True), ('{demo: ">=2"}', False)])
def test_requires_plugins_with_a_version_range(project, market, capsys, needs, ok):
    """#557: requires.plugins may be {plugin: range}; sync refuses an installed version out of range."""
    market.release("demo", "plugin", plugin_files("demo"), "1.0.0")
    use_sources(project, str(market.root))
    assert install.add(project, "plugin", "demo") == 0
    write_tree(project / "harness/ops", _ranged("ops", needs))
    capsys.readouterr()
    assert scaffold.sync(project) == (0 if ok else 1)
    if not ok:
        out = capsys.readouterr()
        assert "requires plugin demo >=2, but 1.0.0 is installed" in out.out + out.err


def test_a_bad_plugin_range_is_a_validation_problem(tmp_path):
    from dkify import validate

    write_tree(tmp_path / "ops", _ranged("ops", '{demo: "not a range"}'))
    entry, problems = validate.load_harness(tmp_path / "ops")
    assert entry is None and any("requires.plugins.demo" in str(p) for p in problems)
    write_tree(tmp_path / "ok", _ranged("ok", '{demo: ">=0.1,<1"}'))
    entry, problems = validate.load_harness(tmp_path / "ok")
    assert problems == [] and entry.requires_plugins == ("demo",) and entry.plugin_ranges == (("demo", ">=0.1,<1"),)


@pytest.mark.parametrize("role, ok", [(None, True), ("connector", True), ("integration", False)])
def test_a_plugin_may_declare_role_connector(tmp_path, role, ok):
    """#545: `role: connector` marks a plugin that wraps one outside system; no role = skills only."""
    from dkify import validate

    files = plugin_files("plane")
    if role:
        files["plugin.yaml"] += f"role: {role}\n"
    write_tree(tmp_path / "plane", files)
    entry, problems = validate.load_plugin(tmp_path / "plane")
    assert (entry is not None) is ok, problems
    if ok:
        assert entry.role == role
    else:
        assert any(p.where == "role" for p in problems)


@pytest.mark.parametrize("connector", [False, True])
def test_plugin_new_writes_a_plugin_that_validates(env, tmp_path, monkeypatch, connector):
    """#555 (dk-harnesses K2): `dkify plugin new` scaffolds into an empty target, validated first."""
    from dkify import cli, validate

    monkeypatch.chdir(tmp_path)
    argv = ["plugin", "new", "hubspot", "--verb", "sync", "--verb", "find"] + (["--connector"] if connector else [])
    assert cli.main(argv) == 0
    entry, problems = validate.load_plugin(tmp_path / "plugins" / "hubspot")
    assert problems == [] and [s.verb for s in entry.skills] == ["find", "sync"]
    assert entry.role == ("connector" if connector else None)
    assert (tmp_path / "plugins/hubspot/runtime/pyproject.toml").is_file() is connector
    assert cli.main(argv) == 1  # not empty now: nothing overwritten


def test_plugin_new_refuses_a_core_command_name(env, tmp_path, monkeypatch):
    from dkify import cli

    monkeypatch.chdir(tmp_path)
    assert cli.main(["plugin", "new", "dk-plan"]) == 2 and not (tmp_path / "plugins").exists()


def test_a_harness_agents_registry_renders_for_every_agent(project):
    """#558 (dk-harnesses K10): harness/<name>/agents/<role>.md becomes a `<name>-<role>` agent
    definition for each configured agent, verified like the skills, and removed with the harness."""
    files = harness_files("ops")
    files["agents/reviewer.md"] = "---\ndescription: Reviews an ops change against RULES.md\n---\n\nMission: review.\n"
    write_tree(project / "harness/ops", files)
    assert scaffold.sync(project) == 0
    claude = project / ".claude/agents/ops-reviewer.md"
    codex = project / ".codex/agents/ops-reviewer.toml"
    assert claude.is_file() and "Reviews an ops change" in claude.read_text() and "Mission: review." in claude.read_text()
    assert codex.is_file() and "developer_instructions" in codex.read_text()
    assert scaffold.sync(project, check=True) == 0  # idempotent
    import shutil

    shutil.rmtree(project / "harness/ops")
    assert scaffold.sync(project) == 0 and not claude.exists() and not codex.exists()


def test_a_dir_source_installs_from_the_marketplace_working_tree(project, market):
    """#545 (and #517): `dir:<path>` reads a marketplace's working tree, no tag needed; only git-tracked
    files ship (an untracked .venv or stray file never does), and an edit lands on `plugin update`."""
    market.release("plane", "plugin", plugin_files("plane"), "0.1.0", tag=False)
    (market.root / "plugins/plane/.venv/bin").mkdir(parents=True)
    (market.root / "plugins/plane/.venv/bin/python").write_text("not shipped\n")
    (market.root / "plugins/plane/scratch.txt").write_text("untracked, not shipped\n")
    use_sources(project, f"dir:{market.root}")
    assert install.add(project, "plugin", "plane") == 0
    row = lock.load(project)["plane"]
    assert row["source"] == f"dir:{market.root}" and row["ref"] == "plane--v0.1.0" and len(row["sha"]) == 40
    from dkify import gitsrc

    cache = gitsrc.cached("plane", row["sha"], row["content_hash"])
    shipped = {p.relative_to(cache).as_posix() for p in cache.rglob("*") if p.is_file()}
    assert "plugin.yaml" in shipped and not any(".venv" in p or "scratch" in p for p in shipped)
    skill = market.root / "plugins/plane/skills/setup/SKILL.md"
    skill.write_text(skill.read_text().replace("Do the thing.", "Do the new thing."))  # tracked, edited
    assert install.update(project, "plugin", ["plane"]) == 0
    assert lock.load(project)["plane"]["sha"] != row["sha"]
    assert "Do the new thing." in (project / ".claude/skills/plane-setup/SKILL.md").read_text()
    assert install.add(project, "plugin", "plane@9.9.9") != 0  # a dir: source has the one version it lists


def test_sync_names_a_dir_source_edit_until_plugin_update(project, market):
    """#961: sync renders the pinned content, so a tracked edit in a dir: source is not silently `up to date`:
    sync warns, sync --check and the check sync leg fail naming `plugin update`, and the update re-pins."""
    from dkify import check as check_mod, cli, config

    market.release("plane", "plugin", plugin_files("plane"), "0.1.0", tag=False)
    use_sources(project, f"dir:{market.root}")
    assert install.add(project, "plugin", "plane") == 0
    assert scaffold.source_drift(project) == []
    rendered = project / ".claude/skills/plane-setup/SKILL.md"
    skill = market.root / "plugins/plane/skills/setup/SKILL.md"
    skill.write_text(skill.read_text().replace("Do the thing.", "Do the new thing."))  # tracked, edited
    [drift] = scaffold.source_drift(project)
    assert "plugin plane" in drift and "`dkify plugin update plane`" in drift
    assert cli.main(["sync", "--check"]) == 1
    assert cli.main(["sync"]) == 0 and "Do the new thing." not in rendered.read_text()
    leg = check_mod.leg_sync(project, {"cfg": config.load(project)[0]})
    assert leg["status"] == "FAIL" and "sources drifted: plugin plane" in leg["detail"]
    assert install.update(project, "plugin", ["plane"]) == 0
    assert scaffold.source_drift(project) == []
    assert "Do the new thing." in rendered.read_text()


@pytest.mark.parametrize("needs, ok", [("[]", True), ("[slack]", True), ('{slack: ">=0.1,<1"}', True), ("[Bad Name]", False)])
def test_a_plugin_may_require_other_plugins(tmp_path, needs, ok):
    """Found by #545's acceptance run: every dk-harnesses connector declares `requires.plugins`, which
    only harnesses were allowed; a connector may depend on another plugin the same way."""
    from dkify import validate

    files = plugin_files("plane")
    files["plugin.yaml"] = files["plugin.yaml"].replace("requires:\n", f"requires:\n  plugins: {needs}\n")
    write_tree(tmp_path / "plane", files)
    entry, problems = validate.load_plugin(tmp_path / "plane")
    assert (entry is not None) is ok, problems
    if ok and "slack" in needs:
        assert entry.requires_plugins == ("slack",)


def test_execution_requirements_are_optional_and_unambiguous(project):
    metadata = {"input_schema": "job.v1", "output_schema": "receipt.v1", "effect": "external",
                "permissions": ["draft:create"], "timeout_s": 30, "max_workers": 1,
                "recovery": "readback", "evidence": "draft.v1"}
    row = {"name": "submit", "execution": metadata}
    doc = {"contract": "dk.app-harness-cli.v1", "commands": [row, {"name": "status"}]}
    assert harness.contract_problems(doc) == []
    assert harness.contract_problems({**doc, "commands": [row, row]})
    for problem in ({"max_workers": True}, {"timeout_s": 0}, {"effect": "unknown"}, {"permissions": [["bad"]]},
                    {"recovery": "always"}, {"input_schema": ""}, {"unknown": "extra"}):
        assert harness.contract_problems({**doc, "commands": [{**row, "execution": {**metadata, **problem}}]})
    from jsonschema import Draft202012Validator

    schema = Path(__file__).resolve().parents[2] / "schemas" / "dk.app-harness-cli.v1.json"
    validator = Draft202012Validator(json.loads(schema.read_text()))
    validator.validate(doc)
    assert not validator.is_valid({**doc, "commands": [{"name": "submit", "execution": {}}]})
    script = project / "describe.py"
    script.write_text(f"print({json.dumps(doc)!r})")
    check = harness.cli_check(project, (sys.executable, str(script)), [])
    assert check["declared_execution"] == {"submit": metadata}
