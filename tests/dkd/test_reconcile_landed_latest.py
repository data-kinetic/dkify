"""#256 parity: dkd's walk-start `_reconcile_landed` reads a task's LATEST ledger record.

dkify's landed filter used to match any row, so a task discarded with
`dkify implement recover --discard` stayed landed. dkd keeps its own copy of the rule: it
ticks an unticked row only when the row's latest `task`/`worker` record is `done` with a
commit on HEAD. A later `discarded` (or `interrupted`, which `record_retained` writes for a
preserved worktree) record must stop the tick, and an outcome dkd has never heard of must
read as "not landed" rather than raise, because a vendored dkd can be older than the
engine that wrote the ledger (#300).
"""

from __future__ import annotations

import subprocess
from datetime import timedelta
from pathlib import Path

import pytest

import dkd.cli as cli

# A generated project's distributor venv has no dkify; dkify's own CI runs this.
pytest.importorskip("dkify")

FEATURE = "001-x"


def _git(root: Path, *args: str) -> str:
    out = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def _project(tmp_path: Path) -> str:
    """A repo whose T001 is unticked but whose work is on HEAD. Returns that commit."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.name", "Test")
    _git(tmp_path, "config", "user.email", "test@example.com")
    spec = tmp_path / ".dk" / "specs" / FEATURE
    spec.mkdir(parents=True)
    (tmp_path / ".gitignore").write_text(".dk/runs/\n.dk/telemetry/\n.dk/dkify.sqlite*\n")
    (tmp_path / ".dk" / "config.yaml").write_text("name: test\nai: []\n")
    (spec / "tasks.md").write_text("- [ ] T001 Build it — `src/a.txt`\n")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.txt").write_text("a\n")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "T001: build it")
    return _git(tmp_path, "rev-parse", "HEAD")


def _record(root: Path, outcome: str, *, seconds: int, sha: str | None = None) -> None:
    from dkify.ledger import utc_now
    from dkify.store.runs import upsert_payload

    when = (utc_now() + timedelta(seconds=seconds)).isoformat()
    upsert_payload(root, {
        "run_id": f"run-{seconds}-{outcome}",
        "command": "dk-implement", "kind": "task", "feature": FEATURE, "task_id": "T001",
        "outcome": outcome, "commit_sha": sha, "started_at": when, "ended_at": when,
    }, source="test")


def test_a_done_task_on_head_is_reconciled(tmp_path: Path) -> None:
    sha = _project(tmp_path)
    _record(tmp_path, "done", seconds=0, sha=sha)
    assert cli._reconcile_landed(tmp_path, FEATURE) == ["T001"]


@pytest.mark.parametrize("later", ["discarded", "interrupted", "some_future_outcome"])
def test_a_later_record_that_is_not_done_stops_the_tick(tmp_path: Path, later: str) -> None:
    sha = _project(tmp_path)
    _record(tmp_path, "done", seconds=0, sha=sha)
    _record(tmp_path, later, seconds=1)
    assert cli._reconcile_landed(tmp_path, FEATURE) == []
    assert "- [ ] T001" in (tmp_path / ".dk/specs" / FEATURE / "tasks.md").read_text()


def test_a_done_after_a_discard_is_reconciled(tmp_path: Path) -> None:
    sha = _project(tmp_path)
    _record(tmp_path, "discarded", seconds=0)
    _record(tmp_path, "done", seconds=1, sha=sha)
    assert cli._reconcile_landed(tmp_path, FEATURE) == ["T001"]
