"""Verification gates — `.dk/gates.yaml`, run after a task and before its commit.

The gate machinery already existed, in the vendored distributor, behind a feature that is
`mode: 'off'` by default. `gates.yaml`'s own header even claimed it was "consulted by
`dkd run` … and by the /dk-implement skill" — the second half was never true. Nothing in
the interactive path read this file, and `/dk-implement`'s entire verification was:

    After implementing a logical group of tasks, run available validation:
    Linting (if configured), Type checking (if configured), Tests (if configured)

"a logical group", "if configured", and no consequence either way.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import yaml

from dkify.ledger.schema import GateResult

GATES_REL = ".dk/gates.yaml"


class GateConfigError(RuntimeError):
    """Invalid gate declarations must not silently become an ungated run."""


@dataclass(frozen=True)
class GateSpec:
    name: str
    command: str
    must_exit: int = 0
    timeout_s: int = 120
    min_tests: int | None = None
    max_skips: int | None = None
    forbid_output: tuple[str, ...] = ()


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
    except yaml.YAMLError as exc:
        raise GateConfigError("Invalid YAML in .dk/gates.yaml; no task dispatched") from exc
    if not isinstance(data, dict) or not isinstance(data.get("gates") or [], list):
        raise GateConfigError("gates must be a list in .dk/gates.yaml")
    out = []
    for row in data.get("gates") or []:
        if not isinstance(row, dict) or not row.get("name") or not row.get("command"):
            raise GateConfigError("Each gate needs a name and command")
        if row["name"] in {g.name for g in out}:
            raise GateConfigError("Gate names must be unique")
        try:
            gate = GateSpec(
                name=str(row["name"]), command=str(row["command"]),
                must_exit=int(row.get("must_exit", 0)), timeout_s=int(row.get("timeout_s", 120)),
                min_tests=(int(row["min_tests"]) if row.get("min_tests") is not None else None),
                max_skips=(int(row["max_skips"]) if row.get("max_skips") is not None else None),
                forbid_output=tuple(str(value) for value in row.get("forbid_output") or ()),
            )
        except (ValueError, TypeError) as exc:
            raise GateConfigError("Gate exit code and timeout must be integers") from exc
        if gate.timeout_s <= 0:
            raise GateConfigError("Gate timeout must be positive")
        out.append(gate)
    return out


#: The import-path variables a child running PROJECT code must not inherit from the engine.
_ENGINE_PATH_VARS = ("PYTHONPATH", "MYPYPATH")


def project_environment(base: Mapping[str, str]) -> dict[str, str]:
    """`base` without the engine's import paths: the env for a child that runs PROJECT code.

    `dkify distributor run` launches dkd with `PYTHONPATH` = the engine package plus the
    engine's `sys.path`, and lists those entries as JSON in `DKIFY_ENGINE_PATHS` (see
    `distributor._engine_env`). dkd needs them, since it imports the engine in-process. A
    gate, a git hook or an agent's shell is the project's own toolchain: inheriting them put
    the engine's stdlib and site-packages ahead of `.dk/.venv`'s own, so a 3.13 mypy died on
    the engine's 3.12 stdlib (`SRE module mismatch`) and a same-version gate could import the
    engine's copy of a library instead of the project's (#294).

    Exactly the listed entries leave `PYTHONPATH`/`MYPYPATH` (compared resolved); every
    other entry the user or project set stays, and a variable left empty is deleted.
    `PYTHONHOME` goes too. With no (or an unparseable) `DKIFY_ENGINE_PATHS` the environment
    is returned unchanged: nothing here guesses which entries are the engine's.

    Mirrored, without importing dkify, by the vendored dkd's `dkd.project_env`. Keep the
    two in step. (2.x-only port of #294's scrub.)
    """
    import json

    env = dict(base)
    raw = env.get("DKIFY_ENGINE_PATHS")
    if not raw:
        return env
    try:
        listed = json.loads(raw)
    except ValueError:
        return env
    if not isinstance(listed, list):
        return env

    def _key(entry: str) -> str:
        try:
            return str(Path(entry).resolve())
        except (OSError, RuntimeError, ValueError):  # ValueError: an embedded NUL
            return entry

    engine = {_key(p) for p in listed if isinstance(p, str) and p}
    env.pop("PYTHONHOME", None)
    for var in _ENGINE_PATH_VARS:
        if var not in env:
            continue
        kept = [p for p in env[var].split(os.pathsep) if p and _key(p) not in engine]
        if kept:
            env[var] = os.pathsep.join(kept)
        else:
            del env[var]
    return env


#: Exit code meaning "the tool/command was not found" (shell). A gate that resolves a
#: tool under `.dk/.venv` in a git worktree (which has no venv) exits 127 — "command not
#: found", not "the checks failed". Distinguishing the two is the difference between a
#: red gate and a gate that never ran (issue #38).
EXIT_NOT_FOUND = 127


#: The one script the shipped template gates resolve their tools through. Kept as its
#: own constant so the preflight remedy stays in sync with the template.
SETUP_RUNTIME_REMEDY = "bash .dk/scripts/bash/setup-runtime.sh"


def preflight(gates: list[GateSpec], root: Path, *, env: dict[str, str] | None = None) -> list[str]:
    """Gates whose tools cannot resolve, one remedy string each — BEFORE any dispatch.

    #63. A gate that cannot run is an environment fault, never a code fault. The engine
    must learn that before it spends an agent dispatch, so a missing interpreter or a
    missing tool stops the batch with a repair offered instead of failing the task and
    rolling back work that was never judged.

    Covers the two shapes the shipped templates use:
      * the command resolves its tool through the venv — `"${DK_VENV:-.dk/.venv}/bin/pytest"`
        or `bash .dk/scripts/bash/gate-changed.sh ruff …` — so the venv (and the named
        tool) must exist;
      * a bare tool name on PATH (`pytest`, `ruff` …) — resolvable via `shutil.which`.

    Returns [] when every gate can run.
    """
    environment = env if env is not None else os.environ
    venv = Path(environment.get("DK_VENV") or root / ".dk" / ".venv")
    out: list[str] = []
    for gate in gates:
        cmd = gate.command
        venv_resolved = "DK_VENV" in cmd or ".dk/.venv" in cmd
        m = re.search(r"bin/([\w.-]+)", cmd)
        m2 = re.search(r"gate-changed\.sh\s+([\w.-]+)", cmd)
        tool = (m.group(1) if m else None) or (m2.group(1) if m2 else None)

        if venv_resolved and not venv.is_dir():
            out.append(
                f"{gate.name}: resolves its tool through .dk/.venv, which is absent — "
                f"run `{SETUP_RUNTIME_REMEDY}`"
            )
            continue
        if tool is not None:
            in_venv = (venv / "bin" / tool).is_file() if venv.is_dir() else False
            if not in_venv and shutil.which(tool, path=environment.get("PATH")) is None:
                out.append(
                    f"{gate.name}: tool '{tool}' is not installed — "
                    f"run `{SETUP_RUNTIME_REMEDY}`"
                )
    return out


def run_gate(gate: GateSpec, root: Path, *, env: dict[str, str] | None = None) -> GateResult:
    start = time.monotonic()
    try:
        proc = subprocess.run(  # the command comes from the project's own config
            gate.command,
            shell=True,
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=gate.timeout_s,
            check=False,
            env=env,
        )
        combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
        policy_errors = []
        if proc.returncode == gate.must_exit:
            lowered = combined.lower()
            for pattern in gate.forbid_output:
                if pattern.lower() in lowered:
                    policy_errors.append(f"forbidden output: {pattern}")
            passed_counts = [int(value) for value in re.findall(r"\b(\d+)\s+passed\b", lowered)]
            skipped_counts = [int(value) for value in re.findall(r"\b(\d+)\s+skipped\b", lowered)]
            if gate.min_tests is not None and sum(passed_counts) < gate.min_tests:
                policy_errors.append(f"only {sum(passed_counts)} test(s) passed; minimum is {gate.min_tests}")
            if gate.max_skips is not None and sum(skipped_counts) > gate.max_skips:
                policy_errors.append(f"{sum(skipped_counts)} skipped test(s); maximum is {gate.max_skips}")
        exit_code = proc.returncode if not policy_errors else 3
        stderr = proc.stderr + (("\n" if proc.stderr else "") + "; ".join(policy_errors) if policy_errors else "")
        return GateResult(
            name=gate.name,
            command=gate.command,
            exit_code=exit_code,
            elapsed_ms=int((time.monotonic() - start) * 1000),
            stdout_tail=proc.stdout[-4096:],
            stderr_tail=stderr[-4096:],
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
    return len(gates) == len(results) and all(
        result.name == gate.name and result.exit_code == gate.must_exit
        for gate, result in zip(gates, results)
    )
