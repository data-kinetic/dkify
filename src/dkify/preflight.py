"""`dkify preflight`: single-process repo health check and board sync.

Runs intent shape checks, intent sweep (dry-run or `--write`), board rendering (`.dk/intents/STATUS.md`
with `--write`), feature task-graph checks, and `dkify check` legs in one invocation so agents and
humans pay Python startup and git discovery once instead of four or five times.

Unlike `dkify intent sweep` (which exits 1 when statuses drift or change), `preflight --write`
exits 0 when every gate is green and all updates succeed, so it composes cleanly in `&&` chains.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from dkify import emit, paths


def run(project: Path, *, write: bool = False, run_check: bool = True, github: bool = False) -> dict:
    """Execute all preflight sections in one process and return structured results."""
    from dkify import check as check_mod
    from dkify import features, graph, intent, intent_sweep, tasks

    t0 = time.perf_counter()

    # 1. Intent shape checks (all non-superseded intents)
    intent_dir = project / ".dk" / "intents"
    intent_files = sorted(intent_dir.glob("0*.md")) if intent_dir.is_dir() else []
    intent_results: list[dict] = []
    intent_failures: list[dict] = []
    for path in intent_files:
        try:
            doc = intent.Document(path)
        except intent.IntentError as exc:
            entry = {"intent": path.stem, "ok": False, "violation": {"code": "intent.read", "line": 1, "message": str(exc), "fix": ""}}
            intent_results.append(entry)
            intent_failures.append(entry)
            continue
        if str(doc.meta.get("status") or "") == "superseded":
            continue
        rep = intent.result_for(doc)
        ok = rep["violation"] is None
        entry = {"intent": rep["intent"], "status": doc.meta.get("status"), "kind": rep["kind"],
                 "appetite": rep["appetite"], "words": rep["words"], "ok": ok, "violation": rep["violation"]}
        intent_results.append(entry)
        if not ok:
            intent_failures.append(entry)

    # 2. Intent sweep + board (reuses the single sweep report — no duplicate git walk)
    sweep_summary: dict | None = None
    board_written: dict | None = None
    if intent_files and paths.git_root(project) is not None:
        report = intent_sweep.sweep(project, dry_run=not write, github=github)
        sweep_summary = {
            "dry_run": report.dry_run,
            "total": len(report.states),
            "changed": [
                {"id": s.id, "from": s.status, "to": s.derived, "applied": s.applied}
                for s in report.changes
            ],
            "missing": report.missing,
            "numbering": report.numbering,
        }
        if write:
            data = intent_sweep.board(project, report=report)
            bpath, changed = intent_sweep.write_board(project, data)
            board_written = {"path": bpath.relative_to(project).as_posix(), "changed": changed}

    # 3. Feature task graphs
    graph_results: list[dict] = []
    graph_failures: list[str] = []
    for name in features.all_features(project):
        tpath = features.specs_dir(project) / name / "tasks.md"
        if not tpath.is_file():
            continue
        tf = tasks.parse(tpath)
        g = graph.Graph(tf)
        diags = g.check()
        errors = [d for d in diags if d.severity == "error"]
        warns = [d for d in diags if d.severity == "warn"]
        done = sum(1 for r in tf.rows if r.done)
        graph_results.append({
            "feature": name,
            "ok": not errors,
            "done": done,
            "total": len(tf.rows),
            "errors": len(errors),
            "warnings": len(warns),
        })
        if errors:
            graph_failures.append(name)

    # 4. `dkify check` legs (optional)
    check_legs: list[dict] | None = None
    check_failures: list[str] = []
    if run_check:
        legs = check_mod.run(project)
        check_legs = [{k: v for k, v in leg.items() if k != "trace"} for leg in legs]
        check_failures = [leg["leg"] for leg in legs if leg["status"] == "FAIL"]

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    ok = not intent_failures and not graph_failures and not check_failures
    return {
        "ok": ok,
        "elapsed_ms": elapsed_ms,
        "intents": {
            "total": len(intent_results),
            "passed": len(intent_results) - len(intent_failures),
            "failed": intent_failures,
        },
        "sweep": sweep_summary,
        "board": board_written,
        "graphs": graph_results,
        "check": None if check_legs is None else {"ok": not check_failures, "failed": check_failures, "legs": check_legs},
    }


def _human(data: dict) -> str:
    lines: list[str] = []
    intents = data["intents"]
    lines.append(f"intents: {intents['passed']}/{intents['total']} pass")
    for bad in intents["failed"]:
        v = bad["violation"] or {}
        lines.append(f"  FAIL {bad['intent']}: {v.get('code')}: {v.get('message')} (line {v.get('line')})")
    if data["sweep"] is not None:
        sw = data["sweep"]
        verb = "would update" if sw["dry_run"] else "updated"
        lines.append(f"sweep:   {len(sw['changed'])} {verb} of {sw['total']} intent(s)")
    if data["board"] is not None:
        b = data["board"]
        lines.append(f"board:   {b['path']} {'written' if b['changed'] else 'unchanged'}")
    if data["graphs"]:
        bad_g = [g["feature"] for g in data["graphs"] if not g["ok"]]
        lines.append(f"graphs:  {len(data['graphs']) - len(bad_g)}/{len(data['graphs'])} pass"
                     + (f" (failed: {', '.join(bad_g)})" if bad_g else ""))
    if data["check"] is not None:
        ck = data["check"]
        lines.append(f"check:   {'pass' if ck['ok'] else 'FAIL — ' + ', '.join(ck['failed'])}")
    lines.append(f"dkify preflight: {'pass' if data['ok'] else 'FAIL'} ({data['elapsed_ms']} ms)")
    return "\n".join(lines)


def cmd_preflight(args: argparse.Namespace) -> int:
    project = paths.find_project()
    if project is None:
        emit.event("error", paths.no_project(), log=False)
        return 2
    data = run(project, write=bool(args.write), run_check=not args.no_check, github=bool(args.github))
    emit.result(data, _human(data))
    return 0 if data["ok"] else 1


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser(
        "preflight",
        help="single-call repo health check: intent check + sweep + board + graphs + check (exit 0 when gates pass)",
    )
    p.add_argument("--write", action="store_true",
                   help="apply intent status updates and render .dk/intents/STATUS.md in the same pass")
    p.add_argument("--no-check", action="store_true",
                   help="skip `dkify check` legs (faster intent/board/graph preflight only)")
    p.add_argument("--github", action="store_true",
                   help="pass --github to intent sweep to verify PR-delivered intents via gh")
    p.set_defaults(fn=cmd_preflight)
