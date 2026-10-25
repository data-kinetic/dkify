"""#785, FR-006: a gate that times out logs the machine's gate budget, so the reader of the log sees who held the
slots and who waited. `snapshot` reads the directory without the turnstile and never raises.

Red first: the behaviour tests are `xfail(strict=True, raises=AssertionError)` until T005; tests of `snapshot`
first assert it exists, so red is an AssertionError and not an AttributeError.
"""

from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path

import pytest

from dkify import budget, gates, paths
from test_budget import _own_dk_home, cfg, holder  # noqa: F401  (fixtures, by import)

RED = "red until T005: budget.snapshot does not exist and run_one logs no budget block"


def _hold_slot(directory: Path, index: int, record: dict):
    """Take slot `index` the way the protocol does, in this process; returns the open file (closing gives it back)."""
    directory.mkdir(parents=True, exist_ok=True)
    slot = (directory / f"slot-{index:03d}.lock").open("a+")
    fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
    slot.seek(0)
    slot.truncate()
    slot.write(json.dumps({"format": "dk.gate-budget.v1", "host": "test", "since": "now", **record}))
    slot.flush()
    return slot


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=RED)
def test_snapshot_lists_holders_and_waiters() -> None:
    assert hasattr(budget, "snapshot"), "budget.snapshot does not exist yet"
    directory = paths.dk_home() / "gate-budget"
    slot = _hold_slot(directory, 0, {"pid": os.getpid(), "project": "web", "task": "T7", "gate": "vitest"})
    ticket = (directory / f"wait-{1:020d}-{os.getpid()}.lock").open("a")
    fcntl.flock(ticket, fcntl.LOCK_EX)
    try:
        text = budget.snapshot(cfg(1))
    finally:
        ticket.close()
        slot.close()
    assert str(directory) in text
    assert f"pid {os.getpid()} (web T7 vitest)" in text
    assert "1 waiting" in text and str(os.getpid()) in text.split("1 waiting", 1)[1]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=RED)
def test_snapshot_of_an_unreadable_directory_is_one_line() -> None:
    assert hasattr(budget, "snapshot"), "budget.snapshot does not exist yet"
    directory = paths.dk_home() / "gate-budget"
    directory.parent.mkdir(parents=True, exist_ok=True)
    directory.write_text("a file, not a directory")  # listing it raises OSError
    text = budget.snapshot(cfg(1))
    assert len(text.strip().splitlines()) == 1 and "gate-budget" in text


def _timeout_run(tmp_path: Path, gate: gates.Gate, config: dict) -> tuple[gates.GateResult, str]:
    result = gates.run_one(tmp_path, gate, run_id="r1", changed=[], env=gates.gate_env(tmp_path, {}), cfg=config)
    return result, (tmp_path / result.log).read_text(encoding="utf-8") if result.log else ""


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=RED)
def test_a_timed_out_gate_logs_the_budget(tmp_path: Path, holder) -> None:  # noqa: F811
    other = holder(1)
    result, log = _timeout_run(tmp_path, gates.Gate("slow", "sleep 5", timeout_s=1, workers=1), cfg(2))
    assert result.outcome == "timeout"
    tail = log.split("TIMEOUT after 1s", 1)[1]  # the block follows the timeout line, to the end of the log
    assert f"pid {other.pid} (T9 vitest)" in tail


def test_a_failing_gate_logs_no_budget_block(tmp_path: Path, holder) -> None:  # noqa: F811
    """Control, passes on main: only a timeout gets the block."""
    holder(1)
    result, log = _timeout_run(tmp_path, gates.Gate("bad", "exit 3", timeout_s=30, workers=1), cfg(2))
    assert result.outcome == "fail"
    assert "gate-budget" not in log and "TIMEOUT" not in log and "T9 vitest" not in log
