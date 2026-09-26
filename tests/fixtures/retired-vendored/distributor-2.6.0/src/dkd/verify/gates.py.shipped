"""Run configured gate commands; capture exit/stdout/stderr/elapsed."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

from dkd import project_env
from dkd.config import GateSpec
from dkd.telemetry.schema import GateResult


def run_gate(gate: GateSpec, repo_root: Path) -> GateResult:
    start = time.monotonic()
    try:
        proc = subprocess.run(  # noqa: S602 — command from trusted config
            gate.command,
            shell=True,
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=gate.timeout_s,
            check=False,
            env=project_env(),
        )
    except subprocess.TimeoutExpired as e:
        elapsed_ms = int((time.monotonic() - start) * 1000)
        return GateResult(
            name=gate.name,
            command=gate.command,
            exit_code=-1,
            stdout_tail=(e.stdout or b"").decode(errors="replace")[-4096:]
            if isinstance(e.stdout, bytes)
            else (e.stdout or "")[-4096:],
            stderr_tail=f"TIMEOUT after {gate.timeout_s}s",
            elapsed_ms=elapsed_ms,
        )
    elapsed_ms = int((time.monotonic() - start) * 1000)
    return GateResult(
        name=gate.name,
        command=gate.command,
        exit_code=proc.returncode,
        stdout_tail=proc.stdout[-4096:],
        stderr_tail=proc.stderr[-4096:],
        elapsed_ms=elapsed_ms,
    )


def run_all_gates(gates: list[GateSpec], repo_root: Path) -> list[GateResult]:
    return [run_gate(g, repo_root) for g in gates]


def gates_passed(results: list[GateResult], gates: list[GateSpec]) -> bool:
    if len(results) != len(gates):
        return False
    return all(r.exit_code == g.must_exit for r, g in zip(results, gates, strict=True))
