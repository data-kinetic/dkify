"""#560: a harness's schedule: block renders, with its other renders, to systemd timers and CronJobs.
The cron conversion cases are dk-harnesses' deploy/tests/test_render_schedules.py table, so the two agree."""

from __future__ import annotations

import pytest

from _entries import env, git, harness_files, project, write_tree  # noqa: F401
from dkify import config, scaffold, schedules


@pytest.mark.parametrize(("cron", "calendar"), [
    ("0 0 1 * *", "*-*-01 00:00:00 UTC"),
    ("0 0 */2 * *", "*-*-01/2 00:00:00 UTC"),
    ("10-50/20 * * * *", "*-*-* *:10,30,50:00 UTC"),
    ("5/15 * * * *", "*-*-* *:05,20,35,50:00 UTC"),
    ("0,30 */6 * * 0", "Sun *-*-* 00/6:00,30:00 UTC"),
    ("15 3 * * 7", "Sun *-*-* 03:15:00 UTC"),
    ("0 12 * * 0-6", "*-*-* 12:00:00 UTC"),
    ("0 12 * * 1-7", "*-*-* 12:00:00 UTC"),
    ("0 0 ? * sat,sun", "Sat..Sun *-*-* 00:00:00 UTC"),
    ("0 8 * jan-mar mon,wed,fri", "Mon,Wed,Fri *-01,02,03-* 08:00:00 UTC"),
    ("*/20 9-11 * * 1-5", "Mon..Fri *-*-* 09,10,11:00/20:00 UTC"),
])
def test_cron_converts_to_the_equivalent_on_calendar(cron, calendar):
    assert schedules.on_calendar(cron, "UTC") == calendar


@pytest.mark.parametrize(("cron", "reason"), [
    ("0 0 1 * 1", "restricts both the day of month and the day of week"), ("60 * * * *", "not a valid minute"),
    ("0 24 * * *", "not a valid hour"), ("0 0 * foo *", "not a valid month"), ("5-1 * * * *", "empty range"),
    ("*/0 * * * *", "zero step"), ("* * * *", "expected 5 fields"),
])
def test_a_cron_line_with_no_exact_equivalent_is_refused(cron, reason):
    with pytest.raises(schedules.ScheduleError, match=reason):
        schedules.on_calendar(cron, "UTC")


SCHEDULE = """extensions:
  dk:
    schedule:
      - {id: ops-sync, verb: dk-ops-sync, cron: "5 * * * *", timeout: 20m}
      - {id: ops-digest, verb: dk-ops-digest, cron: "30 7 * * 1-5", timezone: America/New_York}
"""


def app_harness(project, schedule=SCHEDULE):
    files = harness_files("ops")
    files["harness.yaml"] += schedule
    write_tree(project / "harness" / "ops", files)


def configure(project, **values):
    for key, value in values.items():
        config.set_value(project / ".dk" / "config.toml", f"schedule.{key}", value)


def test_no_targets_renders_nothing(project):
    app_harness(project)
    assert scaffold.sync(project) == 0
    assert not (project / "deploy").exists()


def test_sync_renders_timers_services_target_and_cronjobs(project):
    app_harness(project)
    configure(project, targets=["systemd", "cronjob"], verb_args=["--enqueue"], secret="dk-harnesses",
              exec_prefix="doppler run -- docker compose run --rm dk-worker", working_directory="/opt/x",
              environment=["DOPPLER_CONFIG=stg"])
    assert scaffold.sync(project) == 0
    units = project / "deploy" / "systemd"
    timer = (units / "dk-schedule-ops-digest.timer").read_text()
    assert "OnCalendar=Mon..Fri *-*-* 07:30:00 America/New_York" in timer and "Persistent=true" in timer
    assert "PartOf=dk-schedules.target" in timer
    service = (units / "dk-schedule-ops-sync.service").read_text()
    assert "ExecStart=doppler run -- docker compose run --rm dk-worker dk-ops sync --enqueue" in service
    assert "WorkingDirectory=/opt/x" in service and "Environment=DOPPLER_CONFIG=stg" in service
    target = (units / "dk-schedules.target").read_text()
    assert "Wants=dk-schedule-ops-digest.timer" in target and "Wants=dk-schedule-ops-sync.timer" in target
    import yaml

    job = yaml.safe_load((project / "deploy" / "cronjobs" / "dk-schedule-ops-sync.yaml").read_text())
    assert job["spec"]["schedule"] == "5 * * * *" and job["spec"]["timeZone"] == "UTC"
    assert job["spec"]["concurrencyPolicy"] == "Forbid"
    [container] = job["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"]
    assert container["command"] == ["dk-ops", "sync", "--enqueue"]
    assert container["envFrom"] == [{"secretRef": {"name": "dk-harnesses"}}]
    assert scaffold.sync(project) == 0  # idempotent


def test_a_removed_schedule_and_a_removed_harness_take_their_files_with_them(project):
    app_harness(project)
    configure(project, targets=["systemd"])
    scaffold.sync(project)
    units = project / "deploy" / "systemd"
    app_harness(project, SCHEDULE.split("      - {id: ops-digest")[0])  # only ops-sync left
    scaffold.sync(project)
    assert not (units / "dk-schedule-ops-digest.timer").exists() and (units / "dk-schedule-ops-sync.timer").exists()
    import shutil

    shutil.rmtree(project / "harness" / "ops")
    scaffold.sync(project)
    assert not any(units.glob("dk-schedule-*")) and not (units / "dk-schedules.target").exists()


def test_a_bad_schedule_blocks_sync_before_any_write(project, capsys):
    app_harness(project, SCHEDULE.replace("dk-ops-sync", "dk-other-sync"))
    configure(project, targets=["systemd"])
    assert scaffold.sync(project) != 0
    out = capsys.readouterr()
    assert "verb dk-other-sync is not a dk-ops verb" in out.out + out.err
    assert not (project / "deploy").exists()
