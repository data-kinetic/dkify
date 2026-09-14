"""Re-enabling a launchd schedule must not fail or interrupt an unchanged job. [NOLOG]"""

import plistlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from dkify.update_schedule import configure
from dkify.updater import UpdateError


@pytest.fixture
def launchd(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr("platform.system", lambda: "Darwin")
    calls = []
    state = {"loaded": False, "reject_next_bootstrap": False}

    def run(args, **kwargs):
        calls.append(args)
        code = 0
        if args[1] == "print":
            code = 0 if state["loaded"] else 113
        elif args[1] == "bootout":
            state["loaded"] = False
        elif args[1] == "bootstrap":
            if state["reject_next_bootstrap"]:
                state["reject_next_bootstrap"] = False
                code = 5
            elif state["loaded"]:
                code = 5
            else:
                state["loaded"] = True
        return SimpleNamespace(returncode=code)

    monkeypatch.setattr("subprocess.run", run)
    return (
        state,
        calls,
        tmp_path / "Library/LaunchAgents/com.datakinetic.dkify-update.plist",
    )


def test_repeated_enable_is_noop_for_loaded_identical_job(launchd):
    state, calls, path = launchd
    assert (
        configure("https://example.test/accepted.json", enable=True)["status"]
        == "enabled"
    )
    calls.clear()
    before = path.read_bytes()
    assert (
        configure("https://example.test/accepted.json", enable=True)["status"]
        == "enabled"
    )
    assert [call[1] for call in calls] == ["print"]
    assert path.read_bytes() == before and state["loaded"]


def test_changed_schedule_reloads_existing_job(launchd):
    state, calls, path = launchd
    configure("https://example.test/old.json", enable=True)
    calls.clear()
    configure("https://example.test/new.json", enable=True)
    assert [call[1] for call in calls] == ["print", "bootout", "bootstrap"]
    assert (
        plistlib.loads(path.read_bytes())["ProgramArguments"][-1]
        == "https://example.test/new.json"
    )
    assert state["loaded"]


def test_rejected_replacement_restores_loaded_schedule(launchd):
    state, _calls, path = launchd
    configure("https://example.test/old.json", enable=True)
    original = path.read_bytes()
    state["reject_next_bootstrap"] = True
    with pytest.raises(UpdateError):
        configure("https://example.test/new.json", enable=True)
    assert path.read_bytes() == original and state["loaded"]


def test_failed_first_enable_removes_unusable_plist(launchd):
    state, _calls, path = launchd
    state["reject_next_bootstrap"] = True
    with pytest.raises(UpdateError):
        configure("https://example.test/accepted.json", enable=True)
    assert not path.exists() and not state["loaded"]


def test_disable_already_disabled_is_noop(launchd):
    _state, calls, path = launchd
    assert (
        configure("https://example.test/accepted.json", disable=True)["status"]
        == "disabled"
    )
    assert [call[1] for call in calls] == ["print"]
    assert not path.exists()


def test_macos_preview_has_no_side_effects(launchd):
    _state, calls, path = launchd
    assert configure("https://example.test/accepted.json")["status"] == "preview"
    assert calls == [] and not path.exists()


def test_schedule_change_defers_while_updater_is_active(launchd):
    from dkify.updater import UpdateDeferred, installation_lock

    state, calls, path = launchd
    configure("https://example.test/old.json", enable=True)
    previous = path.read_bytes()
    calls.clear()
    with installation_lock(lock_name="update-lock"), pytest.raises(UpdateDeferred):
        configure("https://example.test/new.json", enable=True)
    assert [call[1] for call in calls] == ["print"]
    assert path.read_bytes() == previous and state["loaded"]
