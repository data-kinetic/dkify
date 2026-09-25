"""#364: a gate that times out is rendered as a timeout, not as `exit -1` / unavailable.

`run_gate` records a timeout as `exit_code=-1`, `stderr_tail="TIMEOUT after Ns"`. The
implement table showed it as ⊘ with the note `pytest: exit -1`, which read as a gate
that could not run. It now says "<gate> timed out after <timeout_s>s (ran <elapsed>)"
and carries its own mark, distinct from both a red check (⊘) and a missing tool (!).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from dkify.implement_cli import _MARK, _TIMEOUT_MARK, _mark
from dkify.ledger.schema import GateResult
from dkify.pipeline import gates as gates_mod
from dkify.pipeline.gates import GateSpec, failure_reason, run_gate, timed_out
from dkify.pipeline.implement import TaskOutcome


def _timeout(elapsed_ms: int = 91_234, limit: int = 90) -> GateResult:
    return GateResult(name="pytest", command="pytest -q", exit_code=gates_mod.EXIT_TIMEOUT,
                      elapsed_ms=elapsed_ms,
                      stderr_tail=gates_mod.TIMEOUT_TAIL.format(timeout_s=limit))


def test_a_timeout_names_its_limit_and_how_long_it_ran() -> None:
    assert failure_reason(_timeout()) == "pytest timed out after 90s (ran 1m31.2s)"
    assert failure_reason(_timeout(elapsed_ms=11_000, limit=30)) == \
        "pytest timed out after 30s (ran 11.0s)"


def test_a_ledger_dict_renders_the_same() -> None:
    """The ledger stores gates as dicts; `dkify runs` and recovery read those."""
    from dataclasses import asdict

    assert timed_out(asdict(_timeout()))
    assert failure_reason(asdict(_timeout())) == failure_reason(_timeout())


@pytest.mark.parametrize(("code", "tail"), [
    (127, "sh: ruff: command not found"),  # unavailable: never ran
    (1, "3 failed"),                        # a red check
    (-1, "killed by signal"),               # -1 without the runner's timeout tail
])
def test_anything_else_is_not_a_timeout(code: int, tail: str) -> None:
    result = GateResult(name="g", command="c", exit_code=code, stderr_tail=tail)
    assert not timed_out(result)
    assert failure_reason(result) == f"g: exit {code}"


def test_the_runner_records_what_the_renderer_reads(tmp_path: Path) -> None:
    result = run_gate(GateSpec("slow", "sleep 5", timeout_s=1), tmp_path)
    assert timed_out(result) and result.elapsed_ms >= 1000
    assert failure_reason(result).startswith("slow timed out after 1s (ran ")


def test_the_table_marks_a_timeout_apart_from_red_and_unavailable() -> None:
    red = GateResult(name="pytest", command="pytest", exit_code=1)
    missing = GateResult(name="ruff", command="ruff", exit_code=127)
    assert _mark(TaskOutcome("T1", "r", "gate_failed", gates=[_timeout()])) == _TIMEOUT_MARK
    assert _mark(TaskOutcome("T1", "r", "gate_failed", gates=[red])) == _MARK["gate_failed"]
    assert _mark(TaskOutcome("T1", "r", "gate_unavailable", gates=[missing])) == \
        _MARK["gate_unavailable"]
    assert len({_TIMEOUT_MARK, _MARK["gate_failed"], _MARK["gate_unavailable"]}) == 3


def test_a_timeout_keeps_what_the_gate_printed_before_it_was_killed(tmp_path: Path) -> None:
    """The partial output is the only clue to where a gate stalled; it used to be dropped."""
    result = run_gate(GateSpec("slow", "echo collected 3 items; echo warming >&2; sleep 5",
                               timeout_s=1), tmp_path)
    assert "collected 3 items" in result.stdout_tail
    assert "warming" in result.stderr_tail
    assert result.stderr_tail.splitlines()[-1] == "TIMEOUT after 1s"
    assert failure_reason(result).startswith("slow timed out after 1s (ran ")
