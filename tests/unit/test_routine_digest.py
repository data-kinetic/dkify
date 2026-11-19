"""dk#722: dk-routine-digest turns the day's routine records into one message and sends only on known channels."""

from __future__ import annotations

import json

from _entries import env, project  # noqa: F401
from dkify import cli, routine, routine_digest as digest


def recorded(project, name, *, actions=(), findings=(), state="finished", dry_run=False, started=None):
    run = routine.begin(project, name, dry_run=dry_run, repo="o/r")
    for kind, outcome in actions:
        routine.append_action(run, kind, "1", "c", outcome, "" if outcome == "done" else "gh-failed")
    for cause, klass in findings:
        routine.append_finding(run, cause, klass, f"title {cause}", "s", cause)
    if started:
        run.started = started
    if state == "abandoned":
        return routine.close(project, run, "abandoned", "it stopped")
    return routine.close(project, run, "finished")


def test_no_records_is_one_line(project):
    _, text, unknown = digest.run_digest(project)
    assert text.endswith("no routine ran.") and unknown == []


def test_the_days_records_are_one_message_with_what_needs_a_person(project):
    recorded(project, "triage", actions=[("issue.create", "done")], findings=[("ci-red-x", "bug")])
    recorded(project, "prs", actions=[("pr.arm", "failed")], findings=[("source-unavailable-rules", "unknown")])
    recorded(project, "sweep", state="abandoned")
    recorded(project, "triage", dry_run=True, findings=[("dry-only", "bug")])
    recorded(project, "ci", findings=[("old-cause", "bug")], started="2020-01-01T00:00:00Z")
    _, text, _ = digest.run_digest(project)
    assert "- triage: 1 run(s); did 1 issue.create; found ci-red-x." in text
    assert "dry-only" not in text and "old-cause" not in text and "- ci:" not in text
    assert "prs: pr.arm 1 failed (gh-failed)" in text
    assert "prs: title source-unavailable-rules" in text
    assert "it stopped" in text


def test_the_digest_leaves_its_own_records_out(project):
    digest.run_digest(project)
    _, text, _ = digest.run_digest(project)
    assert text.endswith("no routine ran.")


def test_an_unknown_channel_is_refused_and_exits_1(project, capsys):
    cfg = project / ".dk" / "config.toml"
    cfg.write_text(cfg.read_text() + '\n[notify]\nchannels = ["stdout", "slack"]\n')
    run, _, unknown = digest.run_digest(project)
    assert unknown == ["slack"]
    assert {s["name"]: s["detail"] for s in run.sources if s["name"].startswith("notify:")} == \
        {"notify:stdout": "sent", "notify:slack": "unknown-channel"}
    assert cli.main(["routine", "digest"]) == 1


def test_the_cli_prints_the_message(project, capsys):
    assert cli.main(["--json", "routine", "digest"]) == 0
    last = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert last["routine"] == "digest" and last["message"].endswith("no routine ran.")
    assert last["tier"] == "read" and last["actions"] == []
