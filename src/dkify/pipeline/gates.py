"""Verification gates — `.dk/gates.yaml`, run after a task and before its commit.

The gate machinery already existed, in the vendored distributor, behind a feature that is
`mode: 'off'` by default. `gates.yaml`'s own header even claimed it was "consulted by
`dkd run` … and by the /dk.implement skill" — the second half was never true. Nothing in
the interactive path read this file, and `/dk.implement`'s entire verification was:

    After implementing a logical group of tasks, run available validation:
    Linting (if configured), Type checking (if configured), Tests (if configured)

"a logical group", "if configured", and no consequence either way.
"""

from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import yaml

from dkify.ledger.schema import GateResult

GATES_REL = ".dk/gates.yaml"


@dataclass(frozen=True)
class GateSpec:
    name: str
    command: str
    must_exit: int = 0
    timeout_s: int = 120


def load_gates(project_root: Path) -> list[GateSpec]:
    """The project's gates, or none.

    No gates is a legitimate state — a fresh scaffold has not chosen its toolchain yet —
    and it is reported rather than defaulted. Inventing `pytest -x -q` for a Go project
    would produce a gate that fails for the wrong reason on every task.
    """
    path = Path(project_root) / GATES_REL
    if not path.exists():
        return []
    try:
        data = yaml.safe_load(path.read_text()) or {}
    except yaml.YAMLError:
        return []
    out = []
    for row in data.get("gates") or []:
        if not isinstance(row, dict) or not row.get("name") or not row.get("command"):
            continue
        out.append(GateSpec(
            name=str(row["name"]),
            command=str(row["command"]),
            must_exit=int(row.get("must_exit", 0)),
            timeout_s=int(row.get("timeout_s", 120)),
        ))
    return out


#: Exit code meaning "the tool/command was not found" (shell). A gate that resolves a
#: tool under `.dk/.venv` in a git worktree (which has no venv) exits 127 — "command not
#: found", not "the checks failed". Distinguishing the two is the difference between a
#: red gate and a gate that never ran (issue #38).
EXIT_NOT_FOUND = 127


def run_gate(gate: GateSpec, root: Path, *, env: dict[str, str] | None = None) -> GateResult:
    start = time.monotonic()
    try:
        proc = subprocess.run(  # noqa: S602 — the command comes from the project's own config
            gate.command,
            shell=True,
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=gate.timeout_s,
            check=False,
            env=env,
        )
        return GateResult(
            name=gate.name,
            command=gate.command,
            exit_code=proc.returncode,
            elapsed_ms=int((time.monotonic() - start) * 1000),
            stdout_tail=proc.stdout[-4096:],
            stderr_tail=proc.stderr[-4096:],
        )
    except subprocess.TimeoutExpired:
        return GateResult(
            name=gate.name,
            command=gate.command,
            exit_code=-1,
            elapsed_ms=int((time.monotonic() - start) * 1000),
            stderr_tail=f"TIMEOUT after {gate.timeout_s}s",
        )


def run_all(gates: list[GateSpec], root: Path, *, env: dict[str, str] | None = None) -> list[GateResult]:
    """Every gate, in order, stopping at the first failure.

    Stopping is deliberate: once `ruff` has failed there is nothing to learn from running
    `pytest` on the same tree, and a task's turnaround is the thing that decides whether
    per-task gating is usable at all.
    """
    results: list[GateResult] = []
    for gate in gates:
        result = run_gate(gate, root, env=env)
        results.append(result)
        if result.exit_code != gate.must_exit:
            break
    return results


def passed(gates: list[GateSpec], results: list[GateResult]) -> bool:
    by_name = {g.name: g for g in gates}
    if len(results) < len(gates):
        return False
    return all(r.exit_code == by_name[r.name].must_exit for r in results if r.name in by_name)
