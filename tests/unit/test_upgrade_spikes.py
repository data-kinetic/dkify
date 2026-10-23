"""Maintainer spike controls: no real machine installs or production updater."""
import errno
import importlib.util
import json
import os
import shutil
import signal
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/upgrade_recovery_spike.py"
spec = importlib.util.spec_from_file_location("upgrade_recovery_spike", SCRIPT)
spike = importlib.util.module_from_spec(spec)
spec.loader.exec_module(spike)


def journal(root):
    artifact = root / "artifacts" / "old.whl"
    spike.atomic(artifact, b"old distribution")
    receipt = {"wheels": {"old": "old.whl", "new": "new.whl"},
               "artifacts": {"old.whl": spike.digest(artifact.read_bytes())},
               "phase": "after_shim", "surfaces": {"share": "old-share\n", "shim": "old-shim\n"}}
    spike.save(root / "journal.json", receipt)
    for name in receipt["surfaces"]:
        spike.atomic(root / name, f"new-{name}\n".encode())
    return receipt


def test_environment_does_not_inherit_install_or_provider_settings(tmp_path, monkeypatch):
    for key in ("UV_TOOL_DIR", "UV_TOOL_BIN_DIR", "UV_CACHE_DIR", "DKIFY_HOME", "HOME", "CODEX_HOME",
                "PYTHONPATH", "UV_INDEX_URL", "PIP_INDEX_URL", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(key, str(tmp_path / "forbidden-real-machine"))
    env = spike.environment(tmp_path, "live", "cache")
    for key in ("UV_TOOL_DIR", "UV_TOOL_BIN_DIR", "UV_CACHE_DIR", "DKIFY_HOME", "HOME", "CODEX_HOME"):
        assert Path(env[key]).is_relative_to(tmp_path)
    assert not set(env) & {"PYTHONPATH", "UV_INDEX_URL", "PIP_INDEX_URL", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"}
    assert env["UV_OFFLINE"] == "1"
    assert env["UV_PYTHON_DOWNLOADS"] == "never"


@pytest.mark.parametrize("damage", ["missing", "changed", "symlink", "user_edit"])
def test_recovery_refuses_without_touching_surfaces(tmp_path, monkeypatch, damage):
    journal(tmp_path)
    if damage == "missing":
        (tmp_path / "artifacts/old.whl").unlink()
    elif damage == "changed":
        spike.atomic(tmp_path / "artifacts/old.whl", b"damaged")
    elif damage == "symlink":
        (tmp_path / "share").unlink()
        (tmp_path / "share").symlink_to(tmp_path / "shim")
    else:
        spike.atomic(tmp_path / "share", b"user edit")
    monkeypatch.setattr(spike, "install", lambda *a, **k: pytest.fail("must refuse before installation"))
    before = {name: (tmp_path / name).read_bytes() for name in ("share", "shim", "journal.json")}
    result = spike.recover(tmp_path)
    assert result["status"] == ("conflict" if damage in ("symlink", "user_edit") else "recovery-required")
    assert before == {name: (tmp_path / name).read_bytes() for name in before}


@pytest.mark.parametrize("failure", ["installation", "verification"])
def test_failed_recovery_never_claims_success_or_restores_files(tmp_path, monkeypatch, failure):
    journal(tmp_path)
    def fail(*args, **kwargs):
        raise RuntimeError("injected recovery failure")
    monkeypatch.setattr(spike, "install", fail if failure == "installation" else lambda *a, **k: None)
    monkeypatch.setattr(spike, "verify_runtime", fail)
    result = spike.recover(tmp_path)
    assert result == {"status": "recovery-required", "reason": "injected recovery failure"}
    assert (tmp_path / "share").read_text() == "new-share\n"
    assert json.loads((tmp_path / "journal.json").read_text())["phase"] == "recovering"


def test_atomic_disk_failure_preserves_last_durable_journal(tmp_path, monkeypatch):
    path = tmp_path / "journal.json"
    spike.save(path, {"phase": "prepared"})
    def fail(*args):
        raise OSError(errno.ENOSPC, "injected full disk")
    monkeypatch.setattr(spike.os, "replace", fail)
    with pytest.raises(OSError, match="injected full disk"):
        spike.save(path, {"phase": "before_install"})
    assert json.loads(path.read_text()) == {"phase": "prepared"}
    assert list(tmp_path.iterdir()) == [path]


def test_verified_recovery_can_be_repeated(tmp_path, monkeypatch):
    journal(tmp_path)
    monkeypatch.setattr(spike, "install", lambda *a, **k: None)
    monkeypatch.setattr(spike, "verify_runtime", lambda *a, **k: {"verified": True})
    for _ in range(2):
        assert spike.recover(tmp_path)["status"] == "recovered"
        assert (tmp_path / "share").read_text() == "old-share\n"
        assert json.loads((tmp_path / "journal.json").read_text())["phase"] == "recovered"


def test_worker_refuses_arbitrary_existing_root(tmp_path):
    code, out, error = spike.call([sys.executable, str(SCRIPT), "--worker", "recover", "--root", str(tmp_path)],
                                  tmp_path, spike.environment(tmp_path, "helper", "cache"))
    assert code == 2
    assert "not an isolated recovery experiment" in error
    assert not out


@pytest.mark.skipif(os.name != "posix" or not shutil.which("uv"), reason="actual uv/POSIX SIGKILL experiment")
def test_actual_uv_replacement_and_offline_recovery(tmp_path):
    # Execute the standalone orchestrator and independent helpers. Do not mock uv.
    code, out, error = spike.call([sys.executable, str(SCRIPT)], tmp_path,
                                  spike.environment(tmp_path, "outer", "outer-cache"), timeout_s=180)
    assert code == 0, error
    report = json.loads(out)
    results = {case["scenario"]: case for case in report["scenarios"]}
    assert report["offline"]
    for point in spike.BOUNDARIES:
        assert results[point]["helper_exit"] == -signal.SIGKILL
        assert results[point]["recovery"]["status"] == "recovered"
        assert results[point]["recovery"]["identity"]["dependency"] == "retained-1"
    assert results["install_failure"]["failed_install_preserved_prior"] is True
    assert results["artifact_missing"]["recovery"]["status"] == "recovery-required"
    assert results["artifact_corrupt"]["recovery"]["status"] == "recovery-required"
    assert results["subsequent_edit"]["recovery"]["status"] == "conflict"
    assert not list(tmp_path.glob(".upgrade-spike-*"))
