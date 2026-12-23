"""dk#719: the routine contract: one dk.routine-run.v1 record per run, single flight, tiers, dry runs, the marker."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from _entries import env, project  # noqa: F401
from dkify import cli, config, routine, usage

SCHEMA = json.loads((Path(__file__).resolve().parents[2] / "schemas" / "dk.routine-run.v1.json").read_text())


def test_the_record_validates_and_lives_outside_version_control(project):
    run = routine.begin(project, "triage", repo="o/r")
    routine.record_source(project, "triage", "issues", "ok", "42 read")
    routine.record_action(project, "triage", "issue.create", "#7", "a-cause")
    routine.record_finding(project, "triage", "a-cause", "bug", "A thing broke", "issues", "evidence")
    done = routine.finish(project, "triage")
    assert done.state == "finished" and done.ended and done.run_id == run.run_id
    path = routine.store(project) / "triage" / f"{run.run_id}.json"
    doc = json.loads(path.read_text())
    assert usage.problems(doc, SCHEMA) == []
    assert path.is_relative_to(project / ".dk" / "runs")  # gitignored: never a commit to main


def test_a_second_begin_while_a_run_is_open_is_refused(project):
    first = routine.begin(project, "triage", repo="o/r")
    with pytest.raises(routine.RoutineError, match=first.run_id):
        routine.begin(project, "triage", repo="o/r")
    routine.finish(project, "triage")
    assert routine.begin(project, "triage", repo="o/r").run_id != first.run_id


def test_single_flight_is_per_routine(project):
    config.set_value(project / ".dk" / "config.toml", "routines.tiers.prs", "pr")
    routine.begin(project, "triage", repo="o/r")
    assert routine.begin(project, "prs", repo="o/r").tier == "pr"


def test_abandon_frees_a_dead_run_and_needs_a_reason(project):
    run = routine.begin(project, "triage", repo="o/r")
    with pytest.raises(routine.RoutineError):
        routine.abandon(project, "triage", " ")
    gone = routine.abandon(project, "triage", "the runner was killed")
    assert gone.state == "abandoned" and gone.abandon_reason == "the runner was killed" and gone.run_id == run.run_id
    routine.begin(project, "triage", repo="o/r")


@pytest.mark.parametrize("tier,allowed,refused", [
    ("read", [], ["issue.create"]),
    ("file", ["issue.create", "issue.comment", "issue.reopen", "issue.update"], ["pr.open", "ref.delete"]),
    ("pr", ["issue.comment", "branch.push", "pr.open", "pr.arm"], ["ref.delete", "worktree.prune"]),
    ("sweep", ["issue.create", "ref.delete", "worktree.prune"], ["pr.open", "branch.push"]),
])
def test_an_action_above_the_tier_is_refused_and_recorded(project, tier, allowed, refused):
    config.set_value(project / ".dk" / "config.toml", "routines.tiers.crew", tier)
    routine.begin(project, "crew", repo="o/r")
    for kind in allowed:
        assert routine.record_action(project, "crew", kind, "x", "c")["outcome"] == "done"
    for kind in [*refused, "made.up"]:  # an unknown kind is above every tier
        action = routine.record_action(project, "crew", kind, "x", "c")
        assert action["outcome"] == "refused" and action["reason"] == "tier"
    assert len(routine.latest(project, "crew").actions) == len(allowed) + len(refused) + 1


def test_a_tier_above_the_ceiling_cannot_begin_and_an_unknown_routine_is_refused(project):
    with pytest.raises(routine.RoutineError, match="ceiling"):
        routine.begin(project, "triage", "pr", repo="o/r")
    with pytest.raises(routine.RoutineError, match="no tier"):
        routine.begin(project, "mystery", repo="o/r")
    assert routine.begin(project, "triage", "read", repo="o/r").tier == "read"


def test_a_dry_run_is_kept_apart_and_never_read_by_a_real_run(project):
    dry = routine.begin(project, "triage", dry_run=True, repo="o/r")
    assert routine.record_action(project, "triage", "issue.create", "x", "c", dry_run=True)["outcome"] == "would"
    routine.begin(project, "triage", dry_run=True, repo="o/r")  # no single flight for dry runs
    real = routine.begin(project, "triage", repo="o/r")  # a dry run never holds the real flight
    assert routine.latest(project, "triage").run_id == real.run_id
    assert routine.open_run(project, "triage").run_id == real.run_id
    assert all(p.parent.name == "dry-run" for p in routine.store(project).rglob("*.json") if dry.run_id in p.name)
    routine.finish(project, "triage", dry_run=True)
    assert routine.open_run(project, "triage").run_id == real.run_id  # finishing the dry run left the real one open


def test_the_marker_round_trips_and_refuses_bad_keys():
    text = "body\n" + routine.marker("triage", "ci-red-replay") + "\n" + routine.marker("security", "x.y_z")
    assert routine.markers_in(text) == [("triage", "ci-red-replay"), ("security", "x.y_z")]
    for name, cause in (("Triage", "x"), ("triage", "Has Space"), ("triage", "")):
        with pytest.raises(routine.RoutineError):
            routine.marker(name, cause)
    assert routine.cause_key("CI: Red on `main`!") == "ci-red-on-main"


def test_secrets_never_reach_the_record(project):
    routine.begin(project, "triage", repo="o/r")
    routine.record_source(project, "triage", "gh", "unavailable", "token=ghp_" + "a" * 36)
    routine.record_finding(project, "triage", "c", "unknown", "key sk-ant-" + "b" * 30, "gh", "x")
    text = next((routine.store(project) / "triage").glob("*.json")).read_text()
    assert "ghp_" not in text and "sk-ant-" not in text and "[REDACTED]" in text


def test_config_defaults_are_off_and_explained():
    cfg = config.load(None)[0]
    assert config.get(cfg, "routines.enabled") == [] and config.get(cfg, "notify.channels") == []
    assert config.get(cfg, "routines.store") == ".dk/runs/routines"
    for key in ("routines.enabled", "routines.store", "notify.channels"):
        assert config.explain(key)[0]


#: Routines with no built-in runner (`dkify routine <name>` is not one of RUNNERS): the skill drives the contract
#: itself, so each ships one command body and its ceiling is what `begin` starts it at.
SKILL_ONLY = {"factory": "file", "system": "pr", "reliability": "file"}


def test_every_skill_only_routine_has_a_body_and_a_ceiling(project):
    commands = Path(__file__).resolve().parents[2] / "src" / "dkify" / "share" / "commands"
    for name, tier in SKILL_ONLY.items():
        assert routine.CEILINGS[name] == tier and name not in routine.RUNNERS
        assert routine.ceiling(project, name) == tier
        body = (commands / f"dk-routine-{name}.md").read_text()
        assert f"routine begin {name}" in body and f"<!-- dk-routine:{name}:" in body


def test_a_skill_only_routine_runs_through_the_contract(project):
    routine.begin(project, "reliability", repo="o/r")
    routine.record_source(project, "reliability", "attempts", "ok", "12 read")
    routine.record_finding(project, "reliability", "revert-abc123", "bug", "a merge was reverted", "attempts",
                           "sha abc123")
    done = routine.finish(project, "reliability")
    assert done.state == "finished" and done.tier == "file"
    assert routine.markers_in(routine.marker("reliability", "revert-abc123")) == [("reliability", "revert-abc123")]


def test_the_cli_begins_refuses_and_shows(project, capsys):
    assert cli.main(["routine", "begin", "triage"]) == 0
    assert cli.main(["routine", "begin", "triage"]) == 1
    assert cli.main(["routine", "action", "triage", "pr.open", "--target", "1", "--cause", "c"]) == 1
    assert cli.main(["routine", "finish", "triage"]) == 0
    capsys.readouterr()
    assert cli.main(["--json", "routine", "show", "triage"]) == 0
    doc = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert doc["state"] == "finished" and doc["actions"][0]["outcome"] == "refused"
    assert cli.main(["routine", "marker", "triage", "a-b"]) == 0


def test_a_stale_flight_is_replaced_only_under_its_claim(project):

    first = routine.begin(project, "triage", repo="o/r")
    routine.close(project, first, "finished")
    d = routine.store(project) / "triage"
    (d / "flight.lock").write_text("")  # another process is mid-claim
    with pytest.raises(routine.RoutineError, match="being started by another process"):
        routine.begin(project, "triage", repo="o/r")
    (d / "flight.lock").unlink()
    second = routine.begin(project, "triage", repo="o/r")
    assert (d / "flight").read_text().strip() == second.run_id and not (d / "flight.lock").exists()


def test_latest_breaks_a_same_second_tie_by_the_flight_pointer(project):
    d = routine.store(project) / "triage"
    first = routine.begin(project, "triage", repo="o/r")
    routine.close(project, first, "finished")
    second = routine.begin(project, "triage", repo="o/r")
    stamp = first.run_id[:16]
    for run, suffix in ((first, "ffffff"), (second, "000000")):  # the older run sorts last by suffix
        old = d / f"{run.run_id}.json"
        run.run_id = f"{stamp}-{suffix}"
        old.rename(d / f"{run.run_id}.json")
        routine.save(project, run)
    (d / "flight").write_text(second.run_id + "\n")
    assert routine.latest(project, "triage").run_id == second.run_id


def test_begin_actions_and_close_are_events(project, monkeypatch):
    seen = []
    monkeypatch.setattr(routine.emit, "event", lambda event, /, *a, **k: seen.append(event))
    run = routine.begin(project, "triage", repo="o/r")
    routine.append_action(run, "issue.create", "new", "c")
    routine.close(project, run, "finished")
    assert seen == ["routine.begin", "routine.action", "routine.close"]
