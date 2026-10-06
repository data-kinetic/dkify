"""dkify#552: dkify records its own incidents on this machine (crashes, hook errors, slow hooks,
friction), and they can be listed, marked fixed against the dkify checkout, and seen by doctor."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from _entries import env, git, project  # noqa: F401
from dkify import cli, feedback, hooks, tasks_cli


def boom(_args):
    raise RuntimeError("token=sk-live-abcdefghijklmnopqrstuvwx at " + str(Path.home() / "secret" / "x"))


def test_a_crash_exits_70_says_it_is_dkify_and_is_recorded(env, monkeypatch, capsys):
    monkeypatch.setattr(tasks_cli, "cmd_tasks", boom)
    assert cli.main(["tasks"]) == 70
    err = capsys.readouterr().err
    assert "Traceback" in err and "bug in dkify" in err
    [rec] = feedback.incidents()
    assert rec["schema"] == "dk.dkify-incident.v1" and rec["kind"] == "exception" and rec["command"] == "tasks"
    assert rec["exc_type"] == "RuntimeError" and rec["frame"].startswith("dkify/")
    stored = json.dumps(rec) + (feedback.store() / "occurrences.jsonl").read_text()
    assert "sk-live-" not in stored and str(Path.home()) not in stored  # redacted, home made ~


def test_the_same_bug_is_one_incident_across_patch_versions(env, monkeypatch):
    monkeypatch.setattr(tasks_cli, "cmd_tasks", boom)
    cli.main(["tasks"])
    monkeypatch.setattr(feedback, "__version__", "3.6.99")
    cli.main(["tasks"])
    [rec] = feedback.incidents()
    assert rec["count"] == 2 and rec["version"] == "3.6.99"
    assert len((feedback.store() / "occurrences.jsonl").read_text().splitlines()) == 2


def test_capture_off_records_nothing(env, monkeypatch):
    home = Path(__import__("os").environ["DKIFY_HOME"])
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.toml").write_text("[feedback]\ncapture = false\n")
    monkeypatch.setattr(tasks_cli, "cmd_tasks", boom)
    assert cli.main(["tasks"]) == 70  # still a bug, still exits 70
    assert feedback.incidents() == []


def test_a_broken_hook_fails_open_and_is_recorded(project, monkeypatch, capsys):
    def broken(root, payload):
        raise KeyError("missing")

    monkeypatch.setitem(hooks.HANDLERS, "brief", broken)
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(json.dumps({"cwd": str(project)})))
    assert hooks.run("brief", "codex") == 1  # exit 1: the agent goes on, the hook says it failed
    [rec] = feedback.incidents()
    assert rec["kind"] == "hook_error" and rec["command"] == "hook brief" and rec["projects"] == [project.name]


def test_a_hook_over_budget_is_recorded(project, monkeypatch):
    monkeypatch.setattr(hooks, "HOOK_BUDGET_MS", -1)
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(json.dumps({"cwd": str(project)})))
    hooks.run("brief")
    [rec] = feedback.incidents()
    assert rec["kind"] == "hook_slow" and rec["command"] == "hook brief"


def test_add_list_show_wontfix(env, capsys):
    assert cli.main(["feedback", "add", "plan-gate", "blocked", "a", "README", "edit"]) == 0
    fp = feedback.incidents()[0]["fp"]
    assert feedback.incidents()[0]["summary"] == "plan-gate blocked a README edit"  # every word kept
    capsys.readouterr()
    assert cli.main(["feedback", "list"]) == 0 and fp in capsys.readouterr().out
    assert cli.main(["feedback", "show", fp[:6]]) == 0 and '"friction"' in capsys.readouterr().out
    assert cli.main(["feedback", "wontfix", fp]) == 0
    capsys.readouterr()
    cli.main(["feedback", "list"])
    assert fp not in capsys.readouterr().out
    assert cli.main(["feedback", "show", "nope"]) == 2


def test_fix_checks_the_commit_in_the_source_checkout(env, tmp_path, monkeypatch):
    source = tmp_path / "dkify-src"
    source.mkdir()
    git(source, "init", "-q")
    git(source, "commit", "-q", "--allow-empty", "-m", "the fix")
    sha = git(source, "rev-parse", "HEAD").strip()
    home = Path(__import__("os").environ["DKIFY_HOME"])
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.toml").write_text(f'[feedback]\nsource = "{source}"\n')
    cli.main(["feedback", "add", "something", "broke"])
    fp = feedback.incidents()[0]["fp"]
    assert cli.main(["feedback", "fix", fp, "--sha", "0" * 40]) == 2  # not a commit there
    assert cli.main(["feedback", "fix", fp, "--sha", sha]) == 0
    assert feedback.incidents()[0]["status"] == "fixed" and feedback.incidents()[0]["fixed_in"] == sha
    monkeypatch.setattr(feedback, "build_sha", lambda: None)
    assert not any("open dkify incident" in f[1] for f in feedback.doctor_findings())


def test_doctor_counts_open_incidents(env):
    assert feedback.doctor_findings() == []
    feedback.record("friction", "", message="something odd")
    [(level, what, fix)] = feedback.doctor_findings()
    assert "1 open dkify incident" in what and "feedback list" in fix


def test_recording_never_raises(env, monkeypatch):
    monkeypatch.setattr(feedback, "store", lambda: Path("/dev/null/cannot"))
    assert feedback.record("friction", "", message="x") is None
