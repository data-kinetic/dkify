"""`dkify workflow plan|run`.

`<dir>/workflow.yaml` declares ordered `steps:` against `dk.app-workflow.v1`. A step names a lane
(`fast`, `mid`, `premium`, `judge`) and optionally a plugin step kind (`kind: "<plugin>.<kind>"`).
`plan` validates the file, resolves every step's lane to one configured agent and its pinned model,
resolves every kind an installed plugin declares, and prints the order. `run` executes every step
in declared order — a prompt step dispatches its `task` on the lane's agent, then runs its `gate` in
the project directory — and records one row per step plus the executor build in
`.dk/runs/<run_id>/workflow.json`. Later steps are recorded `skipped` after a failed `stop` step.
`run --dry-run` performs the same validation and writes nothing; `run --stub` walks the gates only,
calling no model.

Gates run in the project directory the workflow belongs to (the directory itself when it is not
inside a project), which is also where `.dk/runs/` is written: a gate like `test -d .dk` asks about
the project, not about the directory that holds workflow.yaml.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import os
import json
import re
import time
from dataclasses import dataclass, replace
from pathlib import Path

from dkify import (
    __version__,
    build_receipt,
    build_sha,
    config,
    emit,
    install,
    lane,
    paths,
    proc,
    runlog,
    stepkind,
)

FILE = "workflow.yaml"
RECORD = "workflow.json"
AGENTS = ("fast", "mid", "premium", "judge")
ON_FAILURE = ("stop", "continue", "retry")
_NAME = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")
_VERSION = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
                      r"(-[0-9A-Za-z-]+(\.[0-9A-Za-z-]+)*)?$")
_KIND = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*\.[a-z][a-z0-9]*(-[a-z0-9]+)*$")
_TOP_KEYS = frozenset({"$schema", "name", "version", "steps"})
_STEP_KEYS = frozenset({"id", "agent", "kind", "task", "inputs", "gate", "on_failure", "budget"})


class WorkflowError(ValueError):
    """Every problem with a workflow file, each message naming the step where it belongs."""

    def __init__(self, problems: list[str]):
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


@dataclass(frozen=True, slots=True)
class Step:
    id: str
    agent: str
    task: str
    inputs: tuple[str, ...]
    gate: str
    on_failure: str
    kind: str | None = None  # "<plugin>.<kind>"; absent means a prompt step on the lane
    budget: dict[str, float] | None = None


@dataclass(frozen=True, slots=True)
class Workflow:
    name: str
    version: str
    steps: tuple[Step, ...]


@dataclass(frozen=True, slots=True)
class Planned:
    """One step with what it resolved to: its lane, its kind, and the inputs the kind accepted."""

    step: Step
    lane: lane.Lane
    kind: stepkind.Kind | None = None
    inputs: dict[str, str] | None = None


def _q(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def validate(doc: object) -> tuple[Workflow | None, list[str]]:
    """The document against dk.app-workflow.v1, or every problem found. Never stops at the first."""
    if not isinstance(doc, dict):
        return None, [f"{FILE} must be a mapping of name, version and steps"]
    problems: list[str] = []
    for key in doc:
        if key not in _TOP_KEYS:
            problems.append(f"{FILE} has unknown key {_q(key)}")
    name = doc.get("name")
    if name is None:
        problems.append(f"{FILE} has no name")
    elif not isinstance(name, str) or not _NAME.match(name):
        problems.append(f"name {_q(name)} must be a lowercase slug")
    version = doc.get("version")
    if version is None:
        problems.append(f"{FILE} has no version")
    elif not isinstance(version, str) or not _VERSION.match(version):
        problems.append(f"version {_q(version)} is not strict semver")
    raw_steps = doc.get("steps")
    if raw_steps is None:
        problems.append(f"{FILE} has no steps")
        return None, problems
    if not isinstance(raw_steps, list):
        problems.append(f"{FILE} steps must be a list")
        return None, problems
    if not raw_steps:
        problems.append(f"{FILE} has no steps")
    steps: list[Step] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_steps, 1):
        if not isinstance(raw, dict):
            problems.append(f"step {index} must be a mapping")
            continue
        step_id = raw.get("id")
        if not isinstance(step_id, str) or not _NAME.match(step_id):
            problems.append(f"step {index} has no id" if step_id is None
                            else f"step {index} has an invalid id {_q(step_id)}")
            continue  # every later message names the step, and this one has no name to use
        if step_id in seen:
            problems.append(f"duplicate step id {_q(step_id)}")
            continue
        seen.add(step_id)
        before = len(problems)
        label = f"step {_q(step_id)}"
        for key in raw:
            if key not in _STEP_KEYS:
                problems.append(f"{label} has unknown key {_q(key)}")
        agent = raw.get("agent")
        if agent is None:
            problems.append(f"{label} has no agent")
        elif agent not in AGENTS:
            problems.append(f"{label} has unknown agent {_q(agent)}")
        kind = raw.get("kind")
        if kind is not None and (not isinstance(kind, str) or not _KIND.match(kind)):
            problems.append(f"{label} has an invalid kind {_q(kind)} "
                            "(must be <plugin>.<kind>, both lowercase slugs)")
        task = raw.get("task")
        if not isinstance(task, str) or not task.strip():
            problems.append(f"{label} has no task")
        inputs = raw.get("inputs")
        if not isinstance(inputs, list) or not all(isinstance(item, str) for item in inputs):
            problems.append(f"{label} needs inputs as a list of strings")
        gate = raw.get("gate")
        if not isinstance(gate, str) or not gate.strip():
            problems.append(f"{label} has no gate")
        on_failure = raw.get("on_failure")
        if on_failure is None:
            problems.append(f"{label} has no on_failure")
        elif on_failure not in ON_FAILURE:
            problems.append(f"{label} has unknown on_failure {_q(on_failure)}")
        budget = raw.get("budget")
        if budget is not None:
            minutes = budget.get("minutes") if isinstance(budget, dict) else None
            if not isinstance(budget, dict) or set(budget) != {"minutes"}:
                problems.append(f"{label} budget needs only minutes")
            elif isinstance(minutes, bool) or not isinstance(minutes, (int, float)) or minutes <= 0:
                problems.append(f"{label} budget.minutes must be a positive number")
        if len(problems) == before:
            steps.append(Step(id=step_id, agent=agent, task=task, inputs=tuple(inputs), gate=gate,
                              on_failure=on_failure, kind=kind, budget=budget))
    if problems:
        return None, problems
    return Workflow(name=name, version=version, steps=tuple(steps)), []


def load(directory: Path) -> Workflow:
    """`directory/workflow.yaml`, parsed and validated; WorkflowError names every problem."""
    from dkify import validate as validate_module

    if not directory.is_dir():
        raise WorkflowError([f"{directory} is not a directory"])
    doc, problems = validate_module.read_yaml(directory / FILE, FILE)
    if problems:
        raise WorkflowError([f"{FILE}: {problem.message}" for problem in problems])
    workflow, problems = validate(doc)
    if problems:
        raise WorkflowError(problems)
    assert workflow is not None  # validate returns one exactly when it returns no problems
    return workflow


def planned(project: Path, workflow: Workflow) -> tuple[list[Planned], list[str]]:
    """Each step's lane, model, kind and accepted inputs, or every reason it cannot run.

    An unpinned lane, an uninstalled or unreadable plugin and an unknown kind all land here, before
    anything runs, and each message names the step and the lane or plugin that is missing.
    """
    cfg, _origin = config.load(project)
    kinds = stepkind.index(project)
    problems = list(kinds.problems)
    out: list[Planned] = []
    for step in workflow.steps:
        label = f'step {_q(step.id)}'
        resolved = lane.resolve(cfg, step.agent)
        if resolved is None:
            problems.append(f'{label}: lane {_q(step.agent)} has no model pinned for any '
                            f"configured agent ({', '.join(lane.agents(cfg))})")
            continue
        if step.kind is None:
            out.append(Planned(step=step, lane=resolved))
            continue
        found, why = stepkind.resolve(kinds, step.kind)
        if found is None:
            problems.append(f"{label}: {why}")
            continue
        mapping, refused = stepkind.inputs_for(found, list(step.inputs))
        problems += [f"{label}: {problem}" for problem in refused]
        if mapping is not None:
            out.append(Planned(step=step, lane=resolved, kind=found, inputs=mapping))
    return out, problems


def _runner_problems(steps: list[Planned]) -> list[str]:
    """Every prompt step whose lane's agent binary is not on PATH: refused before any dispatch."""
    problems = []
    for item in steps:
        if item.kind is None and not lane.available(item.lane):
            problems.append(f'step {_q(item.step.id)}: lane {_q(item.lane.name)} runs '
                            f"{item.lane.agent}, which is not on PATH")
    return problems


def plan_lines(steps: list[Planned]) -> list[str]:
    """One line per step, in declared order, naming what each resolved to."""
    lines = []
    for index, item in enumerate(steps, 1):
        line = f"{index}. {item.step.id} — {item.lane.name}/{item.lane.agent} ({item.lane.model})"
        if item.kind is not None:
            line += f" — kind {item.kind.name}"
        lines.append(f"{line} — task {item.step.task} — gate {item.step.gate}")
    return lines


def as_data(workflow: Workflow, steps: list[Planned]) -> dict:
    return {
        "name": workflow.name,
        "version": workflow.version,
        "steps": [{"index": index, "id": item.step.id, "agent": item.lane.name,
                   "provider": item.lane.agent, "model": item.lane.model,
                   "kind": item.kind.name if item.kind else None,
                   "plugin": item.kind.plugin if item.kind else None,
                   "task": item.step.task, "inputs": list(item.step.inputs),
                   "gate": item.step.gate, "on_failure": item.step.on_failure,
                   "budget": item.step.budget}
                  for index, item in enumerate(steps, 1)],
    }


def _fail(exc: WorkflowError) -> int:
    for problem in exc.problems:
        emit.event("error", problem, log=False)
    return 1


def cmd_plan(args: argparse.Namespace) -> int:
    directory = Path(args.directory)
    try:
        workflow = load(directory)
    except WorkflowError as exc:
        return _fail(exc)
    project = paths.find_project(directory) or directory
    steps, problems = planned(project, workflow)
    if problems:
        return _fail(WorkflowError(problems))
    emit.result(as_data(workflow, steps), "\n".join(plan_lines(steps)))
    return 0


def _row(item: Planned, *, state: str, exit_code: int | None, seconds: float,
         attempts: int = 1, reason: str | None = None) -> dict:
    """One record row: the resolved lane, the kind, what happened, and why it failed."""
    return {"step": item.step.id, "state": state, "exit": exit_code, "seconds": seconds,
            "agent": item.lane.agent, "model": item.lane.model,
            "kind": item.kind.name if item.kind is not None else None,
            "attempts": attempts, "reason": reason}


def _executor() -> dict:
    """The build that ran it: dkify's version and, when the build is stamped, its sha and ref."""
    receipt = build_receipt() or {}
    return {"dkify": __version__, "sha": build_sha(), "ref": receipt.get("ref")}


def _budget(item: Planned) -> float | None:
    """The step's wall-clock cap in seconds, or None when it declares no budget."""
    minutes = (item.step.budget or {}).get("minutes")
    return float(minutes) * 60 if isinstance(minutes, (int, float)) else None


def _left(deadline: float | None) -> float | None:
    """Seconds left before `deadline`; None when the step has no budget."""
    return None if deadline is None else deadline - time.monotonic()


def _gate(project: Path, command: str, timeout: float | None = None) -> tuple[int, float, bool]:
    """Run the step's gate in the project directory as its own session; a breach ends its group."""
    started = time.monotonic()
    code, _out, _err, late = proc.run(command, cwd=project, timeout=timeout, stdout=None,
                                      stderr=None)
    return code, round(time.monotonic() - started, 3), late


def _prompt_step(project: Path, item: Planned) -> tuple[dict, str]:
    """Dispatch the task on the lane's agent, then run the gate, all inside the step's budget."""
    budget = _budget(item)
    deadline = None if budget is None else time.monotonic() + budget
    result = lane.dispatch(item.lane, item.step.task, cwd=project, timeout=budget)
    if result.timed_out:
        return (_row(item, state="failed", exit_code=result.exit, seconds=result.seconds,
                     reason="budget"),
                "the agent ran out of its budget")
    if result.exit != 0:
        return (_row(item, state="failed", exit_code=result.exit, seconds=result.seconds,
                     reason="runner"),
                f"the agent exited {result.exit}")
    remaining = _left(deadline)
    if remaining is not None and remaining <= 0:
        return (_row(item, state="failed", exit_code=None, seconds=result.seconds,
                     reason="budget"),
                "the budget was spent before the gate")
    exit_code, gate_seconds, late = _gate(project, item.step.gate, timeout=remaining)
    seconds = round(result.seconds + gate_seconds, 3)
    if late:
        return (_row(item, state="failed", exit_code=exit_code, seconds=seconds, reason="budget"),
                "the gate ran out of the step's budget")
    if exit_code != 0:
        return (_row(item, state="failed", exit_code=exit_code, seconds=seconds, reason="gate"),
                f"the gate exited {exit_code}")
    return _row(item, state="ran", exit_code=0, seconds=seconds), ""


def _kind_step(project: Path, item: Planned) -> tuple[dict, str]:
    """Run the kind in the plugin's runtime, then its gate, inside the step's budget."""
    found = item.kind
    assert found is not None  # only a kind step is dispatched here
    budget = _budget(item)
    deadline = None if budget is None else time.monotonic() + budget
    started = time.monotonic()
    outcome, _line = install.plugin_kind(project, found.plugin, found.kind,
                                         list(item.step.inputs), timeout=budget)
    seconds = round(time.monotonic() - started, 3)
    if outcome.state != "ran":
        return (_row(item, state="failed", exit_code=outcome.exit, seconds=seconds,
                     reason=outcome.reason or "output"),
                outcome.detail)
    remaining = _left(deadline)
    if remaining is not None and remaining <= 0:
        return (_row(item, state="failed", exit_code=None, seconds=seconds, reason="budget"),
                "the budget was spent before the gate")
    exit_code, gate_seconds, late = _gate(project, item.step.gate, timeout=remaining)
    seconds = round(seconds + gate_seconds, 3)
    if late:
        return (_row(item, state="failed", exit_code=exit_code, seconds=seconds, reason="budget"),
                "the gate ran out of the step's budget")
    if exit_code != 0:
        return (_row(item, state="failed", exit_code=exit_code, seconds=seconds, reason="gate"),
                f"the gate exited {exit_code}")
    return _row(item, state="ran", exit_code=0, seconds=seconds), ""


def _execute_step(project: Path, item: Planned) -> tuple[dict, str]:
    """Whichever kind of step this is: a prompt step's lane, or a plugin's runtime."""
    return _kind_step(project, item) if item.kind is not None else _prompt_step(project, item)


def _stub_step(project: Path, item: Planned) -> tuple[dict, str]:
    """`--stub`: the gate and nothing else, so no model is called."""
    exit_code, seconds, late = _gate(project, item.step.gate, timeout=_budget(item))
    if late:
        return (_row(item, state="failed", exit_code=exit_code, seconds=seconds, reason="budget"),
                "the gate ran out of the step's budget")
    if exit_code != 0:
        return (_row(item, state="failed", exit_code=exit_code, seconds=seconds, reason="gate"),
                f"the gate exited {exit_code}")
    return _row(item, state="ran", exit_code=0, seconds=seconds), ""


def _one_step(project: Path, item: Planned, execute, before) -> tuple[dict, str]:
    """A known gate failure can retry once, sharing the original wall-clock budget."""
    budget = _budget(item)
    deadline = time.monotonic() + budget if budget is not None else None
    for attempt in (1, 2):
        before(item, attempt)
        remaining = _left(deadline)
        if remaining is not None:
            if remaining <= 0:
                return (_row(item, state="failed", exit_code=None, seconds=budget, attempts=attempt - 1,
                             reason="budget"), "step budget exhausted")
            item = replace(item, step=replace(item.step, budget={**item.step.budget, "minutes": remaining / 60}))
        row, why = execute(project, item)
        if attempt == 2:
            row.update(attempts=2, seconds=round(spent + row["seconds"], 3))
            return row, f"still failing after a retry: {why}" if why else ""
        if row["state"] != "failed" or row["reason"] != "gate" or item.step.on_failure != "retry":
            return row, why
        spent = row["seconds"]


def _walk(project: Path, steps: list[Planned], execute, rows=None, save=None) -> list[dict]:
    rows = [] if rows is None else rows

    def before(item, attempt):
        if save:
            save(rows, {"step": item.step.id, "attempt": attempt})

    stopped = any(r["state"] == "failed" and s.step.on_failure != "continue" for r, s in zip(rows, steps))
    for index, item in enumerate(steps[len(rows):], len(rows) + 1):
        if stopped:
            rows.append(_row(item, state="skipped", exit_code=None, seconds=0.0, attempts=0))
            emit.say(f"{index}. {item.step.id} — skipped")
        else:
            row, why = _one_step(project, item, execute, before)
            rows.append(row)
            detail = f" — {why}" if why else f" (exit {row['exit']}, {row['seconds']}s)"
            emit.say(f"{index}. {item.step.id} — {row['state']}{detail}")
            stopped = row["state"] == "failed" and item.step.on_failure != "continue"
        if save:
            save(rows, None)
    return rows


def _execute(project: Path, steps: list[Planned]) -> list[dict]:
    """Every step dispatched as declared; a failed `stop` step leaves the rest `skipped`."""
    return _walk(project, steps, _execute_step)


def _walk_gates(project: Path, steps: list[Planned]) -> list[dict]:
    """`--stub`: each gate and nothing else, recorded in the same rows a real run writes."""
    return _walk(project, steps, _stub_step)


def _journal(project, workflow, steps, executor, stub, resume):
    run_id = resume if resume is not None else runlog.new_run_id()
    if not re.fullmatch(r"[0-9]{8}T[0-9]{6}-[0-9a-f]{6}", run_id):
        raise WorkflowError(["invalid workflow run id"])
    path = runlog.runs_dir(project) / run_id / RECORD
    if resume is not None and not path.is_file():
        raise WorkflowError(["no workflow record for this run"])
    path.parent.mkdir(parents=True, exist_ok=True)
    identity = {"plan": as_data(workflow, steps), "executor": executor, "stub": stub,
                "head": paths.git(project, "rev-parse", "HEAD") or ""}
    fingerprint = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()

    def save(rows, current):
        runlog.write_json(path, {"run_id": run_id, "workflow": workflow.name, "executor": executor,
                                 "fingerprint": fingerprint, "in_flight": current, "steps": rows})
        with path.open("rb") as stream:
            os.fsync(stream.fileno())
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    with path.with_suffix(".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise WorkflowError(["workflow run already active"]) from None
        rows = []
        if resume is not None:
            try:
                prior = json.loads(path.read_text())
                rows = prior["steps"]
                if (prior["run_id"] != run_id or prior["fingerprint"] != fingerprint
                        or [r["step"] for r in rows] != [s.step.id for s in steps[:len(rows)]]
                        or any(r["state"] not in ("ran", "failed", "skipped") for r in rows)):
                    raise WorkflowError(["workflow identity or completed prefix changed"])
                if prior["in_flight"] is not None:
                    raise WorkflowError(["uncertain step: reconcile its effects before any retry"])
            except (KeyError, TypeError, json.JSONDecodeError):
                raise WorkflowError(["invalid or legacy workflow journal"]) from None
        elif path.exists():
            raise WorkflowError(["workflow id already exists"])
        save(rows, None)
        return run_id, path, _walk(project, steps, _stub_step if stub else _execute_step, rows, save)


def cmd_run(args: argparse.Namespace) -> int:
    directory = Path(args.directory)
    try:
        workflow = load(directory)
    except WorkflowError as exc:
        return _fail(exc)
    project = paths.find_project(directory) or directory  # gates and .dk/runs belong to the project
    steps, problems = planned(project, workflow)
    if not args.stub:  # a stub walks gates only, so no agent binary is needed
        problems += _runner_problems(steps)  # fail closed before the first dispatch, dry run included
    if problems:
        return _fail(WorkflowError(problems))
    if args.dry_run:
        emit.result({"dry_run": True, "workflow": workflow.name,
                     "steps": as_data(workflow, steps)["steps"]},
                    "\n".join(plan_lines(steps)))
        return 0
    executor = _executor()
    try:
        run_id, path, rows = _journal(project, workflow, steps, executor, args.stub, getattr(args, "resume", None))
    except WorkflowError as exc:
        return _fail(exc)
    failed = sum(1 for row in rows if row["state"] == "failed")
    emit.result({"run_id": run_id, "path": str(path), "executor": executor, "steps": rows},
                f"workflow {workflow.name}: {len(rows)} step(s), {failed} failed — {path}")
    return 1 if failed else 0


def cmd_workflow(args: argparse.Namespace) -> int:
    return cmd_plan(args) if args.workflow_action == "plan" else cmd_run(args)


def register(sub) -> None:
    p = sub.add_parser("workflow", help="plan and stub-run a workflow.yaml (dk.app-workflow.v1)")
    ws = p.add_subparsers(dest="workflow_action", metavar="<action>", required=True)
    pl = ws.add_parser("plan", help="validate <dir>/workflow.yaml and print the ordered plan")
    pl.add_argument("directory", metavar="DIR", help="the workflow directory holding workflow.yaml")
    rn = ws.add_parser("run", help="walk the steps in order; --stub runs only the gates")
    rn.add_argument("directory", metavar="DIR", help="the workflow directory holding workflow.yaml")
    rn.add_argument("--resume", metavar="RUN", help="resume a matching workflow at a settled step boundary")
    rn.add_argument("--stub", action="store_true",
                    help="run each gate and record the walk; no model is called")
    rn.add_argument("--dry-run", action="store_true",
                    help="validate lanes and kinds, print the plan, and write no record")
    for sp in (pl, rn):
        sp.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help="emit NDJSON")
    p.set_defaults(fn=cmd_workflow)
