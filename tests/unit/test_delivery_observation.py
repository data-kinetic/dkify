"""Saved CLI observations belong to this hub and never prove deployment."""

import json
from datetime import UTC, datetime

import pytest
from dkify import cli, registry_health, routine

NOW = datetime(2026, 1, 1, tzinfo=UTC)
HUB = "a" * 40
TENANT = "b" * 40


@pytest.fixture
def snapshots(tmp_path, monkeypatch):
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "home"))
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk/config.toml").write_text("")
    monkeypatch.setattr(routine, "_head", lambda project: HUB)
    monkeypatch.setattr(
        registry_health,
        "inventory",
        lambda project: {
            "hub": ({"project": "default"}, None),
            "tenant-one": ({"project": "one"}, "org/one"),
        },
    )
    stamp = {"event": "result", "ts": "2025-12-31T23:59:00+0000", "ok": True}
    return {
        "health": {
            **stamp,
            "schema": "dk.registry-health.v1",
            "revision": HUB,
            "max_age_s": 900,
            "unexpected": 0,
            "applications": [
                {
                    "name": "hub",
                    "project": "default",
                    "tenant_repo": None,
                    "problems": [],
                },
                {
                    "name": "tenant-one",
                    "project": "one",
                    "tenant_repo": "org/one",
                    "problems": [],
                },
            ],
        },
        "checks": {
            **stamp,
            "schema": "dk.registry-checks.v1",
            "tenants": [
                {
                    "tenant": "one",
                    "repo": "org/one",
                    "sha": TENANT,
                    "passed": 3,
                    "pending": 0,
                    "attention": [],
                    "problems": [],
                }
            ],
        },
    }


def write(folder, snapshots):
    for name, data in snapshots.items():
        (folder / f"registry-{name}.json").write_text(json.dumps(data))


def observe(folder, snapshots):
    from dkify import delivery_observation

    write(folder, snapshots)
    run = routine.Run("digest", "org/hub", "sample", "read", False, HUB)
    text = delivery_observation.observe(run, folder, folder, NOW.timestamp())
    assert not run.actions
    assert "private" not in str(run.record()) + text
    return run, text


def test_green_sources_are_observations_only(tmp_path, snapshots):
    run, text = observe(tmp_path, snapshots)
    assert [s["status"] for s in run.sources] == ["ok", "ok"]
    assert not run.findings
    assert "deployment unverified" in text


def test_distinguish_hub_from_tenant_and_retain_both_failures(tmp_path, snapshots):
    health, checks = snapshots.values()
    health["ok"] = checks["ok"] = False
    health["applications"][1]["problems"] = ["not_healthy", "not_synced"]
    checks["tenants"][0].update(attention=[77], problems=["checks_not_passing"])
    run, text = observe(tmp_path, snapshots)
    assert len(run.findings) == 2
    assert "tenant-one" in text and "not_healthy" in text
    assert "org/one" in text and TENANT[:12] in text and "77" in text
    health["applications"].reverse()
    again, _ = observe(tmp_path, snapshots)
    assert again.findings == run.findings


@pytest.mark.parametrize(
    "patch",
    [
        {"revision": TENANT},
        {"ts": "2025-12-31T23:44:59Z"},
        {"ts": "2026-01-01T00:00:01Z"},
        {"ts": "2026-01-01T00:00:00"},
        {"event": "warning"},
        {"max_age_s": 3600},
        {"applications": []},
        {"schema": "private"},
        {"ok": 1},
    ],
)
def test_bad_argo_snapshot_cannot_hide_failed_checks(tmp_path, snapshots, patch):
    health, checks = snapshots.values()
    health.update(patch)
    checks["ok"] = False
    checks["tenants"][0].update(attention=[77], problems=["checks_not_passing"])
    run, text = observe(tmp_path, snapshots)
    assert run.sources[0]["status"] == "unavailable"
    assert len(run.findings) == 2
    assert "checks_not_passing" in text


@pytest.mark.parametrize(
    "patch",
    [
        {"repo": "org/private"},
        {"tenant": "private"},
        {"sha": None},
        {"passed": False},
        {"passed": 0},
        {"attention": [77]},
        {"pending": 1},
        {"problems": ["private"]},
    ],
)
def test_malformed_checks_never_clear_a_hold(tmp_path, snapshots, patch):
    snapshots["checks"]["tenants"][0].update(patch)
    run, _ = observe(tmp_path, snapshots)
    assert len(run.findings) == 1 and run.findings[0]["class"] == "unknown"


def test_duplicate_rows_and_missing_reports(tmp_path, snapshots):
    health, checks = snapshots.values()
    health["applications"][0] = health["applications"][1]
    checks["tenants"] *= 2
    run, _ = observe(tmp_path, snapshots)
    assert len(run.findings) == 2
    (tmp_path / "registry-health.json").unlink()
    (tmp_path / "registry-checks.json").write_text(
        '{"ok":true,"ok":false,"private":"x"}'
    )
    run, _ = observe(tmp_path, {})
    assert len(run.findings) == 2


def test_digest_cli_opt_in_and_exit_status(tmp_path, snapshots, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DKIFY_NO_EVENTS", "1")
    for data in snapshots.values():
        data["ts"] = datetime.now(UTC).isoformat()
    write(tmp_path, snapshots)
    args = ["--json", "routine", "digest", "--repo", "org/hub"]
    assert cli.main(args + ["--from", str(tmp_path)]) == 0
    result = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert result["tier"] == "read" and not result["actions"]
    assert "deployment unverified" in result["message"]
    (tmp_path / "registry-health.json").unlink()
    assert cli.main(args + ["--from", str(tmp_path)]) == 1
    result = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert "Needs a person: nothing" not in result["message"]
    assert "registry-health" in result["message"]
    assert result["findings"] and result["state"] == "finished"
    assert cli.main(args) == 0
    result = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert result["message"].endswith("no routine ran.") and not result["findings"]


def test_inconsistent_green_summary_does_not_suppress_holds(tmp_path, snapshots):
    health, checks = snapshots.values()
    health["unexpected"] = 2
    checks["tenants"][0].update(attention=[42], pending=1, problems=["checks_pending"])
    run, _ = observe(tmp_path, snapshots)
    assert len(run.findings) == 2
    assert all(source["status"] == "unavailable" for source in run.sources)
    health["ok"] = checks["ok"] = False
    run, text = observe(tmp_path, snapshots)
    assert len(run.findings) == 2
    assert "2 unexpected" in text and "checks_pending" in text


def test_bound_reads_and_never_follow_snapshot_symlinks(tmp_path, snapshots):
    write(tmp_path, snapshots)
    health = tmp_path / "registry-health.json"
    target = tmp_path / "target"
    health.rename(target)
    health.symlink_to(target)
    checks = tmp_path / "registry-checks.json"
    with checks.open("a") as stream:
        stream.write(" " * 2**20)
    run, _ = observe(tmp_path, {})
    assert len(run.findings) == 2


def test_timestamp_cannot_inject_a_second_line(tmp_path, snapshots):
    snapshots["health"]["ts"] = "2025-12-31\n23:59:00Z"
    run, _ = observe(tmp_path, snapshots)
    assert "\n" not in run.sources[0]["detail"]


def test_unknown_inventory_and_invalid_reports_leave_digest_closed(
    tmp_path, snapshots, monkeypatch
):
    def broken_inventory(project):
        raise ValueError("private")

    monkeypatch.setattr(registry_health, "inventory", broken_inventory)
    write(tmp_path, snapshots)
    from dkify import routine_digest

    run, text, _ = routine_digest.run_digest(
        tmp_path, now=NOW.timestamp(), repo="org/hub", source_dir=tmp_path
    )
    assert run.state == "finished" and len(run.findings) == 2
    assert "private" not in text + str(run.record())
    assert routine.open_run(tmp_path, "digest") is None
