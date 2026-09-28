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


def test_namespace_overlap_between_owners_blocks(project, market):
    market.release("data", "plugin", plugin_files("data"), "1.0.0")
    use_sources(project, str(market.root))
    write_tree(project / "harness/data-set", harness_files("data-set"))
    before = tree(project)
    assert install.add(project, "plugin", "data") == 1
    assert tree(project) == before


def test_cold_cache_keeps_renders_and_reports(project, market, env):
    import shutil

    from dkify import gitsrc

    market.release("demo", "plugin", plugin_files("demo"), "1.0.0")
    use_sources(project, str(market.root))
    install.add(project, "plugin", "demo")
    shutil.rmtree(gitsrc.cache_root())
    assert scaffold.sync(project) == 0
    assert (project / ".claude/skills/demo-setup/SKILL.md").is_file()
    assert scaffold.sync(project, check=True) == 0
    assert install.update(project, "plugin", ["demo"]) == 0  # re-fetches the same pin
    assert gitsrc.cache_root().is_dir()


def test_setup_keeps_the_entry_cache(project, market):
    from dkify import gitsrc

    market.release("demo", "plugin", plugin_files("demo"), "1.0.0")
    use_sources(project, str(market.root))
    install.add(project, "plugin", "demo")
    assert scaffold.setup() == 0
    row = lock.load(project)["demo"]
    assert gitsrc.cached("demo", row["sha"], row["content_hash"]) is not None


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
    import subprocess

    market.release("demo", "plugin", plugin_files("demo", runtime=True), "1.0.0")
    use_sources(project, str(market.root))
    install.add(project, "plugin", "demo")
    seen = {}

    def fake_run(argv, cwd=None, env=None):
        seen.update(argv=argv, cwd=cwd, env=env)
        return subprocess.CompletedProcess(argv, 7)

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert install.plugin_exec(project, "demo", ["status", "--all"]) == 7
    argv = seen["argv"]
    assert argv[1:3] == ["run", "--quiet"] and argv[-3:] == ["dk-demo", "status", "--all"]
    runtime = Path(argv[argv.index("--project") + 1])
    assert (runtime / "pyproject.toml").is_file() and "runtimes" in runtime.parts
    assert seen["env"]["DK_PLUGIN_CONFIG"].endswith(".dk/plugins/demo")
    assert seen["env"]["UV_PROJECT_ENVIRONMENT"].startswith(str(runtime))
    assert "VIRTUAL_ENV" not in seen["env"]
