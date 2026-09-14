"""Unknown observations and repeated incidents must not look healthy. [NOLOG]"""
from pathlib import Path
import subprocess

from typer.testing import CliRunner

from dkify import fleet
from dkify.cli import app
from dkify.fleet_cli import _roster


def test_failed_upstream_probe_is_unknown_and_never_a_merged_branch(tmp_path):
    subprocess.run(["git", "init", "-b", "main", str(tmp_path)], check=True, capture_output=True)
    state = fleet.gather_repo("demo", tmp_path, fetch=False)
    assert state.exists and state.behind_main is None and state.errors and state.observed_at
    assert state.merged_branches == ()
    findings = list(fleet.detect_probe_failures(fleet.FleetState(repos=[state])))
    assert findings and "unconfirmed" in findings[0].title


def test_worktree_is_a_checkout(tmp_path):
    root = tmp_path / "repo"
    def git(*args):
        return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True)
    root.mkdir()
    git("init", "-b", "main")
    git("-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "--allow-empty", "-m", "initial")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    worktree = tmp_path / "worker"
    git("worktree", "add", "-b", "worker", str(worktree))
    state = fleet.gather_repo("worker", worktree, fetch=False)
    assert (worktree / ".git").is_file() and state.exists and not state.errors


def test_current_or_configured_roster_is_portable(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert _roster(None)[0][1] == tmp_path
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk/config.yaml").write_text('fleet:\n  repos: ["other=../other=team/other"]\n')
    assert _roster(None) == [("other", tmp_path.parent / "other", "team/other")]
    assert _roster(["explicit=."])[0][0] == "explicit"


def test_recurring_and_changed_findings_notify_again(tmp_path):
    ledger = fleet.Ledger(tmp_path / "findings.tsv")
    item = fleet.Finding("medium", "demo", "missing", "Missing", "one file")
    assert ledger.observe([item], "t1", scope=["check"]) == {"missing"}
    assert ledger.observe([item], "t2", scope=["check"]) == set()
    assert ledger.observe([], "t3", scope=["check"]) == set()
    assert ledger.observe([item], "t4", scope=["check"]) == {"missing"}
    changed = fleet.Finding("high", "demo", "missing", "Missing", "two files")
    assert ledger.observe([changed], "t5", scope=["check"]) == {"missing"}
    assert ledger.first_seen("missing") == "t1"


def test_scan_errors_exit_nonzero_and_json_explains_scope(tmp_path):
    result = CliRunner().invoke(app, ["upgrades", "scan", str(tmp_path), "--json"])
    assert result.exit_code == 2 and '"error"' in result.output


def test_stability_does_not_call_a_missing_repository_healthy(tmp_path):
    result = CliRunner().invoke(app, ["fleet", "stability", "--offline", "--repo", f"missing={tmp_path / 'missing'}"])
    assert result.exit_code == 1 and "NOT STABLE" in result.output
