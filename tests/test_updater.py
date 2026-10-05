"""Promotion preserves the last working install and never installs checkout bytes. [NOLOG]"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import zipfile

import pytest
from typer.testing import CliRunner

from dkify import updater


def test_update_refuses_foreign_uv_launcher_owner(accepted, tmp_path, monkeypatch):
    launcher = tmp_path / "bin" / "dkify"
    launcher.parent.mkdir()
    launcher.write_text("foreign")
    receipt = tmp_path / "tools" / "dk-cli" / "uv-receipt.toml"
    receipt.parent.mkdir(parents=True)
    receipt.write_text(
        '[tool]\nrequirements = [{ name = "dk-cli" }]\n'
        'entrypoints = [{ name = "dkify", install-path = "' + str(launcher) + '", from = "dk-cli" }]\n'
    )
    monkeypatch.setenv("UV_TOOL_DIR", str(tmp_path / "tools"))

    with pytest.raises(updater.UpdateError, match="foreign uv tool"):
        updater.update(accepted, launcher=launcher)
    assert launcher.read_text() == "foreign"
from dkify.cli import app
from tests.test_release_baseline import manifest, installed


@pytest.fixture
def accepted(tmp_path, monkeypatch):
    monkeypatch.setenv("DKIFY_UPDATE_HOME", str(tmp_path / "updates"))
    wheel = tmp_path / "dkify-2.0.1-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("dkify/_build.json", json.dumps({"sha": "a" * 40, "version": "2.0.1"}))
    data = manifest()
    data["artifacts"] = {"dkify_wheel": {"url": str(wheel), "sha256": "sha256:" + hashlib.sha256(wheel.read_bytes()).hexdigest()}}
    return data


def stage_commands(monkeypatch, *, fail=None):
    commands = []
    def run(argv):
        argv = [str(x) for x in argv]
        commands.append(argv)
        if fail and fail(argv):
            raise updater.UpdateError("planted failure")
        if argv[1:3] == ["-m", "venv"]:
            binary = Path(argv[3]) / "bin/dkify"
            binary.parent.mkdir(parents=True)
            binary.write_text("staged binary")
        if "installed_identity" in argv[-1]:
            return json.dumps(installed())
        return ""
    monkeypatch.setattr(updater, "_run", run)
    return commands


def test_preview_has_no_files_network_or_subprocess(accepted, monkeypatch):
    monkeypatch.setattr(updater, "_run", lambda _: pytest.fail("preview ran process"))
    monkeypatch.setattr(updater, "_download", lambda *args: pytest.fail("preview downloaded"))
    assert updater.update(accepted, check=True)["status"] == "available"
    assert not updater.home().exists()


def test_rejects_candidate_or_no_immutable_artifact(accepted):
    accepted["status"] = "candidate"
    with pytest.raises(ValueError): updater.update(accepted)
    accepted["status"] = "certified"
    accepted.pop("artifacts")
    with pytest.raises(updater.UpdateError): updater.update(accepted)
    assert not updater.home().exists()


def test_bad_hash_never_runs_installer_or_changes_launcher(accepted, tmp_path, monkeypatch):
    accepted["artifacts"]["dkify_wheel"]["sha256"] = "sha256:" + "b" * 64
    commands = stage_commands(monkeypatch)
    launcher = tmp_path / "dkify"
    launcher.write_text("original")
    with pytest.raises(updater.UpdateError, match="hash"):
        updater.update(accepted, launcher=launcher)
    assert launcher.read_text() == "original"
    assert not commands


def test_verification_failure_retains_old_install(accepted, tmp_path, monkeypatch):
    commands = stage_commands(monkeypatch, fail=lambda argv: "conformance" in argv)
    launcher = tmp_path / "dkify"
    launcher.write_text("original")
    with pytest.raises(updater.UpdateError): updater.update(accepted, launcher=launcher)
    assert launcher.read_text() == "original" and not launcher.is_symlink()
    assert not (updater.home() / "current").exists()
    assert list((updater.home() / "environments").iterdir()) == []
    assert any("pip" in command and "check" in command for command in commands)


def test_promotion_preserves_extras_and_rollback(accepted, tmp_path, monkeypatch):
    commands = stage_commands(monkeypatch)
    launcher = tmp_path / "dkify"
    launcher.write_text("original")
    result = updater.update(accepted, extras=["runtime"], launcher=launcher)
    assert result["status"] == "updated" and launcher.read_text() == "staged binary"
    assert any(command[-1].endswith(".whl[runtime]") for command in commands)
    assert updater.update(accepted)["status"] == "current"
    assert updater.rollback()["status"] == "rolled-back"
    assert launcher.read_text() == "original"


def test_update_defers_under_managed_lease(accepted, monkeypatch):
    stage_commands(monkeypatch)
    with updater.installation_lock(shared=True):
        with pytest.raises(updater.UpdateDeferred): updater.update(accepted)
    assert not (updater.home() / "environments").exists()


def test_lock_excludes_another_process(accepted):
    with updater.installation_lock(shared=True):
        result = subprocess.run([__import__("sys").executable, "-c", "from dkify.updater import installation_lock, UpdateDeferred\ntry:\n with installation_lock(): pass\nexcept UpdateDeferred:\n raise SystemExit(23)"], capture_output=True, text=True)
    assert result.returncode == 23


def test_upgrade_cli_without_accepted_manifest_never_invokes_git(tmp_path, monkeypatch):
    monkeypatch.delenv("DK_RELEASE_BASELINE", raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("subprocess.run", lambda *a, **k: pytest.fail("attempted source install"))
    result = CliRunner().invoke(app, ["fleet", "upgrade", "--repo", str(tmp_path)])
    assert result.exit_code == 1


def test_schedule_is_preview_only_until_opt_in(tmp_path, monkeypatch):
    from dkify.update_schedule import configure
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr("platform.system", lambda: "Linux")
    monkeypatch.setattr("subprocess.run", lambda *a, **k: pytest.fail("preview enabled scheduler"))
    report = configure("https://releases.example/accepted.json")
    assert report["status"] == "preview" and not (tmp_path / ".config").exists()
    assert "--manifest" in next(v for k, v in report["files"].items() if k.endswith(".service"))


def test_real_wheel_install_promote_and_restore(tmp_path, monkeypatch):
    """Cross the wheel/venv/process boundary with an offline dependency-free fixture."""
    monkeypatch.setenv("DKIFY_UPDATE_HOME", str(tmp_path / "updates"))
    monkeypatch.setenv("PIP_NO_INDEX", "1")
    wheel = tmp_path / "dkify-2.0.1-py3-none-any.whl"
    files = {
        "dkify/__init__.py": '__version__ = "2.0.1"\n',
        "dkify/_build.json": json.dumps({"version": "2.0.1", "sha": "a" * 40}),
        "dkify/release_baseline.py": 'def installed_identity():\n return {"version":"2.0.1", "sha":"' + "a" * 40 + '", "dirty":False, "provenance":"packaged-build"}\n',
        "dkify/cli.py": 'def main():\n print("verified fixture entrypoint")\n',
        "dkify-2.0.1.dist-info/METADATA": "Metadata-Version: 2.1\nName: dkify\nVersion: 2.0.1\n",
        "dkify-2.0.1.dist-info/WHEEL": "Wheel-Version: 1.0\nGenerator: regression\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        "dkify-2.0.1.dist-info/entry_points.txt": "[console_scripts]\ndkify = dkify.cli:main\n",
    }
    files["dkify-2.0.1.dist-info/RECORD"] = "".join(f"{name},,\n" for name in [*files, "dkify-2.0.1.dist-info/RECORD"])
    with zipfile.ZipFile(wheel, "w") as archive:
        for name, text in files.items(): archive.writestr(name, text)
    data = manifest()
    data["artifacts"] = {"dkify_wheel": {"url": str(wheel), "sha256": "sha256:" + hashlib.sha256(wheel.read_bytes()).hexdigest()}}
    launcher = tmp_path / "bin/dkify"
    launcher.parent.mkdir()
    launcher.write_text("#!/bin/sh\necho original\n")
    launcher.chmod(0o755)
    assert updater.update(data, extras=[], launcher=launcher)["status"] == "updated"
    # The launcher runs as a user's shell would, without the caller's import paths — as
    # `updater._run` does. `dkify implement` prepends the checkout's `src` to every gate's
    # PYTHONPATH, and inherited, it made the staged venv import the checkout instead of the
    # fixture wheel (`No module named 'typer'`): red on every gate, green by hand.
    clean = {k: v for k, v in os.environ.items() if k not in {"PYTHONPATH", "PYTHONHOME"}}
    result = subprocess.run([str(launcher), "--help"], capture_output=True, text=True, env=clean)
    assert result.returncode == 0 and "verified fixture" in result.stdout, result.stderr
    updater.rollback()
    assert subprocess.run([str(launcher)], capture_output=True, text=True, env=clean).stdout.strip() == "original"


def test_activation_metadata_failure_restores_launcher(accepted, tmp_path, monkeypatch):
    stage_commands(monkeypatch)
    launcher = tmp_path / "dkify"
    launcher.write_text("original")
    monkeypatch.setattr(updater, "_save", lambda _: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError): updater.update(accepted, launcher=launcher)
    assert launcher.read_text() == "original"
    assert not (updater.home() / "current").exists()


def test_second_generation_rollback_preserves_first_extras(accepted, tmp_path, monkeypatch):
    stage_commands(monkeypatch)
    launcher = tmp_path / "dkify"
    launcher.write_text("original")
    updater.update(accepted, extras=[], launcher=launcher)
    first = (updater.home() / "current").resolve()
    updater.update(accepted, extras=["runtime"], launcher=launcher)
    second = (updater.home() / "current").resolve()
    assert first != second
    updater.rollback()
    assert (updater.home() / "current").resolve() == first
    assert updater._state()["extras"] == []
    updater.rollback()
    assert launcher.read_text() == "original"
    # A subsequent update after a first-generation rollback remains valid.
    assert updater.update(accepted, extras=[], launcher=launcher)["status"] == "updated"


def test_prepare_artifact_keeps_acceptance_and_matches_actual_bytes(accepted):
    data = manifest()
    prepared = updater.prepare_artifact(data, Path(accepted["artifacts"]["dkify_wheel"]["url"]))
    assert prepared["acceptance"] == data["acceptance"]
    assert prepared["artifacts"] == accepted["artifacts"]
    assert "artifacts" not in data
    data["status"] = "candidate"
    with pytest.raises(ValueError): updater.prepare_artifact(data, Path(accepted["artifacts"]["dkify_wheel"]["url"]))


def test_new_managed_run_during_staging_defers_promotion(accepted, tmp_path, monkeypatch):
    stage_commands(monkeypatch)
    original_run = updater._run
    lease = updater.installation_lock(shared=True)
    entered = False
    def run(argv):
        nonlocal entered
        result = original_run(argv)
        if "conformance" in argv:
            lease.__enter__()
            entered = True
        return result
    monkeypatch.setattr(updater, "_run", run)
    launcher = tmp_path / "dkify"
    launcher.write_text("original")
    try:
        with pytest.raises(updater.UpdateDeferred): updater.update(accepted, launcher=launcher)
        assert launcher.read_text() == "original"
    finally:
        if entered: lease.__exit__(None, None, None)


def test_failed_activation_recovery_never_deletes_active_environment(accepted, tmp_path, monkeypatch):
    stage_commands(monkeypatch)
    launcher = tmp_path / "dkify"
    launcher.write_text("original")
    monkeypatch.setattr(updater, "_save", lambda _: (_ for _ in ()).throw(OSError("state failure")))
    original_link = updater._link
    def link(target, path):
        if str(target).endswith("original-launcher"):
            raise OSError("restore failed")
        original_link(target, path)
    monkeypatch.setattr(updater, "_link", link)
    with pytest.raises(OSError): updater.update(accepted, launcher=launcher)
    assert launcher.exists() and launcher.read_text() == "staged binary"
    assert (updater.home() / "current/bin/dkify").exists()


@pytest.mark.parametrize("version", ["2.0.1rc1", "2.0.1a1", "2.0.1.dev2", "not-a-version"])
def test_stable_updates_reject_preview_versions_before_staging(accepted, version):
    accepted["sources"]["dkify"]["version"] = version
    with pytest.raises(updater.UpdateError):
        updater.update(accepted, check=True)
    assert not updater.home().exists()


def test_stable_postrelease_is_valid(accepted):
    accepted["sources"]["dkify"]["version"] = "2.0.1.post1"
    assert updater.update(accepted, check=True)["status"] == "available"


def test_new_update_cycle_backs_up_current_external_install(accepted, tmp_path, monkeypatch):
    stage_commands(monkeypatch)
    launcher = tmp_path / "dkify"
    launcher.write_text("first installation")
    updater.update(accepted, extras=[], launcher=launcher)
    updater.rollback()
    # An external installer replaces the restored launcher between managed cycles.
    launcher.unlink()
    launcher.write_text("new external installation")
    updater.update(accepted, extras=[], launcher=launcher)
    updater.rollback()
    assert launcher.read_text() == "new external installation"


def test_staged_verification_cannot_import_the_checkout(tmp_path, monkeypatch):
    """Verification imports the staged interpreter, never task PYTHONPATH/cwd. [NOLOG]"""
    import sys
    (tmp_path / 'json.py').write_text('raise RuntimeError("checkout module imported")\n')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('PYTHONPATH', str(tmp_path))
    assert updater._run([sys.executable, '-c', 'import json; print(json.dumps({"installed": True}))']).strip() == '{"installed": true}'


def test_private_github_release_uses_authenticated_cli_without_token_argv(tmp_path, monkeypatch):
    commands=[]
    monkeypatch.setattr(updater.shutil,'which',lambda name:'/usr/bin/gh')
    monkeypatch.setattr(updater,'_run',lambda argv:commands.append(argv))
    updater._download('https://github.com/data-kinetic/dkify/releases/download/v2.2.0/dkify.whl',tmp_path/'artifact.whl')
    assert commands==[['gh','release','download','v2.2.0','--repo','data-kinetic/dkify','--pattern','dkify.whl','--output',str(tmp_path/'artifact.whl')]]


# ---------- #418: main's 3.0.0 must order ahead of the 2.6.0 maintenance release ----------


def test_3_0_0_orders_ahead_of_the_2_6_0_maintenance_release_and_2_5_1():
    from packaging.version import Version
    assert Version("3.0.0") > Version("2.6.0") > Version("2.5.1")


def test_stable_update_accepts_3_0_0_as_a_valid_target(accepted):
    accepted["sources"]["dkify"]["version"] = "3.0.0"
    version = updater.validate_stable_version(accepted)
    assert str(version) == "3.0.0"
    assert not version.is_prerelease and not version.is_devrelease
