"""Project pin enforcement at real launch and migration boundaries. [NOLOG]"""
import json
import os
from pathlib import Path
import subprocess

import pytest
from typer.testing import CliRunner

import dkify
from dkify import pin
from dkify.cli import app
from dkify.config import read_config, write_config

runner = CliRunner()
REPO_ROOT = Path(__file__).resolve().parents[1]
WHEEL = {"version": "3.0.1", "provenance": "packaged-build", "sha": "abc1234"}
EDITABLE = {**WHEEL, "provenance": "editable-source", "sha": "deadbee", "dirty": True}


def project(root, text="version: '3.0.0'\n"):
    (root / ".dk").mkdir(exist_ok=True)
    (root / ".dk/config.yaml").write_text(text)
    return root


def set_pin(root, version):
    cfg = read_config(root)
    cfg["version"] = version
    write_config(root, cfg)


def snapshot(root):
    return {str(p.relative_to(root)): (os.readlink(p) if p.is_symlink() else p.read_bytes())
            for p in root.rglob("*") if p.is_file() or p.is_symlink()}


@pytest.mark.parametrize("provenance,kind", [("packaged-build", "refuse"),
    ("editable-source", "warn"), ("unknown", "refuse"), ("invalid-build-marker", "refuse")])
def test_provenance_and_nearest_ancestor(tmp_path, provenance, kind):
    project(tmp_path)
    child = tmp_path / "child"
    child.mkdir()
    assert pin.evaluate(child, {**WHEEL, "provenance": provenance}).kind == kind
    project(child, "version: '3.0.1.0'\n")
    assert pin.evaluate(child, WHEEL).kind == "ok"


@pytest.mark.parametrize("text", ["[", "[]", "", "version: null\n", "version: 3\n",
    "version: ''\n", "version: 'secret; echo stolen'\n"])
def test_malformed_pin_is_named_safe_refusal(tmp_path, text):
    project(tmp_path, text)
    verdict = pin.evaluate(tmp_path, EDITABLE)
    assert verdict.kind == "refuse"
    assert "invalid" in verdict.message.lower()
    assert "secret" not in verdict.message
    assert "uvx" not in verdict.message


@pytest.mark.parametrize("kind", ["directory", "dangling-link"])
def test_existing_nonfile_config_refuses_instead_of_appearing_unpinned(tmp_path, kind):
    config = tmp_path / ".dk/config.yaml"
    config.parent.mkdir()
    if kind == "directory":
        config.mkdir()
    else:
        config.symlink_to(tmp_path / "missing.yaml")
    assert pin.evaluate(tmp_path, EDITABLE).kind == "refuse"


def test_missing_project_or_historical_pin(tmp_path):
    assert pin.evaluate(tmp_path, WHEEL).kind == "none"
    project(tmp_path, "name: historical\n")
    assert pin.evaluate(tmp_path, WHEEL).kind == "none"


def test_invalid_installed_identity_is_safe(tmp_path):
    project(tmp_path)
    assert pin.evaluate(tmp_path, {**WHEEL, "version": "secret!"}).kind == "refuse"


def test_cli_wheel_refusal_and_safe_remedy(tmp_path, monkeypatch):
    project(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(pin, "installed_identity", lambda: WHEEL)
    result = runner.invoke(app, ["graph", "build"])
    assert result.exit_code == 3, result.output
    assert "uvx dkify@3.0.0 graph build" in result.output
    assert "dkify upgrade" in result.output
    result = runner.invoke(app, ["graph", "build", "secret-token", "--token=secret-value"])
    assert result.exit_code == 3
    assert "secret" not in result.output


def test_editable_warns_and_continues(tmp_path, monkeypatch):
    project(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(pin, "installed_identity", lambda: EDITABLE)
    result = runner.invoke(app, ["graph", "build"])
    assert result.exit_code == 0, result.output
    assert "running dkify deadbee from source; project pins 3.0.0" in result.stderr


@pytest.mark.parametrize("argv", [["--version"], ["--help"], ["graph", "--help"],
    ["upgrade", "--check"], ["doctor", "--help"], ["init", "--help"],
    ["migrate", "--help"], ["auth", "--help"], ["namespace", "--help"],
    ["fleet", "--help"], ["upgrades", "--help"]])
def test_remedies_and_help_remain_reachable(tmp_path, monkeypatch, argv):
    project(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(pin, "installed_identity", lambda: WHEEL)
    assert runner.invoke(app, argv).exit_code != 3


@pytest.mark.parametrize("identity,severity", [(WHEEL, "error"), (EDITABLE, "warn")])
def test_doctor_dk054(tmp_path, monkeypatch, identity, severity):
    from dkify.doctor_checks import DoctorCtx
    from dkify.doctor_checks.manifest import version_pin
    project(tmp_path)
    monkeypatch.setattr(pin, "installed_identity", lambda: identity)
    findings = version_pin(DoctorCtx(tmp_path, {}, None, None, None))
    assert len(findings) == 1
    assert findings[0].code == "DK054"
    assert findings[0].level == severity


def test_every_mcp_tool_blocked_and_stdio_is_valid(tmp_path, monkeypatch):
    from dkify.mcp import tools
    project(tmp_path)
    monkeypatch.chdir(tmp_path.parent)
    monkeypatch.setattr(pin, "installed_identity", lambda: WHEEL)
    messages = [{"jsonrpc": "2.0", "id": 1, "method": "initialize"},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]
    messages += [{"jsonrpc": "2.0", "id": i + 3, "method": "tools/call", "params": {"name": t["name"]}}
                 for i, t in enumerate(tools.list_tools())]
    result = runner.invoke(app, ["mcp", "serve", "--project", str(tmp_path)],
                           input="\n".join(json.dumps(m) for m in messages) + "\n")
    assert result.exit_code == 0, result.output
    frames = [json.loads(line) for line in result.stdout.splitlines()]
    assert len(frames) == len(messages) - 1
    assert frames[1]["result"]["tools"]
    for frame in frames[2:]:
        assert frame["result"]["isError"]
        assert "dkify upgrade" in frame["result"]["content"][0]["text"]
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["mcp", "tools", "--call", "dk_feature_context"])
    assert "dkify upgrade" in json.loads(result.stdout)["error"]


@pytest.mark.parametrize("name,mode", [("distributor", "on"), ("mesh", "on-local")])
def test_hook_failure_one_line_exit_zero(tmp_path, name, mode):
    project(tmp_path, f"{name}:\n  mode: {mode}\n")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    stub = bindir / "dkify"
    stub.write_text("#!/bin/sh\nprintf 'refused\\n  run: dkify upgrade\\n' >&2\nexit 3\n")
    stub.chmod(0o755)
    result = subprocess.run(["bash", str(REPO_ROOT / f"templates/scripts/{name}-status-brief.sh")],
        cwd=tmp_path, env={**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"}, text=True, capture_output=True)
    assert result.returncode == 0
    assert len(result.stdout.splitlines()) == 1
    assert "dkify upgrade" in result.stdout
    assert not result.stderr


def test_upgrade_pin_check_apply_comments_and_purity(scaffold_factory, monkeypatch):
    root = scaffold_factory()
    set_pin(root, "3.0.0")
    cfg = root / ".dk/config.yaml"
    cfg.write_text("# keep this comment\n" + cfg.read_text())
    monkeypatch.setattr(pin, "installed_identity", lambda: WHEEL)
    before = snapshot(root)
    result = runner.invoke(app, ["upgrade", "--check"])
    assert result.exit_code == 1, result.output
    assert "version: 3.0.0 → 3.0.1" in result.output
    assert snapshot(root) == before
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert read_config(root)["version"] == "3.0.1"
    assert "# keep this comment" in cfg.read_text()
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0


def test_upgrade_downgrade_before_any_writes(scaffold_factory, monkeypatch):
    root = scaffold_factory()
    set_pin(root, "4.0.0")
    monkeypatch.setattr(pin, "installed_identity", lambda: WHEEL)
    before = snapshot(root)
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 1
    assert "project pins a newer dkify; install it" in result.output
    assert snapshot(root) == before


def test_failed_late_migration_does_not_publish_pin(scaffold_factory, monkeypatch):
    from dkify.config import migrate
    root = scaffold_factory()
    set_pin(root, "3.0.0")
    monkeypatch.setattr(pin, "installed_identity", lambda: WHEEL)
    def fail(*args, **kwargs):
        raise RuntimeError("forced migration failure")
    monkeypatch.setattr(migrate, "normalize_command_ids", fail)
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code != 0
    assert read_config(root)["version"] == "3.0.0"


def test_adopt_preserves_config(scaffold_factory, monkeypatch):
    root = scaffold_factory()
    set_pin(root, "3.0.0")
    monkeypatch.setattr(pin, "installed_identity", lambda: WHEEL)
    before = snapshot(root)
    result = runner.invoke(app, ["upgrade", "--adopt"])
    assert result.exit_code == 0, result.output
    after = snapshot(root)
    assert {k: v for k, v in before.items() if k != ".dk/manifest.json"} == {
        k: v for k, v in after.items() if k != ".dk/manifest.json"}


@pytest.mark.parametrize("fixture", ["scaffold_251", "scaffold_260", "rc1_project"])
def test_historical_upgrade_pin_converges(fixture, request, monkeypatch):
    root = request.getfixturevalue(fixture)
    monkeypatch.chdir(root)
    monkeypatch.setattr(pin, "installed_identity", lambda: {**WHEEL, "version": dkify.__version__})
    before = snapshot(root)
    result = runner.invoke(app, ["upgrade", "--check"])
    assert result.exit_code == 1
    assert snapshot(root) == before
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert read_config(root)["version"] == dkify.__version__
    result = runner.invoke(app, ["upgrade", "--check"])
    assert result.exit_code == 0, result.output


def test_programmatic_launch_boundaries_refuse(tmp_path, monkeypatch):
    from dkify.runtime.invoke import build
    from dkify.runtime.direct import DirectIntegration, main
    from dkify.agents.runtime import InvocationSpec
    from dkify.execution.worker import verify_checkout
    project(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(pin, "installed_identity", lambda: WHEEL)
    for invoke in [lambda: build("claude", "dk-plan", project_root=tmp_path),
                   lambda: verify_checkout({}, tmp_path), main,
                   lambda: DirectIntegration().headless_invoke(InvocationSpec(
                       command="dk-plan", body="", run_id="r", result_path=tmp_path / "result", cwd=tmp_path))]:
        with pytest.raises(pin.PinRefusal, match="dkify upgrade"):
            invoke()


def test_distributor_programmatic_launch_refuses_before_bootstrap(tmp_path, monkeypatch):
    from dkify import distributor
    project(tmp_path)
    monkeypatch.setattr(pin, "installed_identity", lambda: WHEEL)
    monkeypatch.setattr(distributor, "ensure_dkd", lambda *a, **kw: pytest.fail("must not bootstrap"))
    with pytest.raises(pin.PinRefusal, match="dkify upgrade"):
        distributor._passthrough(["run"], tmp_path)


@pytest.mark.parametrize("failure", ["conflict", "blocked", "held"])
def test_required_migration_retains_pin_and_reports_paths(scaffold_factory, monkeypatch, failure):
    from dkify.scaffold import upgrade_steps as steps
    from dkify.scaffold.refresh import Outcome, Status
    root = scaffold_factory()
    set_pin(root, "3.0.0")
    monkeypatch.setattr(pin, "installed_identity", lambda: WHEEL)
    original = steps.UPGRADE_STEPS
    def hold(ctx):
        if failure == "held":
            ctx.held_for_dkd = "required runtime migration deferred"
        elif failure == "blocked":
            ctx.blocked.append("required/path: unsafe target")
        else:
            ctx.report.outcomes.append(Outcome(ctx.core_plan[0], Status.CONFLICT))
    monkeypatch.setattr(steps, "UPGRADE_STEPS", tuple(
        item for step in original
        for item in ((steps.Step("hold", hold), step) if step.name == "pin" else (step,))))
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 1, result.output
    assert "pin retained" in result.output
    assert read_config(root)["version"] == "3.0.0"
    # Once the cause is resolved, a retry converges without force/adopt.
    monkeypatch.setattr(steps, "UPGRADE_STEPS", original)
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert read_config(root)["version"] == "3.0.1"


def test_retained_user_orphans_do_not_block_pin(scaffold_factory, monkeypatch):
    root = scaffold_factory()
    set_pin(root, "3.0.0")
    (root / "QWEN.md").write_text("my local context\n")
    (root / ".dk/github-ci.yml").write_text("my old CI workflow\n")
    monkeypatch.setattr(pin, "installed_identity", lambda: WHEEL)
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert read_config(root)["version"] == "3.0.1"
    assert (root / "QWEN.md").read_text() == "my local context\n"
    assert (root / ".dk/github-ci.yml").read_text() == "my old CI workflow\n"


def test_state_commit_failure_does_not_advance_pin(scaffold_factory, monkeypatch):
    from dkify.scaffold import manifest
    root = scaffold_factory()
    set_pin(root, "3.0.0")
    monkeypatch.setattr(pin, "installed_identity", lambda: WHEEL)
    def fail(*args, **kwargs):
        raise OSError("forced manifest write failure")
    monkeypatch.setattr(manifest, "save", fail)
    assert runner.invoke(app, ["upgrade"]).exit_code != 0
    assert read_config(root)["version"] == "3.0.0"


def test_malformed_upgrade_is_pure_and_doctor_names_pin(scaffold_factory, monkeypatch):
    from dkify.doctor import collect
    root = scaffold_factory()
    (root / ".dk/config.yaml").write_text("[invalid yaml")
    monkeypatch.setattr(pin, "installed_identity", lambda: WHEEL)
    before = snapshot(root)
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 1
    assert "Invalid .dk/config.yaml" in result.output
    assert snapshot(root) == before
    findings = collect(root)
    assert any(f.code == "DK054" for f in findings)
    assert not any(f.code == "DK055" for f in findings)


def test_help_as_an_option_value_does_not_bypass_pin(tmp_path, monkeypatch):
    project(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(pin, "installed_identity", lambda: WHEEL)
    result = runner.invoke(app, ["graph", "build", "--feature", "--help"])
    assert result.exit_code == 3


def test_editable_mcp_warning_never_reaches_json_stdout(tmp_path, monkeypatch):
    project(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(pin, "installed_identity", lambda: EDITABLE)
    result = runner.invoke(app, ["mcp", "tools", "--call", "dk_feature_context"])
    assert result.exit_code == 0
    assert isinstance(json.loads(result.stdout), dict)
    assert "running dkify deadbee from source" in result.stderr


def test_dogfood_repo_is_pinned_to_the_source_version():
    assert read_config(REPO_ROOT)["version"] == dkify.__version__
    assert pin.evaluate(REPO_ROOT).kind in {"ok", "warn"}


@pytest.mark.parametrize("pinned,installed,blocked", [
    ("3.0.0", "3.0.0rc1", True), ("3.0.0rc1", "3.0.0", False),
    ("3.0.0", "3.0.0.0", False), ("3.0.0+local", "3.0.0", True),
])
def test_upgrade_uses_pep440_ordering(tmp_path, monkeypatch, pinned, installed, blocked):
    project(tmp_path, f"version: '{pinned}'\n")
    monkeypatch.setattr(pin, "installed_identity", lambda: {**EDITABLE, "version": installed})
    if blocked:
        with pytest.raises(pin.PinRefusal, match="newer dkify"):
            pin.upgrade_version(tmp_path)
    else:
        assert pin.upgrade_version(tmp_path) == installed


@pytest.mark.parametrize("name,mode", [("distributor", "on"), ("mesh", "on-local")])
def test_upgraded_hook_refusal_is_visible(scaffold_factory, monkeypatch, name, mode):
    root = scaffold_factory(distributor="on")
    cfg = read_config(root)
    cfg[name]["mode"] = mode
    write_config(root, cfg)
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    bindir = root / "test-bin"
    bindir.mkdir()
    stub = bindir / "dkify"
    stub.write_text("#!/bin/sh\nprintf 'refused\\n run: dkify upgrade\\n' >&2\nexit 3\n")
    stub.chmod(0o755)
    result = subprocess.run(["bash", str(root / f".dk/scripts/bash/{name}-status-brief.sh")],
        cwd=root, env={**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"}, text=True, capture_output=True)
    assert result.returncode == 0
    assert len(result.stdout.splitlines()) == 1
    assert "dkify upgrade" in result.stdout
    assert not result.stderr


def test_hosted_worker_returns_existing_failure_envelope_before_execution(tmp_path, monkeypatch):
    from tests.test_execution_worker import execution_project
    from dkify.execution.worker import execute
    from dkify.execution.contract import result_schema
    import jsonschema

    root, request = execution_project.__wrapped__(tmp_path, monkeypatch)
    set_pin(root, "3.0.0")
    monkeypatch.setattr(pin, "installed_identity", lambda: WHEEL)
    result = execute(request, root)
    assert result["status"] == "failed"
    assert "This project pins dkify 3.0.0" in result["errorMessage"]
    assert "dkify upgrade" in result["errorMessage"]
    assert not (root / "greeting.txt").exists()
    jsonschema.validate(result, result_schema())


def test_failed_required_index_migration_retains_pin(scaffold_factory, monkeypatch):
    from dkify.scaffold import init
    root = scaffold_factory()
    set_pin(root, "3.0.0")
    monkeypatch.setattr(pin, "installed_identity", lambda: WHEEL)
    monkeypatch.setattr(init, "untrack_machine_local", lambda root: ([], [".goose/slash-commands.yaml"]))
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 1
    assert "pin retained" in result.output
    assert read_config(root)["version"] == "3.0.0"


@pytest.mark.parametrize('argv,expected,text', [
    (['upgrade', '--check'], 1, 'Upgrade summary'),
    (['doctor', '--deprecations'], 0, 'remove in'),
    (['graph', 'build', '--help'], 0, 'Usage:'),
    (['upgrade', '--help'], 0, 'Usage:'),
])
def test_root_no_refresh_preserves_wheel_recovery_and_help(tmp_path, monkeypatch, argv, expected, text):
    project(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    monkeypatch.setattr(pin, 'installed_identity', lambda: WHEEL)
    before = snapshot(tmp_path)
    result = runner.invoke(app, ['--no-refresh', *argv])
    assert result.exit_code == expected, result.output
    assert text.lower() in result.output.lower()
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize('private_args', [[], ['secret-positional', '--token=secret-value'], ['--token', '--help']])
def test_root_no_refresh_still_refuses_with_safe_command_remedy(tmp_path, monkeypatch, private_args):
    project(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    monkeypatch.setattr(pin, 'installed_identity', lambda: WHEEL)
    result = runner.invoke(app, ['--no-refresh', 'graph', 'build', *private_args])
    assert result.exit_code == 3, result.output
    assert 'uvx dkify@3.0.0 graph build' in result.output
    assert 'secret' not in result.output
    assert '--token' not in result.output
