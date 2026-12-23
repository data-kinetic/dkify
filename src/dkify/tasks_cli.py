"""`dkify tasks` and `dkify graph check|waves|blast|path|why`.

Both read the same view (`state.view`), so the table, the waves and the stage report
cannot disagree about which rows are landed, waiting or runnable.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from dkify import emit


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--feature", help="feature name, number or slug (default: the current branch's feature)")


def register(sub) -> None:
    p = sub.add_parser("tasks", help="every row of tasks.md with its state (landed, awaiting_merge, held, waiting, runnable)")
    _common(p)
    p.add_argument("--execution", action="store_true", help="include worker capacity, human rows and recovery holds")
    p.set_defaults(fn=cmd_tasks)

    p = sub.add_parser("graph", help="dependency graph: check, waves, blast radius, critical path, why")
    gsub = p.add_subparsers(dest="graph_action", metavar="<action>", required=True)
    q = gsub.add_parser("check", help="cycles, missing and duplicate ids, sparse declarations, lint (exit 1 on any error)")
    _common(q)
    q.set_defaults(fn=cmd_check)
    q = gsub.add_parser("waves", help="parallel waves of pending rows: no shared files, never across a phase")
    _common(q)
    q.add_argument("--max", type=int, default=None, metavar="N", help="at most N rows per wave (default: config swarm.max_workers)")
    q.add_argument("--stage", nargs="?", type=int, const=0, default=None, metavar="N",
                   help="only the tasks of stage N in stage-status.md (bare --stage: the current stage)")
    q.set_defaults(fn=cmd_waves)
    q = gsub.add_parser("blast", help="rows touching a file (or directory/) and everything that depends on them")
    q.add_argument("file", help="a path, or a directory ending in /")
    _common(q)
    q.set_defaults(fn=cmd_blast)
    q = gsub.add_parser("path", help="the critical path: the longest chain of rows not yet landed")
    _common(q)
    q.add_argument("--all", action="store_true", help="include landed rows")
    q.set_defaults(fn=cmd_path)
    q = gsub.add_parser("why", help="why a row is waiting: its state, dependencies, dependents and conflicts")
    q.add_argument("task", help="task id, e.g. T012")
    _common(q)
    q.set_defaults(fn=cmd_why)


# ----------------------------------------------------------------------------- loading


class _Stop(Exception):
    def __init__(self, code: int):
        self.code = code


def load(args: argparse.Namespace):
    """(project, feature_dir, view) or raise _Stop with the exit code already reported."""
    from dkify import features, paths, state

    project = paths.find_project()
    if project is None:
        emit.event("error", paths.no_project(), log=False)
        raise _Stop(2)
    try:
        feature_dir = features.resolve(project, args.feature)
    except features.FeatureError as exc:
        emit.event("error", str(exc), log=False)
        raise _Stop(2)
    if not state.tasks_path(feature_dir).is_file():
        emit.result({"feature": feature_dir.name, "tasks": [], "reason": "no tasks.md"},
                    f"{feature_dir.name}: no tasks.md yet — /dk-tasks writes one")
        raise _Stop(3)
    try:
        view = state.view(project, feature_dir)
    except state.StateError as exc:
        emit.event("error", str(exc), log=False)
        raise _Stop(2)
    return project, feature_dir, view


def _run(fn, args) -> int:
    try:
        return fn(args, *load(args))
    except _Stop as stop:
        return stop.code


def _short(text: str, width: int) -> str:
    return text if len(text) <= width else text[: width - 1] + "…"


def _table(view, ids: list[str] | None = None) -> list[str]:
    rows = [view.tasks[i] for i in ids] if ids is not None else list(view.tasks.values())
    lines = [f"{'ID':<6} {'STATE':<15} {'PH':>3}  {'DESCRIPTION':<48} WHY"]
    for s in rows:
        phase = "" if s.row.phase is None else str(s.row.phase)
        lines.append(f"{s.id:<6} {s.state:<15} {phase:>3}  {_short(s.row.description, 48):<48} {'; '.join(s.reasons)}".rstrip())
    return lines


def summary(counts: dict) -> str:
    parts = [f"{counts[k]} {k}" for k in ("landed", "awaiting_merge", "runnable", "waiting", "held") if counts[k]]
    return f"{counts['total']} tasks: " + (", ".join(parts) or "none")


# ----------------------------------------------------------------------------- commands


def cmd_tasks(args) -> int:
    return _run(_tasks, args)


def _tasks(args, project: Path, feature_dir: Path, view) -> int:
    counts = view.counts()
    from dkify import gates, swarm

    held = [(m["run"], m["tasks"], swarm.not_verified(m)[0]) for m in swarm.unverified(project, view.feature)]
    merged = gates.merge_unverified(project)
    human = "\n".join([f"{view.feature}", *_table(view), "", summary(counts)]
                      + [f"{', '.join(t)} ticked, but swarm {r} is {line}" for r, t, line in held]
                      + ([merged] if merged else []))
    payload = {**view.as_dict(), "unverified": [{"run": r, "tasks": t} for r, t, _ in held],
               "merge_unverified": merged}
    if getattr(args, "execution", False):
        from dkify import config, state, taskrun

        opened = sorted(taskrun.open_tasks(project))
        cap = config.choice(config.load(project)[0], "swarm.max_workers", 4) or 4
        workers, manual = swarm.worker_wave(view, view.ids(state.RUNNABLE))
        active = [m["run"] for m in swarm.manifests(project)
                  if m.get("feature") == view.feature and m.get("status") in ("prepared", "kept")]
        blocked = bool(opened or active or held or merged or view.graph.cycles() or cap < 1)
        waves = [] if blocked else view.graph.waves(cap, landed=view.landed, pending=set(workers))[0]
        wave = waves[0] if waves else []
        payload["execution"] = {"schema": "dk.execution.v1", "max_workers": cap, "worker_wave": wave,
                                "human": manual, "open_tasks": opened, "active_runs": active, "held": view.ids(state.HELD),
                                "awaiting": view.ids(state.AWAITING), "cycles": view.graph.cycles(),
                                "recovery_runs": [r for r, _, _ in held]}
        human += f"\nworker wave (cap {cap}): {', '.join(wave) or 'none'}; human: {', '.join(manual) or 'none'}"
        if opened:
            human += f"\nopen in this checkout: {', '.join(opened)} — verify or abandon before preparing a wave"
    emit.result(payload, human)
    return 0


def cmd_check(args) -> int:
    return _run(_check, args)


def _check(args, project, feature_dir, view) -> int:
    diagnostics = view.graph.check()
    errors = [d for d in diagnostics if d.severity == "error"]
    lines = [f"{d.severity:<5} {d.code:<22} {('line ' + str(d.line)) if d.line else '':<9} {d.message}".rstrip()
             for d in diagnostics]
    verdict = f"{view.feature}: {len(view.tasks)} rows, {len(errors)} error(s), " \
              f"{sum(d.severity == 'warn' for d in diagnostics)} warning(s)"
    emit.result({"feature": view.feature, "ok": not errors,
                 "diagnostics": [vars(d) for d in diagnostics]}, "\n".join([*lines, verdict]))
    return 1 if errors else 0


def cmd_waves(args) -> int:
    return _run(_waves, args)


def _waves(args, project, feature_dir, view) -> int:
    from dkify import config

    size = args.max
    if size is None:  # a config nobody can read, or a width that is no number, stops here: never a wave of any width
        size = config.choice(config.load(project)[0], "swarm.max_workers", 0) or None
    cycles = view.graph.cycles()
    if cycles:
        text = ["cannot plan waves: dependency cycle"] + ["  " + " → ".join(c) for c in cycles]
        emit.result({"feature": view.feature, "waves": [], "stuck": [], "cycles": cycles}, "\n".join(text))
        return 1
    pending = view.pending
    if args.stage is not None:
        from dkify import stage as stage_mod

        sf = stage_mod.load(feature_dir)
        number = (sf.pointer if sf else None) if args.stage == 0 else args.stage
        if sf is None or number is None:
            emit.event("error", f"--stage: {feature_dir.name} has no stage-status.md with a current stage pointer", log=False)
            return 2
        try:
            chosen = sf.stage(number)
        except stage_mod.StageError:
            chosen = None
        if chosen is None:
            emit.event("error", f"--stage: {feature_dir.name} has no Stage {number}", log=False)
            return 2
        pending = {t for t in pending if chosen.contains(t)}
    waves, stuck = view.graph.waves(size, landed=view.landed, pending=pending)
    payload = {
        "feature": view.feature, "max": size,
        "waves": [{"wave": n, "tasks": [{"id": t, "description": view.tasks[t].row.description,
                                          "files": view.tasks[t].row.files} for t in wave]}
                  for n, wave in enumerate(waves, 1)],
        "stuck": [{"id": t, "reasons": view.tasks[t].reasons} for t in stuck],
        "awaiting_merge": view.ids("awaiting_merge"),
        "held": [{"id": t, "reasons": view.tasks[t].reasons} for t in view.ids("held")],
    }
    lines = [f"{view.feature}: {len(waves)} wave(s)" + (f", at most {size} per wave" if size else "")]
    for n, wave in enumerate(waves, 1):
        lines.append(f"wave {n}: " + ", ".join(wave))
    if stuck:
        lines.append("never ready:")
        lines += [f"  {t}: {'; '.join(view.tasks[t].reasons)}" for t in stuck]
    if payload["awaiting_merge"]:
        lines.append("awaiting merge: " + ", ".join(payload["awaiting_merge"]))
    emit.result(payload, "\n".join(lines))
    return 0


def cmd_blast(args) -> int:
    return _run(_blast, args)


def _blast(args, project, feature_dir, view) -> int:
    found = view.graph.blast(args.file)
    found["feature"] = view.feature
    found["states"] = {t: view.tasks[t].state for t in found["tasks"]}
    if not found["tasks"]:
        human = f"no row touches {args.file}"
    else:
        human = "\n".join([f"{args.file}: {len(found['direct'])} row(s) touch it, "
                           f"{len(found['dependents'])} depend on them",
                           *(f"  {t:<6} {'touches' if t in found['direct'] else 'depends':<8} {view.tasks[t].state}"
                             for t in found["tasks"])])
    emit.result(found, human)
    return 0


def cmd_path(args) -> int:
    return _run(_path, args)


def _path(args, project, feature_dir, view) -> int:
    if view.graph.cycles():
        emit.result({"feature": view.feature, "path": [], "cycles": view.graph.cycles()},
                    "no critical path: the graph has a cycle (dkify graph check)")
        return 1
    chain = view.graph.critical_path(frozenset() if args.all else view.landed)
    payload = {"feature": view.feature, "path": chain, "length": len(chain), "remaining_only": not args.all,
               "states": {t: view.tasks[t].state for t in chain}}
    human = (f"critical path ({len(chain)}): " + " → ".join(chain)) if chain else "nothing left on the critical path"
    emit.result(payload, human)
    return 0


def cmd_why(args) -> int:
    return _run(_why, args)


def _why(args, project, feature_dir, view) -> int:
    task = args.task.upper()
    if task not in view.tasks:
        emit.event("error", f"{task} is not a row of {view.feature}/tasks.md", log=False)
        return 2
    s = view.tasks[task]
    info = view.graph.why(task)
    for dep in info["depends_on"]:
        dep["state"] = view.tasks[dep["dep"]].state
    payload = {"feature": view.feature, **info, "state": s.state, "reasons": s.reasons}
    lines = [f"{task} — {s.row.description}", f"state: {s.state}" + (f" — {'; '.join(s.reasons)}" if s.reasons else "")]
    declared = [d for d in info["depends_on"] if d["source"] == "declared"]
    inferred = [d for d in info["depends_on"] if d["source"] == "inferred"]
    for d in declared:
        lines.append(f"  needs {d['dep']} ({d['state']})")
    if inferred:
        lines.append(f"  {inferred[0]['why']}: {len(inferred)} row(s), "
                     f"{sum(d['state'] != 'landed' for d in inferred)} not landed")
    if info["dependents"]:
        lines.append("  unblocks: " + ", ".join(info["dependents"]))
    for c in info["conflicts"]:
        lines.append(f"  conflicts with {c['task']} over {c['file']}")
    emit.result(payload, "\n".join(lines))
    return 0
