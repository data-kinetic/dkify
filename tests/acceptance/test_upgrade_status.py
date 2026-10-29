"""`dkify upgrade --status` is the auto-forward policy's one line and `--auto` its once-a-day check (#916):
on by default, one key per opt-out, and a row that is open stops it. Nothing here reaches the network — the
harness fails a test whose dkify opens a socket — so `--auto` is only called when the policy says no."""

from __future__ import annotations

import json
from datetime import datetime, timezone


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def test_status_names_the_policy_with_nothing_set(dk, make_repo):
    repo = make_repo("empty")
    dk.init(repo)
    (dk.home / "auto-forward.json").unlink()  # a machine that has not checked yet; the harness home has
    res = dk.ok("upgrade", "--status", cwd=repo)
    assert res.stdout.startswith("auto-forward: on; next check: now"), res.stdout
    assert not (dk.home / "auto-forward.json").exists()  # status reads the policy, never writes it


def test_the_machine_opts_out_with_one_key(dk, make_repo):
    repo = make_repo("empty")
    dk.init(repo)
    dk.ok("config", "set", "--machine", "upgrade.auto", "false", cwd=repo)
    res = dk.ok("upgrade", "--status", cwd=repo)
    assert "auto-forward: off (upgrade.auto = false, set in the machine layer)" in res.stdout
    explained = dk.ok("config", "explain", "upgrade.auto", cwd=repo).stdout
    assert "at most once a day" in explained and "upgrade --status" in explained
    assert dk.ok("upgrade", "--auto", cwd=repo).stdout.startswith("auto-forward: off")


def test_a_repo_holds_the_machine_with_one_key(dk, make_repo):
    repo = make_repo("empty")
    dk.init(repo)
    reason = "stays on 3.10.0 until the v3 cutover"
    dk.ok("config", "set", "dkify.hold", reason, cwd=repo)
    res = dk.ok("upgrade", "--status", cwd=repo)
    assert f"auto-forward: held (project dkify.hold = {reason!r})" in res.stdout
    explained = dk.ok("config", "explain", "dkify.hold", cwd=repo).stdout
    assert "per-repo opt-out of auto-forward" in explained
    assert dk.ok("upgrade", "--auto", cwd=repo).stdout.startswith("auto-forward: held")


def test_a_row_that_is_open_defers_the_check(dk, make_repo):
    repo = make_repo("empty")
    dk.init(repo)
    current = repo / ".dk" / "runs" / "current"
    current.mkdir(parents=True)
    (current / "T006.json").write_text(json.dumps({"task": "T006", "feature": "850-escalations-28oct", "run_id": "r1"}))
    (dk.home / "auto-forward.json").unlink()  # a check is due; the open row still stops it
    res = dk("upgrade", "--status", cwd=repo)
    assert res.returncode == 0
    assert "deferred while open: T006 in repo-empty" in res.stdout
    assert dk.ok("upgrade", "--auto", cwd=repo).stdout.startswith("auto-forward: on")
    assert not (dk.home / "auto-forward.json").exists()  # nothing applied, so nothing is gated


def test_a_check_that_ran_today_is_not_run_again(dk, make_repo):
    repo = make_repo("empty")
    dk.init(repo)
    (dk.home / "auto-forward.json").write_text(json.dumps({"schema": "dk.auto-forward.v1", "checked_at": _now()}))
    res = dk.ok("upgrade", "--auto", cwd=repo)
    assert res.stdout.startswith("auto-forward: on; next check at "), res.stdout
    res = dk.ok("--json", "upgrade", "--status", cwd=repo)
    assert res.result()["status"] == "wait" and res.result()["open"] == []
