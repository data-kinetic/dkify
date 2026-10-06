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
from typing import Literal

from dkify.config import ConfigError, load as config_load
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
    #: Slots asked of the machine's gate budget (`gate_budget.py`); None: all of it.
    workers: int | None = None


def load_gates(project_root: Path) -> list[GateSpec]:
    """The project's gates, or none.

    No gates is a legitimate state — a fresh scaffold has not chosen its toolchain yet —
    and it is reported rather than defaulted. Inventing `pytest -x -q` for a Go project
    would produce a gate that fails for the wrong reason on every task.

    T021: the shape, the types and the positive-timeout rule are `GATES_SCHEMA`'s now.
    What stays here is the one rule a per-field schema cannot state — names must be
    unique, which is a property of the list rather than of any row in it.

    WHAT CHANGED FOR A CALLER: an undeclared key under `gates:` is now an error rather
    than ignored (D104), and `must_exit`/`timeout_s` must be integers rather than
    anything `int()` would swallow. Defaults, the empty-file case and `GateConfigError`
    are unchanged.
    """
    try:
        document = config_load(GATES_REL, project_root)
    except ConfigError as exc:
        raise GateConfigError(f"{exc}; no task dispatched") from exc

    out: list[GateSpec] = []
    seen: set[str] = set()
    for row in document.data["gates"]:
        if row["name"] in seen:
            raise GateConfigError("Gate names must be unique")
        seen.add(row["name"])
        out.append(GateSpec(
            name=row["name"], command=row["command"],
            must_exit=row["must_exit"], timeout_s=row["timeout_s"],
            min_tests=row["min_tests"], max_skips=row["max_skips"],
            forbid_output=tuple(row["forbid_output"]),
            workers=row["workers"],
        ))
    return out


def load_teardown(project_root: Path):
    """`teardown:` from `.dk/gates.yaml` as a `task_cleanup.Teardown`, or None.

    Read through the same schema as the gates (DKOSPLAT-103), so a malformed teardown
    refuses the run before any agent is dispatched, as a malformed gate does.
    """
    from dkify.pipeline.task_cleanup import Teardown

    try:
        document = config_load(GATES_REL, project_root)
    except ConfigError as exc:
        raise GateConfigError(f"{exc}; no task dispatched") from exc
    block = document.data["teardown"]
    return Teardown(command=block["command"], timeout_s=block["timeout_s"]) if block else None


#: Exit code meaning "the tool/command was not found" (shell). A gate that resolves a
#: tool under `.dk/.venv` in a git worktree (which has no venv) exits 127 — "command not
#: found", not "the checks failed". Distinguishing the two is the difference between a
#: red gate and a gate that never ran (issue #38).
EXIT_NOT_FOUND = 127

#: Exit code `run_gate` records when a gate ran past its `timeout_s` and was killed. It
#: ran and did not finish: not "unavailable" (127, never ran) and not a red check.
EXIT_TIMEOUT = -1
#: The `stderr_tail` of a timed-out gate: `TIMEOUT_TAIL.format(timeout_s=…)`.
TIMEOUT_TAIL = "TIMEOUT after {timeout_s}s"
#: Matched against the LAST line of stderr_tail: the partial output before it is kept.
_TIMEOUT_RE = re.compile(r"^TIMEOUT after (\S+?)s$")

#: Exit code `run_gate` records when a stop (`agent_process.terminate_all`: an interrupt
#: reaching a swarm lane or a dkd wave) took the gate's process group down while it ran.
#: Not a verdict on the work, and not a timeout (DKOSPLAT-102).
EXIT_CANCELLED = -2
#: The LAST line of a cancelled gate's `stderr_tail`.
CANCELLED_TAIL = "CANCELLED: the pipeline was stopped while this gate ran"


def _field(result, name: str, default=None):
    """A GateResult's field, or a ledger dict's key (the ledger stores gates as dicts)."""
    return result.get(name, default) if isinstance(result, dict) else getattr(result, name, default)


def timed_out(result) -> bool:
    """Whether `result` (a GateResult or its ledger dict) is `run_gate`'s timeout."""
    return _field(result, "exit_code") == EXIT_TIMEOUT and _timeout_limit(result) is not None


def cancelled(result) -> bool:
    """Whether `result` (a GateResult or its ledger dict) is a gate a stop cut short."""
    lines = (_field(result, "stderr_tail", "") or "").strip().splitlines()
    return (_field(result, "exit_code") == EXIT_CANCELLED
            and bool(lines) and lines[-1].strip() == CANCELLED_TAIL)


def _timeout_limit(result) -> str | None:
    lines = (_field(result, "stderr_tail", "") or "").strip().splitlines()
    match = _TIMEOUT_RE.match(lines[-1].strip()) if lines else None
    return match.group(1) if match else None


def _seconds(ms: int) -> str:
    return f"{ms / 1000:.1f}s" if ms < 60_000 else f"{ms // 60_000}m{(ms % 60_000) / 1000:04.1f}s"


def failure_reason(result) -> str:
    """One line for a failed gate, as the implement table and the task record's error
    show it. A timeout says so, with the limit and how long it actually ran (#364)."""
    name = _field(result, "name", "?")
    if cancelled(result):
        return f"{name} was stopped: the pipeline was interrupted while it ran"
    if timed_out(result):
        limit = _timeout_limit(result)
        elapsed = int(_field(result, "elapsed_ms", 0) or 0)
        return f"{name} timed out after {limit}s (ran {_seconds(elapsed)})"
    return f"{name}: exit {_field(result, 'exit_code')}"


#: The one script the shipped template gates resolve their tools through. Kept as its
#: own constant so the preflight remedy stays in sync with the template.
SETUP_RUNTIME_REMEDY = "bash .dk/scripts/bash/setup-runtime.sh"


def _venv_bound(cmd: str) -> bool:
    """True when this gate's tool resolves through `.dk/.venv` (or `$DK_VENV`) — directly
    (`"${DK_VENV:-.dk/.venv}/bin/pytest"`) or via `gate-changed.sh`.

    `gate-changed.sh` (`templates/scripts/gate-changed.sh`) has NO fallback of its own: it
    resolves its tool at `${DK_VENV:-.dk/.venv}/bin/<tool>` only, full stop. A command that
    runs through it is exactly as venv-bound as one that spells the path out — this used to
    be missed (the substring test only looked for `DK_VENV`/`.dk/.venv` literally), which is
    how the default `ruff`/`mypy` gates — both `gate-changed.sh` gates — fell through to a
    PATH-based check they were never going to actually get resolved by.
    """
    return "DK_VENV" in cmd or ".dk/.venv" in cmd or "gate-changed.sh" in cmd


def _tool_name(cmd: str) -> str | None:
    m = re.search(r"bin/([\w.-]+)", cmd)
    m2 = re.search(r"gate-changed\.sh\s+([\w.-]+)", cmd)
    return (m.group(1) if m else None) or (m2.group(1) if m2 else None)


def project_environment(base: Mapping[str, str]) -> dict[str, str]:
    """`base` without the engine's import paths: the env for a child that runs PROJECT code.

    `dkify distributor run` launches dkd with `PYTHONPATH` = the engine package plus the
    engine's `sys.path`, and lists those same entries as JSON in `DKIFY_ENGINE_PATHS` (see
    `distributor._engine_env`). dkd needs them — it imports the engine in-process — but a
    gate, or an agent's shell tool, is the project's own toolchain: inheriting them put the
    engine's stdlib and site-packages AHEAD of `.dk/.venv`'s own, so a 3.13 mypy died on the
    engine's 3.12 stdlib (`SRE module mismatch`) and a same-version gate could import the
    engine's copy of a library instead of the project's.

    Exactly the listed entries go (compared resolved); any other entry the user had stays,
    and `PYTHONPATH` is deleted when nothing remains. `PYTHONHOME` goes too. With no (or an
    unparseable) `DKIFY_ENGINE_PATHS` the environment is returned unchanged — nothing here
    guesses which entries are the engine's. `DKIFY_ENGINE_PATHS`/`DKIFY_PYTHON` themselves
    are kept, so a descendant that DOES run engine code can rebuild its path from them.

    Mirrored, without importing dkify, by the vendored dkd's `dkd/envscrub.py:project_env`.
    Keep the two in step.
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
    if "PYTHONPATH" in env:
        kept = [p for p in env["PYTHONPATH"].split(os.pathsep) if p and _key(p) not in engine]
        if kept:
            env["PYTHONPATH"] = os.pathsep.join(kept)
        else:
            del env["PYTHONPATH"]
    return env


def gate_venv_dir(root: Path, environment: Mapping[str, str]) -> Path:
    """The venv the gates resolve through: `$DK_VENV` if set, else `<root>/.dk/.venv`.

    A relative DK_VENV resolves against the project root, never the cwd — the same rule
    `setup-runtime.sh` uses to decide where to BUILD it, so the two cannot disagree.
    """
    configured = environment.get("DK_VENV")
    if not configured:
        return Path(root) / ".dk" / ".venv"
    path = Path(configured)
    return path if path.is_absolute() else Path(root) / path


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

    Returns [] when every gate can run. NOTE: unlike `venv_findings` (the stricter check
    `dkify check` uses), this still allows a PATH fallback once the venv itself exists but
    a specific tool inside it doesn't — this function runs before every dispatch (dkd,
    swarm, implement) and a PATH-resolvable tool genuinely does let the gate command run,
    whatever `check` separately has to say about whether that's the RIGHT tool.
    """
    environment = env if env is not None else os.environ
    venv = gate_venv_dir(root, environment)
    out: list[str] = []
    for gate in gates:
        cmd = gate.command
        venv_resolved = _venv_bound(cmd)
        tool = _tool_name(cmd)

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


@dataclass(frozen=True)
class VenvFinding:
    """One venv-bound gate whose tool `dkify check` cannot confirm — no PATH fallback.

    `reason` is `"absent"` (the venv directory itself doesn't exist) or `"missing tool"`
    (the venv exists, but `$venv/bin/<tool>` is not there, or not executable).
    """
    gate: str
    tool: str | None
    reason: Literal["absent", "missing tool"]
    venv: str
    fix: str = SETUP_RUNTIME_REMEDY

    @property
    def message(self) -> str:
        if self.reason == "absent":
            # Unchanged wording (fix round 1 kept it): this is what `preflight` already
            # said, and downstream tooling/tests grep for this exact sentence.
            return (
                f"{self.gate}: resolves its tool through .dk/.venv, which is absent — "
                f"run `{self.fix}`"
            )
        return f"{self.gate}: {self.tool} is not installed in {self.venv} — run `{self.fix}`"


def venv_findings(
    gates: list[GateSpec], root: Path, *, env: dict[str, str] | None = None
) -> list[VenvFinding]:
    """Venv-bound gates (see `_venv_bound`) whose tool `dkify check` cannot confirm.

    Deliberately stricter than `preflight`: NO PATH fallback, ever, for a venv-bound gate.
    `gate-changed.sh` — the ruff/mypy shape — never consults PATH either (it hard-codes
    `${DK_VENV:-.dk/.venv}/bin`), so a same-named tool found elsewhere on PATH is not the
    tool the gate's own command will actually invoke; reporting the gate as fine because
    *something* answers to that name somewhere is exactly the bug this replaces (`check`
    printing "OK gates resolve" against an empty `.dk/.venv`).

    The tool must be an executable FILE at `$venv/bin/<tool>` — present-but-not-executable
    (e.g. a `pip install` interrupted mid-write) counts as missing, not installed.
    """
    environment = env if env is not None else os.environ
    venv_label = environment.get("DK_VENV") or ".dk/.venv"
    venv_dir = gate_venv_dir(root, environment)
    out: list[VenvFinding] = []
    for gate in gates:
        cmd = gate.command
        if not _venv_bound(cmd):
            continue
        tool = _tool_name(cmd)
        if not venv_dir.is_dir():
            out.append(VenvFinding(gate=gate.name, tool=tool, reason="absent", venv=venv_label))
            continue
        if tool is None:
            continue
        candidate = venv_dir / "bin" / tool
        if not (candidate.is_file() and os.access(candidate, os.X_OK)):
            out.append(VenvFinding(gate=gate.name, tool=tool, reason="missing tool", venv=venv_label))
    return out


def run_gate(gate: GateSpec, root: Path, *, env: dict[str, str] | None = None) -> GateResult:
    """Run one gate's command through the shell and judge it.

    The command leads its own session (`agent_process.run`, DKOSPLAT-102), so everything
    it starts is one process group, and dkify owns that group on every exit path: a
    timeout, a stop or an interrupt sends it SIGTERM, a grace period, then SIGKILL, and
    waits until it is confirmed empty; anything the gate leaves behind after a normal
    exit goes the same way; and a watchdog does it if dkify itself is killed.
    `subprocess.run(shell=True)` killed the shell alone, so a timed-out or interrupted
    gate left its test runner and every worker running under init.
    """
    from dkify.runtime import agent_process

    start = time.monotonic()
    try:
        stdout, stderr, returncode, stopped = agent_process.run(
            ["/bin/sh", "-c", gate.command],  # the project's own command, as shell=True ran it
            cwd=str(root), timeout=gate.timeout_s, env=env,
        )
        if stopped:
            from dkify.ledger.store import redact_text

            err = (stderr or "").rstrip()
            return GateResult(
                name=gate.name, command=gate.command, exit_code=EXIT_CANCELLED,
                elapsed_ms=int((time.monotonic() - start) * 1000),
                stdout_tail=redact_text((stdout or "")[-4096:]),
                stderr_tail=redact_text((err[-(4095 - len(CANCELLED_TAIL)):] + "\n" if err else "")
                                        + CANCELLED_TAIL),
            )
        combined = (stdout or "") + "\n" + (stderr or "")
        policy_errors = []
        if returncode == gate.must_exit:
            # ANSI colour stripped first: under FORCE_COLOR, Vitest and pytest print
            # `\x1b[32m6 passed`, and `\b` finds no boundary between `m` and `6`.
            lowered = re.sub(r"\x1b\[[0-9;?]*[ -/]*[@-~]", "", combined).lower()
            for pattern in gate.forbid_output:
                if pattern.lower() in lowered:
                    policy_errors.append(f"forbidden output: {pattern}")
            passed_counts = [int(value) for value in re.findall(r"\b(\d+)\s+passed\b", lowered)]
            skipped_counts = [int(value) for value in re.findall(r"\b(\d+)\s+skipped\b", lowered)]
            if gate.min_tests is not None and sum(passed_counts) < gate.min_tests:
                policy_errors.append(f"only {sum(passed_counts)} test(s) passed; minimum is {gate.min_tests}")
            if gate.max_skips is not None and sum(skipped_counts) > gate.max_skips:
                policy_errors.append(f"{sum(skipped_counts)} skipped test(s); maximum is {gate.max_skips}")
        exit_code = returncode if not policy_errors else 3
        stderr = stderr + (("\n" if stderr else "") + "; ".join(policy_errors) if policy_errors else "")
        # The tails are stored (ledger, telemetry) and shown to the judge: free text, so
        # secret env values come out too. Verdicts above were taken on the raw output.
        from dkify.ledger.store import redact_text

        return GateResult(
            name=gate.name,
            command=gate.command,
            exit_code=exit_code,
            elapsed_ms=int((time.monotonic() - start) * 1000),
            stdout_tail=redact_text(stdout[-4096:]),
            stderr_tail=redact_text(stderr[-4096:]),
        )
    except subprocess.TimeoutExpired as exc:
        # What the gate printed before it was killed is the only clue to where it stalled
        # (#364): keep it. The last line of stderr_tail stays the timeout marker.
        from dkify.ledger.store import redact_text

        def partial(data) -> str:
            if isinstance(data, bytes):
                return data.decode("utf-8", errors="replace")
            return data or ""

        marker = TIMEOUT_TAIL.format(timeout_s=gate.timeout_s)
        err = partial(exc.stderr).rstrip()
        return GateResult(
            name=gate.name,
            command=gate.command,
            exit_code=EXIT_TIMEOUT,
            elapsed_ms=int((time.monotonic() - start) * 1000),
            stdout_tail=redact_text(partial(exc.stdout)[-4096:]),
            stderr_tail=redact_text((err[-(4095 - len(marker)):] + "\n" if err else "") + marker),
        )


def run_all(gates: list[GateSpec], root: Path, *, env: dict[str, str] | None = None,
            budget=None) -> list[GateResult]:
    """Every gate, in order, stopping at the first failure.

    Stopping is deliberate: once `ruff` has failed there is nothing to learn from running
    `pytest` on the same tree, and a task's turnaround is the thing that decides whether
    per-task gating is usable at all.

    Each gate runs inside the machine's gate budget (DKOSPLAT-101, `gate_budget.py`): it
    takes its slots before it starts, its command is told how many it got, and it gives
    them back before the next gate asks. `budget` is a `gate_budget.Budget`; None reads
    the project's settings from `root`. A gate that cannot get a slot raises
    `GateBudgetUnavailable`, carrying the results of the gates that ran before it.
    """
    from dkify.pipeline import gate_budget

    if budget is None:
        budget = gate_budget.Budget.for_project(root)
    base = os.environ if env is None else env
    results: list[GateResult] = []
    for gate in gates:
        try:
            with budget.hold(gate.name, gate.workers) as grant:
                result = run_gate(gate, root, env=grant.env(base))
        except gate_budget.GateBudgetUnavailable as exc:
            exc.results = list(results)
            raise
        results.append(result)
        if result.exit_code != gate.must_exit:
            break
    return results


def passed(gates: list[GateSpec], results: list[GateResult]) -> bool:
    return len(gates) == len(results) and all(
        result.name == gate.name and result.exit_code == gate.must_exit
        for gate, result in zip(gates, results)
    )
