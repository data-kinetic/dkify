"""`dkify check`: the CI entry. One table of legs, each PASS, FAIL or SKIP. Fails closed.

  config   parses; unknown keys are warnings
  sync     `sync --check`, only when commit_renders = true (otherwise renders are gitignored);
           beside a dkify 3.x install nothing is compared and the row points at UPGRADING.md
  tags     every active tag over the whole tree at severity error; "no runnable checks"
           is a FAIL once any tag is active, and so is no active tag, unless
           check.require_tags = false (then a SKIP): a CI run that enforced nothing never passes
  graph    `graph check` for every feature, when the graph module is installed
  harness  `harness verify`, when the harness module is installed

Any leg that raises is a FAIL. Exit 0 only when no leg failed. The config leg also fails when a key holds a
value it cannot take (config.CHOICES, config.types): whatever reads that key stops, so CI must not pass.
"""

from __future__ import annotations

import argparse
import importlib
import traceback
from pathlib import Path

from dkify import emit, paths


def _leg(name: str, status: str, detail: str = "", **data: object) -> dict:
    return {"leg": name, "status": status, "detail": detail, **data}


def leg_config(project: Path, state: dict) -> dict:
    from dkify import config

    try:
        state["cfg"] = config.load(project)[0]
    except config.ConfigError as exc:
        return _leg("config", "FAIL", str(exc))
    unknown = config.unknown_keys(project)
    for key in unknown:
        emit.warn(f"unknown config key {key}")
    if wrong := config.wrong_values(project):  # a misspelt mode is none of them: whatever reads it stops
        return _leg("config", "FAIL", "; ".join(wrong), unknown=unknown, wrong=wrong)
    return _leg("config", "PASS", f"{len(unknown)} unknown key(s) (warning)" if unknown else "", unknown=unknown)


def leg_sync(project: Path, state: dict) -> dict:
    from dkify import scaffold

    # beside a real 3.x install (never an app's own manifest.json, #733) `sync` writes nothing: the row points at the migration
    live_3x = "a dkify 3.x install is still here (.dk/manifest.json): migrate it first, see UPGRADING.md " \
              "(`python3 scripts/archive/adopt_3x.py` in a dkify checkout)" if paths.live_3x(project) else ""
    if not state["cfg"].get("commit_renders"):
        return _leg("sync", "SKIP", "commit_renders = false: renders are not committed" + (live_3x and f"; {live_3x}"))
    code = 1 if live_3x else scaffold.sync(project, check=True, quiet=True)
    return _leg("sync", "PASS" if code == 0 else "FAIL", "" if code == 0 else live_3x or "renders drifted: run `dkify sync`")


def leg_tags(project: Path, state: dict) -> dict:
    from dkify import config, tags

    loaded, problems = tags.load(state["cfg"], strict=False)
    if problems:
        return _leg("tags", "FAIL", "; ".join(problems))
    active = [t for t in loaded if t["active"] and t["severity"] == "error"]
    if not active and config.get(state["cfg"], "check.require_tags") is False:
        return _leg("tags", "SKIP", "no active error-severity tags (check.require_tags = false)")
    if not active:
        return _leg("tags", "FAIL", "no active error-severity tag, so no tag ran: add or activate one (`dkify tag "
                    "list`), or set check.require_tags = false if this project has none on purpose")
    results = tags.run(project, state["cfg"], severity="error")
    code = tags.exit_code(results)
    violations = [v for r in results for v in r["violations"]]
    state["violations"] = violations
    if code == 3:
        return _leg("tags", "FAIL", "active tags but no runnable checks (manual-only is not enforcement)")
    counts = {s: sum(r["status"] == s for r in results) for s in ("PASS", "FAIL", "SKIP")}
    detail = f"{counts['PASS']} pass, {counts['FAIL']} fail, {counts['SKIP']} skip"
    return _leg("tags", "FAIL" if code else "PASS", detail, violations=violations)


def _optional(module: str) -> object | None:
    try:
        return importlib.import_module(f"dkify.{module}")
    except ModuleNotFoundError as exc:
        if exc.name == f"dkify.{module}":
            return None
        raise  # the module exists but is broken: fail closed


def _failed(outcome: object) -> bool:
    """A module's answer: an exit code, a bool ok, or a list of findings with severities."""
    if isinstance(outcome, bool):
        return not outcome
    if isinstance(outcome, int):
        return outcome != 0
    if isinstance(outcome, dict):
        if "ok" in outcome:
            return not outcome["ok"]
        outcome = outcome.get("findings", [])
    if isinstance(outcome, (list, tuple)):
        return any(str((f.get("severity") if isinstance(f, dict) else getattr(f, "severity", "")) or "").lower()
                   in ("error", "critical", "high") for f in outcome)
    return outcome is not None


def leg_graph(project: Path, state: dict) -> dict:
    from dkify import features

    graph = _optional("graph")
    if graph is None:
        return _leg("graph", "SKIP", "graph module not installed")
    fn = getattr(graph, "check", None)
    if not callable(fn):
        return _leg("graph", "FAIL", "dkify.graph has no check(project, feature)")
    names = features.all_features(project)
    if not names:
        return _leg("graph", "SKIP", "no features")
    bad = [name for name in names
           if (features.specs_dir(project) / name / "tasks.md").is_file() and _failed(fn(project, name))]
    return _leg("graph", "FAIL" if bad else "PASS", f"failed: {', '.join(bad)}" if bad else f"{len(names)} feature(s)")


def leg_harness(project: Path, state: dict) -> dict:
    harness = _optional("harness")
    if harness is None:
        return _leg("harness", "SKIP", "harness module not installed")
    fn = getattr(harness, "verify", None)
    if not callable(fn):
        return _leg("harness", "FAIL", "dkify.harness has no verify(project)")
    out = fn(project)
    # verify() nests its verdicts as lowercase check statuses (#721, #722): fail on any, as `dkify harness verify` does
    bad = [f"{r.get('harness')}: {c.get('id')}" for r in out if isinstance(r, dict) for c in r.get("checks", [])
           if str(c.get("status")).lower() == "fail"] if isinstance(out, (list, tuple)) else []
    return _leg("harness", "FAIL" if bad or _failed(out) else "PASS", f"failed: {', '.join(bad)}" if bad else "")


LEGS = (("config", leg_config), ("sync", leg_sync), ("tags", leg_tags), ("graph", leg_graph), ("harness", leg_harness))


def run(project: Path) -> list[dict]:
    state: dict = {"cfg": {}, "violations": []}
    legs = []
    for name, fn in LEGS:
        if name != "config" and legs and legs[0]["status"] == "FAIL":
            legs.append(_leg(name, "FAIL", "config does not load"))
            continue
        try:
            legs.append(fn(project, state))
        except Exception as exc:  # fail closed
            legs.append(_leg(name, "FAIL", f"{type(exc).__name__}: {exc}",
                             trace=traceback.format_exc(limit=5)))
    return legs


def cmd_check(args: argparse.Namespace) -> int:
    project = paths.find_project()
    if project is None:
        emit.event("error", paths.no_project(), log=False)
        return 2
    legs = run(project)
    failed = [l for l in legs if l["status"] == "FAIL"]
    if args.format == "github":
        from dkify import tags

        violations = [v for l in legs for v in l.get("violations", [])]
        for line in tags.github_lines(violations):
            print(line, flush=True)
        for l in failed:
            if l["leg"] != "tags" or not violations:
                print(f"::error title=dkify check: {l['leg']}::{l['detail'] or 'failed'}".replace("\n", "%0A"), flush=True)
    for l in legs:
        emit.say(f"{l['status']:<4}  {l['leg']:<8} {l['detail']}")
    emit.result({"ok": not failed, "legs": [{k: v for k, v in l.items() if k != "trace"} for l in legs]},
                "dkify check: " + ("FAIL — " + ", ".join(l["leg"] for l in failed) if failed else "pass"))
    for l in failed:
        if "trace" in l:
            emit.warn(f"{l['leg']} raised:\n{l['trace']}")
    return 1 if failed else 0


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("check", help="CI entry: config, render drift, tags, graph and harness legs (fails closed)")
    p.add_argument("--format", choices=["text", "github"], default="text",
                   help="github also prints ::error workflow annotations")
    p.set_defaults(fn=cmd_check)
