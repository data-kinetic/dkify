"""The auto-forward policy (#916): a machine moves to the newest build at most once a day, only when nothing is
in the way, and a build that fails its own doctor is rolled back. The network is never the subject: discovery
and the child process are stubs, and what is asserted is the decision and the line a person reads."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from dkify import forward, hooks, paths, upgrade

CURRENT = {"source": {"repository": upgrade.UPSTREAM, "commit": "a" * 40, "version": "3.10.1"}}
TARGET = {"source": {"repository": upgrade.UPSTREAM, "commit": "b" * 40, "version": "3.10.2"}}
RUN = "upgrade-" + "a" * 24


def _iso(when: datetime) -> str:
    return when.astimezone(timezone.utc).isoformat(timespec="seconds")


def ago(**fields) -> str:
    return _iso(datetime.now(timezone.utc) - timedelta(**fields))


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """A home of its own, and a cwd that is nobody's project until a test says so."""
    directory = tmp_path / "home"
    directory.mkdir()
    monkeypatch.setenv("DKIFY_HOME", str(directory))
    monkeypatch.chdir(tmp_path)
    return directory


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "repo"
    (root / ".dk").mkdir(parents=True)
    (root / ".dk" / "config.toml").write_text("")
    return root


def stamp(**fields) -> dict:
    document = {"schema": forward.SCHEMA, "checked_at": ago()}
    document.update(fields)
    forward.write_stamp(document)
    return document


class Stub:
    """The one reviewed upgrade, stubbed at its boundary: what it is told to do is recorded, not done."""

    def __init__(self, monkeypatch, *, state="complete", validate=(True, ""), rollback=(True, ""),
                 findings=(), projects=()):
        self.calls: list[str] = []
        monkeypatch.setattr(upgrade, "update_available", lambda current, target: True)
        monkeypatch.setattr(forward, "_target", self._target)
        monkeypatch.setattr(upgrade, "build_plan", self._plan)
        monkeypatch.setattr(forward, "_apply", self._apply)
        monkeypatch.setattr(forward, "_validate", self._validate)
        monkeypatch.setattr(forward, "_rollback", self._rollback)
        self.state, self.findings, self.projects = state, list(findings), list(projects)
        self.ok, self.rollback_answer = validate, rollback

    def _target(self, ref):
        self.calls.append("target")
        return CURRENT, TARGET

    def _plan(self, *args, **kwargs):
        self.calls.append("plan")
        return {"action_digest": "sha256:" + "a" * 64, "findings": self.findings}

    def _apply(self, plan_path):
        self.calls.append("apply")
        assert plan_path.is_file() and plan_path.stat().st_mode & 0o777 == 0o600
        journal = paths.dk_home() / "upgrades" / RUN / "run.json"
        journal.parent.mkdir(parents=True, exist_ok=True)
        journal.write_text(json.dumps({"schema": "dk.upgrade.run.v1", "state": self.state,
                                       "runtime_status": "verified", "projects": self.projects}))
        return subprocess.CompletedProcess([], 0, "Upgrade complete\n", "")

    def _validate(self):
        self.calls.append("validate")
        return self.ok

    def _rollback(self, run_id):
        self.calls.append("rollback")
        return self.rollback_answer


# ----------------------------------------------------------------------------- the once-a-day gate

def test_a_check_happens_once_a_day(home):
    assert forward.decision(None)["status"] == "due"  # nothing has ever been checked
    stamp()
    assert forward.decision(None)["status"] == "wait"
    stamp(checked_at=ago(hours=25))
    assert forward.decision(None)["status"] == "due"


def test_a_stamp_of_another_shape_is_no_stamp(home):
    forward.stamp_path().write_text('{"schema": "something.else.v1"}')
    assert forward.decision(None)["status"] == "due"


def test_the_next_check_is_a_day_after_the_last_one(home):
    checked = _iso(datetime.now(timezone.utc) - timedelta(hours=1))
    stamp(checked_at=checked)
    entry = forward.decision(None)
    assert entry["status"] == "wait"
    assert entry["next_check"] == _iso(datetime.fromisoformat(checked) + timedelta(days=1))
    assert forward.status_line(entry).startswith(f"auto-forward: on; next check at {entry['next_check']}")


# ----------------------------------------------------------------------------- the two opt-outs

def test_the_machine_opts_out_with_upgrade_auto(home, monkeypatch):
    (home / "config.toml").write_text("[upgrade]\nauto = false\n")
    entry = forward.decision(None)
    assert entry["status"] == "off" and entry["auto_layer"] == "machine"
    assert forward.status_line(entry) == "auto-forward: off (upgrade.auto = false, set in the machine layer)"
    monkeypatch.setattr(forward, "_target", lambda ref: pytest.fail("an opted-out machine never checks"))
    assert forward.run() == 0
    assert not forward.stamp_path().exists()  # nothing ran, so nothing is gated


def test_the_repo_opts_out_with_dkify_hold(project, monkeypatch):
    (project / ".dk" / "config.toml").write_text('[dkify]\nhold = "stays on 3.10.0 until the v3 cutover"\n')
    monkeypatch.chdir(project)
    entry = forward.decision(project)
    assert entry["status"] == "held" and entry["hold_layer"] == "project"
    assert forward.status_line(entry) == (
        "auto-forward: held (project dkify.hold = 'stays on 3.10.0 until the v3 cutover')")
    monkeypatch.setattr(forward, "_target", lambda ref: pytest.fail("a held repo never checks"))
    assert forward.run() == 0


def test_a_value_of_the_wrong_type_is_refused_by_name(home, project, monkeypatch):
    (home / "config.toml").write_text('[upgrade]\nauto = "false"\n')
    monkeypatch.chdir(project)
    entry = forward.decision(project)
    assert entry["status"] == "refused" and "upgrade.auto" in entry["reason"]
    assert forward.run() == 2


# ----------------------------------------------------------------------------- a row in the way

@pytest.mark.parametrize("name, document, named", [
    ("T006.json", {"task": "T006", "feature": "850-escalations-28oct", "run_id": "r1"}, "T006 in repo"),
    ("T007.verifying", {"pid": 1, "started": 1.0}, "T007 in repo"),
])
def test_a_row_open_in_this_checkout_defers_the_check(project, name, document, named):
    current = project / ".dk" / "runs" / "current"
    current.mkdir(parents=True)
    (current / name).write_text(json.dumps(document))
    entry = forward.decision(project)
    assert entry["status"] == "open"
    assert forward.status_line(entry).count(f"deferred while open: {named}") == 1


def test_a_swarm_run_that_is_not_merged_defers_the_check(project):
    manifest = project / ".dk" / "runs" / "20260101T000000-abcd" / "swarm.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"schema": "dk.swarm-run.v1", "status": "running"}))
    entry = forward.decision(project)
    assert entry["status"] == "open"
    assert "swarm run 20260101T000000-abcd in repo" in forward.status_line(entry)


def test_a_merged_swarm_run_is_not_work_in_the_way(project):
    manifest = project / ".dk" / "runs" / "20260101T000000-abcd" / "swarm.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"schema": "dk.swarm-run.v1", "status": "merged"}))
    assert forward.decision(project)["status"] == "due"


def test_an_open_row_stops_the_check_before_it_starts(project, monkeypatch):
    (project / ".dk" / "runs" / "current").mkdir(parents=True)
    (project / ".dk" / "runs" / "current" / "T006.json").write_text(json.dumps({"task": "T006", "feature": "f"}))
    monkeypatch.chdir(project)
    monkeypatch.setattr(forward, "_target", lambda ref: pytest.fail("an open row stops the check"))
    assert forward.run() == 0
    assert not forward.stamp_path().exists()


# ----------------------------------------------------------------------------- one build, one record

def test_a_build_is_applied_and_recorded_once(project, monkeypatch, capsys):
    monkeypatch.chdir(project)
    stub = Stub(monkeypatch)
    assert forward.run() == 0
    assert stub.calls == ["target", "plan", "apply", "validate"]
    applied = forward.read_stamp()["applied"]
    assert applied["version"] == "3.10.2" and applied["commit"] == "b" * 40 and applied["run_id"] == RUN
    line = capsys.readouterr().out
    assert "auto-forward: applied 3.10.2 (bbbbbbb)" in line and "next check at " in line
    assert forward.run() == 0  # the stamp is the gate: no second check today
    assert stub.calls == ["target", "plan", "apply", "validate"]


def test_a_check_that_fails_is_not_retried_the_same_day(project, monkeypatch, capsys):
    monkeypatch.chdir(project)

    def unavailable(ref):
        raise upgrade.DiscoveryError("Trusted source unavailable; check GitHub access and the requested ref")

    monkeypatch.setattr(forward, "_target", unavailable)
    assert forward.run() == 1
    assert "auto-forward: the check failed" in capsys.readouterr().out
    entry = forward.decision(project)
    assert entry["status"] == "wait" and "Trusted source unavailable" in entry["last_error"]["reason"]
    monkeypatch.setattr(forward, "_target", lambda ref: pytest.fail("a failed check waits a day"))
    assert forward.run() == 0


def test_a_plan_with_an_error_finding_applies_nothing(project, monkeypatch, capsys):
    monkeypatch.chdir(project)
    stub = Stub(monkeypatch, findings=[{"code": "upgrade.active-work", "severity": "error",
                                        "what": "Active or unknown work blocks shared activation"}])
    assert forward.run() == 1
    assert "apply" not in stub.calls
    assert "upgrade.active-work" in forward.read_stamp()["last_error"]["reason"]
    assert "the plan is blocked" in capsys.readouterr().out


def test_an_upgrade_the_controller_reports_as_failed_is_rolled_back(project, monkeypatch, capsys):
    monkeypatch.chdir(project)
    stub = Stub(monkeypatch, state="partial", projects=[{"root": str(project), "status": "failed"}])
    assert forward.run() == 1
    assert stub.calls[-2:] == ["validate", "rollback"] or stub.calls[-1] == "rollback"
    assert "the upgrade did not complete" in forward.read_stamp()["rolled_back"]["reason"]
    assert "auto-forward: rolled back" in capsys.readouterr().out


# ----------------------------------------------------------------------------- a bad build rolls back

def test_a_failed_doctor_rolls_the_build_back(project, monkeypatch, capsys):
    monkeypatch.chdir(project)
    stub = Stub(monkeypatch, validate=(False, "doctor: 2 error(s)"))
    assert forward.run() == 1
    assert stub.calls == ["target", "plan", "apply", "validate", "rollback"]
    recorded = forward.read_stamp()
    assert recorded["rolled_back"]["reason"] == "doctor: 2 error(s)"
    assert recorded["rolled_back"]["version"] == "3.10.2" and "applied" not in recorded
    line = capsys.readouterr().out
    assert "auto-forward: rolled back 3.10.2 (bbbbbbb) — doctor: 2 error(s)" in line
    entry = forward.decision(project)
    assert entry["status"] == "wait"  # the day is spent: no second attempt today
    assert "rolled back 3.10.2" in forward.status_line(entry)


def test_a_roll_back_that_fails_names_the_recovery_command(project, monkeypatch, capsys):
    monkeypatch.chdir(project)
    Stub(monkeypatch, validate=(False, "doctor: 1 error(s)"), rollback=(False, "the recovery command exited 2"))
    assert forward.run() == 1
    line = capsys.readouterr().out
    assert "auto-forward: roll back failed" in line and "recovery-command.txt" in line
    assert "the recovery command exited 2" in forward.read_stamp()["last_error"]["reason"]
    assert "rolled_back" not in forward.read_stamp()


def test_the_installed_build_must_run_and_its_doctor_must_report_no_error(monkeypatch):
    answers = {("--version",): (0, "dkify 3.10.2\n"),
               ("--json", "doctor"): (1, '{"event": "result", "findings": 3, "errors": 0}\n')}

    def run(argv, **kwargs):
        code, out = answers.get(tuple(argv[1:]), (1, "boom"))
        return subprocess.CompletedProcess(argv, code, out, "")

    monkeypatch.setattr(forward, "_binary", lambda: ["/dkify/bin/dkify"])
    monkeypatch.setattr(forward.subprocess, "run", run)
    assert forward._validate() == (True, "")  # three findings, none an error: no rollback

    answers[("--json", "doctor")] = (1, '{"event": "result", "findings": 2, "errors": 2}\n')
    assert forward._validate() == (False, "doctor: 2 error(s)")

    answers[("--version",)] = (1, "")
    assert forward._validate() == (False, "the installed build's --version exited 1")


def test_the_doctor_probe_runs_where_no_project_can_be_blamed(home, monkeypatch):
    """A repo that was already red must not roll back a good build: the machine-scope doctor is the build's."""
    seen = []

    def run(argv, **kwargs):
        seen.append((list(argv), kwargs.get("cwd")))
        answer = "dkify 3.10.2\n" if "--version" in argv else '{"event": "result", "errors": 0}\n'
        return subprocess.CompletedProcess(argv, 0, answer, "")

    monkeypatch.setattr(forward, "_binary", lambda: ["/dkify/bin/dkify"])
    monkeypatch.setattr(forward.subprocess, "run", run)
    assert forward._validate() == (True, "")
    assert seen[1][1] == home and home == paths.dk_home()


def test_the_rollback_is_the_runs_own_recovery_command(home, monkeypatch):
    (home / "upgrades" / RUN).mkdir(parents=True)
    (home / "upgrades" / RUN / "recovery-command.txt").write_text(
        "DKIFY_HOME=/x /old/python -B -c controller rollback\n")
    seen = []

    def run(argv, **kwargs):
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(forward.subprocess, "run", run)
    assert forward._rollback(RUN) == (True, "")
    assert seen[0][1:] == ["-c", "DKIFY_HOME=/x /old/python -B -c controller rollback"]


def test_a_run_without_its_recovery_command_rolls_back_through_the_cli(home, monkeypatch):
    seen = []

    def run(argv, **kwargs):
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(forward, "_binary", lambda: ["/dkify/bin/dkify"])
    monkeypatch.setattr(forward.subprocess, "run", run)
    assert forward._rollback(RUN) == (True, "")
    assert seen[0] == ["/dkify/bin/dkify", "upgrade", "--rollback", RUN, "--yes"]


# ----------------------------------------------------------------------------- the stamp itself

def test_the_stamp_lives_under_the_dkify_home(home):
    stash = {"schema": forward.SCHEMA, "checked_at": ago()}
    forward.write_stamp(stash)
    assert forward.stamp_path() == Path(paths.dk_home()) / "auto-forward.json"
    assert json.loads(forward.stamp_path().read_text())["checked_at"] == stash["checked_at"]


def test_status_reads_the_policy_and_changes_nothing(project, monkeypatch, capsys):
    monkeypatch.chdir(project)
    before = sorted(path.relative_to(project) for path in project.rglob("*"))
    assert forward.status() == 0
    assert capsys.readouterr().out.startswith("auto-forward: on; ")
    assert sorted(path.relative_to(project) for path in project.rglob("*")) == before


# ----------------------------------------------------------------------------- the session-start trigger

@pytest.fixture
def spawned(monkeypatch):
    """The hook's one spawn, stubbed: it records the argv, the descriptor and the log, and keeps a duplicate of
    the descriptor so the lock stays held exactly as a live child holds it."""
    calls, held = [], []

    def spawn(argv, descriptor, log):
        calls.append({"argv": list(argv), "descriptor": descriptor, "log": log})
        held.append(os.dup(descriptor))

    monkeypatch.setattr(hooks, "_spawn", spawn)
    yield calls, held
    for descriptor in held:
        os.close(descriptor)


def session_start(project: Path) -> dict:
    return {"cwd": str(project), "session_id": "s", "hook_event_name": "SessionStart"}


def test_a_session_start_spawns_the_check_once_when_due(project, spawned):
    calls, _ = spawned
    assert hooks.brief(project, session_start(project)) == 0
    assert len(calls) == 1
    assert calls[0]["argv"][-2:] == ["upgrade", "--auto"]
    assert calls[0]["log"] == paths.dk_home() / "auto-forward.log"


def test_the_session_start_loads_no_upgrade_machinery(project, spawned):
    """What the hook may pay is a stamp read, two config keys and three globs. Importing the upgrade, the
    scaffold or taskrun here would be ~24 ms on every session start, so none of them may be new."""
    before = set(sys.modules)
    hooks.auto_forward(project)
    loaded = {name for name in sys.modules if name not in before}
    assert not {name for name in loaded
                if name.startswith(("dkify.upgrade", "dkify.scaffold", "dkify.taskrun"))}, sorted(loaded)


def test_two_sessions_start_one_check(project, spawned):
    calls, _ = spawned
    assert hooks.brief(project, session_start(project)) == 0
    assert hooks.brief(project, session_start(project)) == 0  # the first child still holds the lock
    assert len(calls) == 1


def test_a_check_already_run_today_spawns_nothing(project, spawned):
    calls, _ = spawned
    stamp()
    assert hooks.brief(project, session_start(project)) == 0
    assert calls == []


@pytest.mark.parametrize("setup", ["open row", "running verify", "machine opt-out", "repo hold"])
def test_a_session_start_spawns_nothing_that_could_only_refuse(project, home, spawned, setup):
    calls, _ = spawned
    current = project / ".dk" / "runs" / "current"
    if setup == "open row":
        current.mkdir(parents=True)
        (current / "T006.json").write_text(json.dumps({"task": "T006", "feature": "850-escalations-28oct"}))
    elif setup == "running verify":
        current.mkdir(parents=True)
        (current / "T006.verifying").write_text("{}")
    elif setup == "machine opt-out":
        (home / "config.toml").write_text("[upgrade]\nauto = false\n")
    else:
        (project / ".dk" / "config.toml").write_text('[dkify]\nhold = "stays on 3.10.0"\n')
    assert hooks.brief(project, session_start(project)) == 0
    assert calls == []


def test_the_session_start_says_and_returns_the_same_thing_whatever_it_spawns(project, spawned, capsys):
    calls, _ = spawned
    stamp()
    assert hooks.brief(project, session_start(project)) == 0
    quiet = capsys.readouterr()
    forward.stamp_path().unlink()
    assert hooks.brief(project, session_start(project)) == 0
    loud = capsys.readouterr()
    assert len(calls) == 1
    assert (loud.out, loud.err) == (quiet.out, quiet.err) and "hookSpecificOutput" in loud.out


def test_a_child_that_cannot_start_is_silent(project, monkeypatch, capsys):
    def spawn(*args):
        raise OSError("no such file or directory")

    monkeypatch.setattr(hooks, "_spawn", spawn)
    assert hooks.brief(project, session_start(project)) == 0
    said = capsys.readouterr()
    assert said.err == "" and "hookSpecificOutput" in said.out


def test_a_config_nobody_can_read_is_silent(project, capsys):
    (project / ".dk" / "config.toml").write_text('[upgrade]\nauto = "false"\n')
    assert hooks.brief(project, session_start(project)) == 0
    said = capsys.readouterr()
    assert said.err == "" and "hookSpecificOutput" in said.out


def test_the_spawn_is_one_detached_process(home, monkeypatch):
    seen = {}
    monkeypatch.setattr(subprocess, "Popen", lambda argv, **kwargs: seen.update(argv=list(argv), **kwargs))
    log = home / "auto-forward.log"
    descriptor = os.open(home / "auto-forward.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        hooks._spawn(["/dkify/bin/dkify", "upgrade", "--auto"], descriptor, log)
    finally:
        os.close(descriptor)
    assert seen["argv"] == ["/dkify/bin/dkify", "upgrade", "--auto"]
    assert seen["stdin"] is subprocess.DEVNULL and seen["start_new_session"] is True
    assert seen["pass_fds"] == (descriptor,) and seen["stdout"] is seen["stderr"]
    assert log.exists()


def test_the_lock_admits_one_session_at_a_time(home):
    with forward.spawn_lock() as first:
        assert first is not None
        with forward.spawn_lock() as second:
            assert second is None  # a second session starts nothing while the first check runs
    with forward.spawn_lock() as third:
        assert third is not None  # the lock is the child's, so it ends when the check does
