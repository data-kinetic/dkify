"""T047 — gate runner: ordering, exit codes, timeout."""

from __future__ import annotations

from pathlib import Path

from dkd.config import GateSpec
from dkd.verify.gates import gates_passed, run_all_gates


def test_passing_gate(tmp_path: Path) -> None:
    g = GateSpec(name="ok", command="true", must_exit=0)
    results = run_all_gates([g], tmp_path)
    assert results[0].exit_code == 0
    assert gates_passed(results, [g])


def test_failing_gate_marks_unpassed(tmp_path: Path) -> None:
    g = GateSpec(name="fail", command="false", must_exit=0)
    results = run_all_gates([g], tmp_path)
    assert results[0].exit_code == 1
    assert not gates_passed(results, [g])


def test_gate_timeout(tmp_path: Path) -> None:
    g = GateSpec(name="slow", command="sleep 5", must_exit=0, timeout_s=1)
    results = run_all_gates([g], tmp_path)
    assert results[0].exit_code == -1
    assert "TIMEOUT" in results[0].stderr_tail
    assert not gates_passed(results, [g])


def test_must_exit_nonzero_treated_as_pass(tmp_path: Path) -> None:
    g = GateSpec(name="expect-1", command="exit 1", must_exit=1)
    results = run_all_gates([g], tmp_path)
    assert results[0].exit_code == 1
    assert gates_passed(results, [g])
