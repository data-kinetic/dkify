"""Offline GitHub reads for the managed repository observer."""

import json
from dataclasses import replace

import pytest
from dkify import proc, tenants
from dkify import registry_checks as checks

SHA = "b" * 40
ROW = tenants.Row(
    "one",
    "org/one",
    "one",
    "dk-one",
    "hub",
    "stage",
    "",
    "",
    "",
    declaration={"repo": "org/one", "ref": "release/test", "path": ".dk/app.toml"},
)


@pytest.fixture
def github(monkeypatch):
    commit = {"sha": SHA, "url": f"https://api.github.com/repos/org/one/commits/{SHA}"}
    run = {
        "id": 9,
        "url": "https://api.github.com/repos/org/one/check-runs/9",
        "head_sha": SHA,
        "name": "private fixture name",
        "status": "completed",
        "conclusion": "success",
    }
    listing = {"total_count": 1, "check_runs": [run]}
    status = {
        "state": "pending",
        "total_count": 0,
        "statuses": [],
        "commit_url": commit["url"],
        "sha": SHA,
    }
    calls = []

    def fake(args, *, cwd, timeout):
        assert args[:4] == ["gh", "api", "--hostname", "github.com"]
        assert cwd is None and timeout == 120
        path = args[4]
        calls.append(path)
        if path.startswith("repos/org/two/"):
            return 1, b"", b"private fixture error", False
        if path.startswith("repos/org/one/commits/") and path.count("/") == 4:
            return 0, json.dumps(commit).encode(), b"", False
        body = {
            f"repos/org/one/commits/{SHA}/check-runs?per_page=100": listing,
            f"repos/org/one/commits/{SHA}/status?per_page=100": status,
        }[path]
        return 0, json.dumps(body).encode(), b"", False

    monkeypatch.setattr(proc, "run", fake)
    return commit, listing, status, calls


@pytest.mark.parametrize("ref", [SHA, SHA.upper(), "main", "v1.0", "deadbeef"])
def test_matching_pin_or_named_ref_uses_resolved_sha(github, ref):
    row = replace(ROW, declaration={**ROW.declaration, "ref": ref})
    result = checks.report([row])
    assert result["ok"] and result["tenants"][0]["sha"] == SHA
    assert github[-1] == [
        f"repos/org/one/commits/{ref}",
        f"repos/org/one/commits/{SHA}/check-runs?per_page=100",
        f"repos/org/one/commits/{SHA}/status?per_page=100",
    ]


@pytest.mark.parametrize("pin", ["a" * 40, "A" * 40])
def test_wrong_commit_for_pin_stops_before_checks(github, pin):
    row = replace(ROW, declaration={**ROW.declaration, "ref": pin})
    result = checks.report([row])
    assert not result["ok"]
    assert result["tenants"][0]["problems"] == ["incomplete_or_mismatched"]
    assert result["tenants"][0]["sha"] is None
    assert github[-1] == [f"repos/org/one/commits/{pin}"]
    assert SHA not in json.dumps(result) and "private" not in json.dumps(result)


def test_sha_pinning_and_isolation(github):
    other = replace(
        ROW,
        id="two",
        repo="org/two",
        declaration={**ROW.declaration, "repo": "org/two"},
    )
    result = checks.report([other, ROW])
    assert not result["ok"]
    two, one = result["tenants"]
    assert two["problems"] == ["unavailable"]
    assert one["sha"] == SHA and not one["problems"] and one["passed"] == 1
    assert "repos/org/one/commits/release%2Ftest" in github[-1]
    assert len(github[-1]) == 4
    assert "private" not in json.dumps(result)


@pytest.mark.parametrize(
    "verdict", ["failure", "cancelled", "skipped", "neutral", None]
)
def test_success_does_not_hide_another_job(github, verdict):
    listing = github[1]
    run = listing["check_runs"][0]
    listing["check_runs"].append(
        dict(
            run,
            id=10,
            url=run["url"][:-1] + "10",
            conclusion=verdict,
            status="completed" if verdict else "in_progress",
        )
    )
    listing["total_count"] = 2
    result = checks.report([ROW])
    assert not result["ok"]
    row = result["tenants"][0]
    assert row["passed"] == 1 and row["attention"] == [10]
    assert row["pending"] == int(verdict is None)
    assert row["problems"] == (
        ["checks_pending"] if verdict is None else ["checks_not_passing"]
    )
    assert "private" not in json.dumps(result)


@pytest.mark.parametrize(
    "change",
    [
        "missing",
        "redirect",
        "wrong_run",
        "wrong_repo",
        "wrong_status",
        "truncated",
        "duplicate",
        "malformed",
        "pending",
        "failure",
    ],
)
def test_incomplete_or_unattributable_evidence_holds(github, change):
    commit, listing, status, _ = github
    run = listing["check_runs"][0]
    if change == "missing":
        listing.update(total_count=0, check_runs=[])
    elif change == "redirect":
        commit["url"] = commit["url"].replace("/one/", "/two/")
    elif change == "wrong_run":
        run["head_sha"] = "a" * 40
    elif change == "wrong_repo":
        run["url"] = run["url"].replace("/one/", "/two/")
    elif change == "wrong_status":
        status["sha"] = "a" * 40
    elif change == "truncated":
        listing["total_count"] = 2
    elif change == "duplicate":
        listing.update(total_count=2, check_runs=[run, run])
    elif change == "malformed":
        listing["check_runs"] = ["private fixture"]
    else:
        status.update(total_count=1, state=change, statuses=[{"state": change}])
    result = checks.report([ROW])
    assert not result["ok"] and result["tenants"][0]["problems"]
    assert "private" not in json.dumps(result)


@pytest.mark.parametrize(
    "declaration",
    [
        None,
        {"repo": "org/other", "ref": "main"},
        {"repo": "org/one", "ref": "../other"},
    ],
)
def test_bad_binding_makes_no_calls(github, declaration):
    assert not checks.report([replace(ROW, declaration=declaration)])["ok"]
    assert not github[-1]


def test_canonical_repo_casing_and_green_status(github):
    commit, listing, status, _ = github
    for record in (commit, listing["check_runs"][0]):
        record["url"] = record["url"].replace("org/one", "Org/One")
    status.update(total_count=1, state="success", statuses=[{"state": "success"}])
    assert checks.report([ROW])["ok"]


def test_command_filters_before_reading_and_returns_hold_on_missing_checks(
    github, monkeypatch, tmp_path, capsys
):
    import argparse

    from dkify import registry

    parser = argparse.ArgumentParser()
    registry.register(parser.add_subparsers())
    monkeypatch.setattr(checks.paths, "find_project", lambda: tmp_path)
    monkeypatch.setattr(checks.config, "load", lambda root: ({}, None))
    monkeypatch.setattr(
        tenants, "rows", lambda root, cfg: ([ROW, replace(ROW, id="two")], [])
    )
    monkeypatch.setattr(checks.emit, "JSON", True)

    def run(only):
        args = parser.parse_args(["registry", "checks", "--only", only])
        return args.fn(args)

    assert run("removed") == 2 and not github[-1]
    capsys.readouterr()
    assert run("one") == 0 and len(github[-1]) == 3
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] and [item["tenant"] for item in result["tenants"]] == ["one"]
    github[1].update(total_count=0, check_runs=[])
    assert run("one") == 1
    assert json.loads(capsys.readouterr().out)["tenants"][0]["problems"] == [
        "no_checks"
    ]


def test_interruptible_batches_are_bounded_and_preserve_order(github, monkeypatch):
    batches = []
    original = proc.fan_out

    def record(fn, batch):
        batches.append(len(batch))
        return original(fn, batch)

    monkeypatch.setattr(proc, "fan_out", record)
    rows = [replace(ROW, id=f"tenant-{n}") for n in range(7)]
    result = checks.report(rows)
    assert result["ok"] and batches == [3, 3, 1]
    assert [r["tenant"] for r in result["tenants"]] == [row.id for row in rows]


def test_timeout_drops_output_and_prevents_followup_reads(monkeypatch):
    calls = []

    def timeout(args, **kwargs):
        calls.append(args)
        return 0, b"private fixture", b"private error", True

    monkeypatch.setattr(proc, "run", timeout)
    result = checks.report([ROW])
    assert not result["ok"] and len(calls) == 1
    assert result["tenants"][0]["problems"] == ["unavailable"]
    assert "private" not in json.dumps(result)
