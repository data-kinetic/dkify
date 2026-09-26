"""Which lane a task's attempt runs on, and why (#414). One path for the engine.

Before 3.0 the engine honoured a row's `[model:]` marker only through `.dk/routing.yaml`:
without a routing policy the first attempt ran whatever the agent CLI defaulted to, so
every lane `/dk-allocate` wrote was silently ignored and escalation climbed from a model
that never ran. dkd honoured markers on every run. Now both agree:

  1. `override`   — `--force-model` (or its deprecated spelling `--model`): every task, pinned;
  2. `escalation` — a retry's rung, chosen by `dkify.pipeline.escalation`;
  3. `marker`     — the row's `[model:<lane>]`;
  4. `routing`    — `/dk-allocate`'s recommendation (`tasks.routing.json`), or the lane a
                    `.dk/routing.yaml` policy selects when the row names none;
  5. `default`    — none of the above: the agent CLI's own default model.

Routing's candidate/allow rules still apply whenever a policy exists: the chosen lane is
routed as the row's marker, so a lane the policy does not list for the agent is refused
there, loudly. A lane that does not resolve for the configured agent is an ERROR here —
never a silent fall-through to the agent's default, which would attribute a run, its cost
and its review verdict to a model that did not do the work.

The lane and its source are recorded on the Run (`model_alias`, `model_source`) and shown
by `dkify implement status`. Pre-3.0 names (`sonnet`, `impl-mid`) are read as their lane.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

#: The values `Run.model_source` takes, most explicit first.
SOURCES = ("override", "escalation", "marker", "routing", "default")


class ModelResolutionError(RuntimeError):
    """A lane the configured agent cannot run. Raised before anything is spent."""


@dataclass(frozen=True)
class RowLanes:
    """The lanes one tasks.md row names, each canonical (`sonnet` -> `mid`)."""

    kind: str | None = None
    marker: str | None = None          # `[model:<lane>]`
    recommendation: str | None = None  # `/dk-allocate`'s tasks.routing.json entry
    fallback: str | None = None        # `[fallback:<lane>]`, else the sidecar's


@dataclass(frozen=True)
class ModelChoice:
    alias: str | None
    source: str
    #: Set when the row's marker was ignored (a dkd-only alias the engine cannot run).
    warning: str | None = None


def _lanes():
    from dkify.pipeline.retry_policy import lanes

    return lanes()


def row_lanes(project_root: Path, feature: str, task_id: str) -> RowLanes:
    """The row's kind and lanes, read the way dkd reads them — the packaged `dkd/tasks.py`
    `load_tasks_md`, sidecar included. An unreadable row names nothing."""
    from dkify.pipeline.retry_policy import packaged_dkd_module

    path = Path(project_root) / ".dk" / "specs" / feature / "tasks.md"
    try:
        rows = packaged_dkd_module("tasks").load_tasks_md(path, feature=feature)
    except Exception:  # noqa: BLE001 — an unreadable row is "no lane", never a crash
        return RowLanes()
    canonical = _lanes().canonical
    for row in rows:
        if row.task_id == task_id:
            return RowLanes(kind=row.kind, marker=canonical(row.model_marker),
                            recommendation=canonical(row.model_recommendation),
                            fallback=canonical(getattr(row, "fallback_marker", None)))
    return RowLanes()


def choose(project_root: Path, *, feature: str, task_id: str, model: str | None,
           retry_marker: str | None = None) -> ModelChoice:
    """The lane this attempt runs on before routing, and its source (see module doc).
    `model` is the caller's lane (an override, or — with `retry_marker` — a retry's rung);
    `project_root` is where the row is read (the main checkout, not a task worktree)."""
    canonical = _lanes().canonical
    if model:
        return ModelChoice(canonical(model), "escalation" if retry_marker else "override")
    row = row_lanes(project_root, feature, task_id)
    warning = None
    marker = row.marker
    if marker and dkd_only(marker, project_root):
        warning = dkd_only_warning(task_id, marker)
        marker = None
    if marker:
        return ModelChoice(marker, "marker")
    if row.recommendation and not dkd_only(row.recommendation, project_root):
        return ModelChoice(row.recommendation, "routing", warning)
    return ModelChoice(None, "default", warning)


def dkd_only(name: str, project_root: Path) -> bool:
    """A name the ENGINE cannot run but that is not a mistake: an alias of dkd's alone —
    one dkd's registry (distributor.yaml's own `models:`) defines, or one an earlier
    release shipped there (`RETIRED_DKD_ALIASES`) — that is neither a lane nor an alias
    `.dk/models.yaml` maps. A tasks.md allocated under 2.x carries them (#414 review 3)."""
    from dkify.agents.models import dkd_roster, lane_key, load_models

    L = _lanes()
    if L.canonical(name) in L.LANES or lane_key(load_models(project_root), name) is not None:
        return False
    if name in L.RETIRED_DKD_ALIASES:
        return True
    try:
        return name in dkd_roster(project_root)[0]
    except Exception:  # noqa: BLE001 — an unreadable roster names nothing
        return False


def dkd_only_warning(task_id: str, name: str) -> str:
    lane = _lanes().RETIRED_DKD_ALIASES.get(name)
    use = f"[model:{lane}]" if lane else "a lane (" + ", ".join(_lanes().IMPLEMENTER_LANES) + ")"
    return (f"{task_id}: [model:{name}] is a dkd alias the engine cannot run; ignored here, "
            f"as before 3.0 (dkd still honours it). Use {use} to allocate it on both paths.")


_WARNED: set[tuple[str, str]] = set()


def warn_once(warning: str | None) -> None:
    """Print a marker warning to stderr once per process (preflight and the task both see it)."""
    import sys

    if not warning or (warning, "") in _WARNED:
        return
    _WARNED.add((warning, ""))
    sys.stderr.write(f"dkify: {warning}\n")


def unresolvable(alias: str, agent: str, project_root: Path) -> str | None:
    """Why `agent` cannot run `alias`, or None when it can (or the agent has no lane map:
    dkd resolves its own registry, and an unknown agent is refused elsewhere)."""
    from dkify.agents import INTEGRATIONS
    from dkify.agents.models import (
        MODELS_REL,
        UnknownAlias,
        lane_key,
        load_models,
        resolve,
    )

    if agent not in INTEGRATIONS:
        return None
    models = load_models(project_root)
    if lane_key(models, alias) is None:
        lanes = ", ".join(_lanes().IMPLEMENTER_LANES)
        extra = sorted(k for k in models if _lanes().canonical(k) not in _lanes().LANES)
        return (f"{alias!r} is not a model lane. Valid lanes: {lanes}"
                + (f" (or this project's own alias: {', '.join(extra)})" if extra else "")
                + f". Fix the row's marker, or define {alias!r} in {MODELS_REL}.")
    try:
        resolve(alias, agent, project_root)
    except UnknownAlias:
        return (f"lane {alias!r} does not resolve for agent {agent!r}: {MODELS_REL} has no "
                f"`{agent}` mapping for it. Map it there (a `{agent}:` column on the lane's "
                f"row), or run the task on another lane (`--force-model <lane>`).")
    except Exception as exc:  # noqa: BLE001 — e.g. a malformed goose provider block
        return f"lane {alias!r} does not resolve for agent {agent!r}: {exc}"
    return None


def require_resolvable(alias: str | None, agent: str, project_root: Path, *,
                       what: str) -> None:
    if alias is None:
        return
    why = unresolvable(alias, agent, project_root)
    if why:
        raise ModelResolutionError(f"{what}: {why}")


def preflight(project_root: Path, *, feature: str, task_ids: list[str], agent: str,
              force_model: str | None = None, escalate_to: str | None = None) -> None:
    """Refuse a run whose lanes the agent cannot resolve, BEFORE the first dispatch.

    Every first-attempt lane (the override, else each row's marker or recommendation) and
    the operator's `--escalate-to`. A row's `[fallback:]` is checked when it is used: an
    unusable fallback stops that task's escalation with the reason recorded, it never
    aborts a batch."""
    problems: list[str] = []
    if force_model:
        why = unresolvable(_lanes().canonical(force_model), agent, project_root)
        if why:
            raise ModelResolutionError(f"--force-model: {why}")
    if escalate_to:
        why = unresolvable(_lanes().canonical(escalate_to), agent, project_root)
        if why:
            raise ModelResolutionError(f"--escalate-to: {why}")
    if force_model:
        return
    for task_id in task_ids:
        choice = choose(project_root, feature=feature, task_id=task_id, model=None)
        warn_once(choice.warning)
        if choice.alias is None:
            continue
        why = unresolvable(choice.alias, agent, project_root)
        if why:
            where = "[model:] marker" if choice.source == "marker" else "allocated lane"
            problems.append(f"{task_id} ({where}): {why}")
    if problems:
        raise ModelResolutionError("cannot run these tasks on " + agent + ":\n  "
                                   + "\n  ".join(problems))
