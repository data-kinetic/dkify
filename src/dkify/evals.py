"""`dkify eval` (dk#724): one record, one suite file, one comparison, and the history of every experiment.

- **The record** is `dk.eval-result.v1`: one JSON line per case per run under `[evals] results`, append-only and
  written once per (run, case). A row must point at evidence (an attempt ref, a trace, a log); one that does not is
  refused, so a number never stands alone.
- **A suite** is `<[evals] dir>/<suite>.toml`: subject, owner, cases, metrics with a direction, baseline,
  max_regression, min_cases, cadence, budget_usd, and optionally a `runner` (an argv list). `check` refuses a suite
  that cannot fail: no owner, no baseline, no threshold, or fewer cases than `min_cases`.
- **compare** is pure and fixed: `inconclusive` below `min_cases` paired cases; `worse` if any metric regresses past
  its `max_regression` (relative to the baseline's mean, absolute when that is 0); `better` only if the primary metric
  moves its way and nothing regresses; otherwise `inconclusive`.
- **An experiment** is `<dir>/experiments/<id>-<slug>.toml`: hypothesis, evidence, subject, variant, suite, metric,
  margin, budget_usd, deadline, state (proposed, running, graduated, failed, shelved) and reason. It is never
  deleted; `check` refuses one with no hypothesis, deciding metric or margin. `history` lists them.
- **run** sends each case to the suite's runner (`runner + [case path, "--variant", v]`, through `proc.run`); the
  runner's last stdout line is `{"metrics": {...}, "pass": bool, "evidence": {...}}`. Spend (`metrics.cost_usd`)
  stops the run at `budget_usd`. A finished run is mirrored to Opik through `[evals] mirror`; a mirror failure is
  reported, never fatal. [NSHLL] [NOLOG] [IMMUT]

Every reader (CLI now, os-api and os-app later) reads the same rows, so a number has one source.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import secrets
import time
import tomllib
from pathlib import Path

from dkify import config, emit, paths

SCHEMA = "dk.eval-result.v1"
KINDS = ("station", "skill", "routine", "gate", "policy", "lane")
DIRECTIONS = ("higher", "lower")
STATES = ("proposed", "running", "graduated", "failed", "shelved")
TERMINAL = ("graduated", "failed", "shelved")
VERDICTS = ("better", "worse", "inconclusive")
NAME = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")
SUITE_KEYS = ("subject", "owner", "cases", "metrics", "baseline", "max_regression", "min_cases", "cadence",
              "budget_usd")
EXPERIMENT_KEYS = ("id", "hypothesis", "evidence", "subject", "variant", "suite", "metric", "margin", "budget_usd",
                   "deadline", "state")
CASE_SUFFIXES = (".toml", ".json")


class EvalError(Exception):
    def __init__(self, message: str, code: int = 1) -> None:
        super().__init__(message)
        self.code = code


# --- where things live ---------------------------------------------------------------------------------------------

def _cfg(project: Path) -> dict:
    return config.load(project)[0]


def evals_dir(project: Path) -> Path:
    return project / str(config.get(_cfg(project), "evals.dir", ".dk/evals") or ".dk/evals")


def results_path(project: Path) -> Path:
    rel = str(config.get(_cfg(project), "evals.results", ".dk/runs/evals/results.jsonl") or
              ".dk/runs/evals/results.jsonl")
    return project / rel


def experiments_dir(project: Path) -> Path:
    return evals_dir(project) / "experiments"


def _toml(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise EvalError(f"{path} is not readable TOML ({type(exc).__name__})") from None


# --- suites --------------------------------------------------------------------------------------------------------

def suite_path(project: Path, name: str) -> Path:
    if not NAME.match(name):
        raise EvalError(f"a suite name is lowercase kebab-case: {name!r}", 2)
    return evals_dir(project) / f"{name}.toml"


def suites(project: Path) -> list[str]:
    d = evals_dir(project)
    return sorted(p.stem for p in d.glob("*.toml")) if d.is_dir() else []


def load_suite(project: Path, name: str) -> dict:
    path = suite_path(project, name)
    if not path.is_file():
        raise EvalError(f"no suite {name!r} ({path} does not exist)", 2)
    suite = _toml(path)
    suite["name"] = name
    return suite


def case_files(project: Path, suite: dict) -> list[Path]:
    d = evals_dir(project) / str(suite.get("cases") or "")
    if not suite.get("cases") or not d.is_dir():
        return []
    return sorted(p for p in d.iterdir() if p.suffix in CASE_SUFFIXES and p.is_file())


def primary(suite: dict) -> str:
    metrics = suite.get("metrics") or {}
    return str(suite.get("primary") or next(iter(metrics), ""))


def check_suite(project: Path, suite: dict) -> list[str]:
    """What makes this suite unable to fail, or nothing."""
    problems = [f"no {key}" for key in SUITE_KEYS if suite.get(key) in (None, "", {}, [])]
    subject = suite.get("subject") or {}
    if subject and subject.get("kind") not in KINDS:
        problems.append(f"subject.kind is one of {', '.join(KINDS)}")
    metrics = suite.get("metrics") or {}
    for metric, direction in metrics.items():
        if direction not in DIRECTIONS:
            problems.append(f"metric {metric}: direction is higher or lower, not {direction!r}")
    if metrics and primary(suite) not in metrics:
        problems.append(f"primary metric {primary(suite)!r} is not one of the metrics")
    threshold = suite.get("max_regression") or {}
    if metrics and threshold and not set(threshold) <= set(metrics):
        problems.append("max_regression names a metric the suite does not measure")
    found, need = len(case_files(project, suite)), int(suite.get("min_cases") or 0)
    if suite.get("cases") and found < need:
        problems.append(f"{found} case(s), fewer than min_cases {need}")
    runner = suite.get("runner")
    if runner is not None and (not isinstance(runner, list) or not runner or not all(isinstance(a, str) for a in runner)):
        problems.append("runner is an argv list of strings")
    return problems


# --- experiments ---------------------------------------------------------------------------------------------------

def experiments(project: Path) -> list[dict]:
    d = experiments_dir(project)
    out = []
    for path in sorted(d.glob("*.toml")) if d.is_dir() else []:
        exp = _toml(path)
        exp["path"] = str(path.relative_to(project))
        out.append(exp)
    return out


def check_experiment(exp: dict, *, suite: dict | None = None) -> list[str]:
    """What makes this experiment unable to fail, or nothing."""
    problems = [f"no {key}" for key in EXPERIMENT_KEYS if exp.get(key) in (None, "", {}, [])]
    if exp.get("state") and exp["state"] not in STATES:
        problems.append(f"state is one of {', '.join(STATES)}")
    if exp.get("state") in ("failed", "shelved", "graduated") and not exp.get("reason"):
        problems.append(f"a {exp['state']} experiment carries its reason")
    # Proposals may introduce new metrics. Historical decisions used the suite as it was then.
    if not problems and exp["state"] == "running" and suite is not None:
        metric = exp["metric"]
        if not isinstance(metric, str) or metric not in (suite.get("metrics") or {}):
            problems.append(f"suite {suite['name']} does not declare deciding metric {metric!r}")
    for key in ("margin", "budget_usd"):
        value = exp.get(key)
        if value is None or value == "":
            continue  # its absence is reported above
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value < 0:
            problems.append(f"{key} is a finite, non-negative number")
    return problems


def history(project: Path, subject: str | None = None, outcomes: list[str] | None = None,
            search: str | None = None) -> list[dict]:
    """Experiments, oldest id first, filtered by `kind:name` subject, outcome (state) and words (all must appear)."""
    rows = []
    words = [w.lower() for w in (search or "").split()]
    for exp in experiments(project):
        subj = exp.get("subject") or {}
        if subject and f"{subj.get('kind')}:{subj.get('name')}" != subject:
            continue
        if outcomes and exp.get("state") not in outcomes:
            continue
        text = " ".join(str(exp.get(k) or "") for k in ("id", "hypothesis", "evidence", "variant", "reason")).lower()
        if any(w not in text for w in words):
            continue
        rows.append(exp)
    return rows


# --- rows ----------------------------------------------------------------------------------------------------------

def read_rows(project: Path, suite: str | None = None, run: str | None = None) -> list[dict]:
    path = results_path(project)
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines() if path.is_file() else []:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("schema") == SCHEMA and (suite is None or row.get("suite") == suite) and \
                (run is None or row.get("run") == run):
            rows.append(row)
    return rows


def row_problem(row: dict) -> str | None:
    for key in ("suite", "run", "case", "variant"):
        if not isinstance(row.get(key), str) or not row[key]:
            return f"no {key}"
    subject = row.get("subject") or {}
    if subject.get("kind") not in KINDS or not subject.get("name"):
        return "no subject"
    if not isinstance(row.get("metrics"), dict) or not all(isinstance(v, (int, float)) and not isinstance(v, bool)
                                                           for v in row["metrics"].values()):
        return "metrics are numbers"
    if not isinstance(row.get("pass"), bool):
        return "pass is true or false"
    evidence = row.get("evidence")
    if not isinstance(evidence, dict) or not any(isinstance(v, str) and v for v in evidence.values()):
        return "no evidence: a row points at an attempt ref, a trace or a log"
    return None


def append_rows(project: Path, rows: list[dict]) -> tuple[list[dict], list[tuple[dict, str]]]:
    """Append the rows not already written for their (run, case). Returns (written, [(refused row, why)]).
    Reading the keys and appending happen under one exclusive lock, so concurrent writers never duplicate a row."""
    import fcntl

    from dkify import gates

    path = results_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name(path.name + ".lock"), "a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        seen = {(r.get("run"), r.get("case")) for r in read_rows(project)}
        written, refused = [], []
        lines = []
        for row in rows:
            why = row_problem(row)
            if why:
                refused.append((row, why))
                continue
            key = (row["run"], row["case"])
            if key in seen:
                continue
            seen.add(key)
            clean = {"schema": SCHEMA, "ts": row.get("ts") or _now(), "suite": row["suite"], "run": row["run"],
                     "case": row["case"], "subject": {"kind": row["subject"]["kind"], "name": row["subject"]["name"]},
                     "variant": row["variant"], "head": row.get("head"), "metrics": row["metrics"],
                     "pass": row["pass"], "evidence": {k: gates.redact(str(v)) for k, v in row["evidence"].items() if v}}
            written.append(clean)
            lines.append(json.dumps(clean, sort_keys=True))
        if lines:
            with path.open("a", encoding="utf-8") as f:  # append-only: an O_APPEND write per batch [IMMUT]
                f.write("\n".join(lines) + "\n")
                f.flush()
                os.fsync(f.fileno())
    return written, refused


# --- the comparison ------------------------------------------------------------------------------------------------

def latest_by_case(rows: list[dict], variant: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for row in sorted((r for r in rows if r.get("variant") == variant), key=lambda r: (r.get("ts") or "", r["run"])):
        out[row["case"]] = row
    return out


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def compare(suite: dict, rows: list[dict], a: str, b: str, *,
            promotion: tuple[str, float] | None = None) -> dict:
    """Variant b against variant a on the cases both have. Pure: the same rows give the same answer everywhere."""
    left, right = latest_by_case(rows, a), latest_by_case(rows, b)
    cases = sorted(set(left) & set(right))
    metrics = suite.get("metrics") or {}
    threshold = suite.get("max_regression") or {}
    first = primary(suite)
    per_metric, worse, improved = {}, [], False
    gate, margin = promotion or ("", 0.0)
    clears_margin = False
    incomplete = []
    for metric, direction in metrics.items():
        pairs = [(left[c]["metrics"][metric], right[c]["metrics"][metric]) for c in cases
                 if metric in left[c]["metrics"] and metric in right[c]["metrics"]]
        mean_a, mean_b = _mean([x for x, _ in pairs]), _mean([y for _, y in pairs])
        delta = mean_b - mean_a
        bad = -delta if direction == "higher" else delta  # how far b moved the wrong way
        scale = abs(mean_a) if mean_a else 1.0
        regressed = metric in threshold and bad / scale > float(threshold[metric])
        if promotion and (metric in (first, gate) or metric in threshold):
            # A promotion compares the same cohort throughout. A metric missing on a slow
            # case must not make that case disappear just from the latency comparison.
            if len(pairs) != len(cases) or not all(map(math.isfinite, (mean_a, mean_b, delta))):
                incomplete.append(metric)
            if metric == gate:
                # Compare before display rounding, allowing floating-point noise at equality.
                clears_margin = bad < 0 and (-bad >= margin or math.isclose(-bad, margin, rel_tol=1e-12))
        if regressed:
            worse.append(metric)
        if metric == first and delta and bad < 0:
            improved = True
        per_metric[metric] = {"n": len(pairs), "mean_a": round(mean_a, 6), "mean_b": round(mean_b, 6),
                              "delta": round(delta, 6), "direction": direction, "regressed": regressed}
    need = int(suite.get("min_cases") or 0)
    deciding = [m for m in metrics if m == first or m in threshold]
    short = [m for m in deciding if per_metric[m]["n"] < need]
    if len(cases) < need:
        verdict, why = "inconclusive", f"{len(cases)} paired case(s), fewer than min_cases {need}"
    elif short:  # a verdict rests only on measured pairs of every metric that can decide it
        verdict, why = "inconclusive", "fewer than min_cases measured pairs for: " + ", ".join(short)
    elif worse:
        verdict, why = "worse", "regressed past max_regression: " + ", ".join(worse)
    elif promotion and (gate not in metrics or incomplete):
        verdict, why = "inconclusive", "incomplete promotion evidence for " + ", ".join(incomplete or [gate])
    elif promotion and not clears_margin:
        verdict, why = "inconclusive", f"{gate} did not improve enough for promotion"
    elif improved:
        verdict, why = "better", f"{first} improved and nothing regressed"
    else:
        verdict, why = "inconclusive", f"{first} did not improve"
    flipped = sorted(c for c in cases if left[c]["pass"] != right[c]["pass"])
    return {"suite": suite.get("name"), "a": a, "b": b, "cases": len(cases), "primary": first, "metrics": per_metric,
            "verdict": verdict, "why": why, "flipped": flipped}


# --- running a suite -----------------------------------------------------------------------------------------------

def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def new_run_id() -> str:
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + secrets.token_hex(3)


def _head(project: Path) -> str | None:
    from dkify import proc

    code, out, _, _ = proc.run(["git", "rev-parse", "HEAD"], cwd=project, timeout=30, watchdog=False)
    return out.decode().strip() if code == 0 else None


def _last_json(text: str) -> dict | None:
    for line in reversed(text.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                value = json.loads(line)
            except ValueError:
                return None
            return value if isinstance(value, dict) else None
    return None


def run_suite(project: Path, name: str, variant: str | None = None, dry_run: bool = False,
              budget_usd: float | None = None, timeout: float = 1800, run_prefix: str | None = None) -> dict:
    """Run every case of `name` on `variant` (default: the suite's baseline) and append its rows. `run_prefix`
    starts the run id (`exp-<experiment>-`), so an experiment's own rows can be told from older rows of its variant."""
    from dkify import proc

    suite = load_suite(project, name)
    problems = check_suite(project, suite)
    if problems:
        raise EvalError(f"suite {name} fails its check: " + "; ".join(problems), 2)
    runner = suite.get("runner")
    if not runner:
        raise EvalError(f"suite {name} has no runner: it can be checked and compared, not run", 2)
    variant = variant or str(suite["baseline"])
    budget = float(suite["budget_usd"] if budget_usd is None else min(budget_usd, float(suite["budget_usd"])))
    run_id, head, spent = (run_prefix or "") + new_run_id(), _head(project), 0.0
    summary = {"suite": name, "run": run_id, "variant": variant, "dry_run": dry_run, "cases": 0, "passed": 0,
               "errors": [], "skipped": [], "spent_usd": 0.0, "budget_usd": budget, "written": 0, "mirror": None}
    rows: list[dict] = []
    for case in case_files(project, suite):
        case_id = case.stem
        if dry_run:
            summary["skipped"].append(case_id)
            continue
        if spent >= budget:
            summary["skipped"].append(case_id)
            continue
        argv = [*runner, str(case), "--variant", variant]
        try:
            code, out, _err, timed_out = proc.run(argv, cwd=project, timeout=timeout)
        except OSError as exc:
            summary["errors"].append({"case": case_id, "why": f"runner did not start ({type(exc).__name__})"})
            continue
        result = _last_json(out.decode("utf-8", "replace"))
        if timed_out or code != 0 or result is None:
            why = "timed out" if timed_out else (f"runner exited {code}" if code else "no JSON result line")
            summary["errors"].append({"case": case_id, "why": why})
            continue
        row = {"ts": _now(), "suite": name, "run": run_id, "case": case_id, "subject": suite["subject"],
               "variant": variant, "head": head, "metrics": result.get("metrics") or {}, "pass": result.get("pass"),
               "evidence": result.get("evidence") or {}}
        why = row_problem(row)
        if why:
            summary["errors"].append({"case": case_id, "why": why})
            continue
        cost = row["metrics"].get("cost_usd")
        if not isinstance(cost, (int, float)) or isinstance(cost, bool) or not math.isfinite(cost) or cost < 0:
            # spend cannot be accounted: record the case as an error and run nothing more (fail closed on budget)
            summary["errors"].append({"case": case_id, "why": "no finite, non-negative metrics.cost_usd"})
            spent = budget
            continue
        spent += float(cost)
        rows.append(row)
    written, refused = append_rows(project, rows) if rows else ([], [])
    summary["errors"] += [{"case": r["case"], "why": why} for r, why in refused]
    summary.update(cases=len(rows), passed=sum(r["pass"] for r in written), written=len(written),
                   spent_usd=round(spent, 6))
    if written:
        summary["mirror"] = mirror(project, name, written)
    emit.event("eval.run", f"{name} {run_id} [{variant}]: {len(written)} row(s), {len(summary['errors'])} error(s), "
               f"{len(summary['skipped'])} skipped, ${spent:.2f} of ${budget:.2f}", **{k: summary[k] for k in
                                                                                      ("suite", "run", "variant")})
    return summary


def mirror(project: Path, suite: str, rows: list[dict]) -> str:
    """Send the rows to Opik through `[evals] mirror` (`dk-telemetry eval record`). Never raises."""
    from dkify import proc

    argv = config.get(_cfg(project), "evals.mirror", []) or []
    if not argv:
        return "off"
    tmp = results_path(project).parent / f".mirror-{os.getpid()}.jsonl"
    try:
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text("".join(json.dumps({"case": r["case"], "score": 1.0 if r["pass"] else 0.0}) + "\n"
                               for r in rows), encoding="utf-8")
        code, _, _, timed_out = proc.run([*map(str, argv), "--verb", suite, "--file", str(tmp)], cwd=project,
                                         timeout=120)
        return "sent" if code == 0 and not timed_out else "failed"
    except OSError:
        return "failed"
    finally:
        tmp.unlink(missing_ok=True)


# --- CLI -----------------------------------------------------------------------------------------------------------

def _human_compare(c: dict) -> str:
    lines = [f"{c['suite']}: {c['b']} vs {c['a']} on {c['cases']} case(s): {c['verdict']} ({c['why']})"]
    for metric, m in c["metrics"].items():
        mark = " REGRESSED" if m["regressed"] else ""
        lines.append(f"  {metric} ({m['direction']}): {m['mean_a']} → {m['mean_b']} (Δ {m['delta']:+}){mark}")
    if c["flipped"]:
        lines.append("  flipped: " + ", ".join(c["flipped"]))
    return "\n".join(lines)


def cmd_eval(args: argparse.Namespace) -> int:
    project = paths.find_project()
    if project is None:
        emit.event("eval.error", "not in a dkify project (no .dk/config.toml above here)")
        return 2
    try:
        return _dispatch(project, args)
    except EvalError as exc:
        emit.event("eval.refused", str(exc), reason=str(exc))
        return exc.code


def _dispatch(project: Path, args: argparse.Namespace) -> int:
    a = args.action
    if a == "check":
        names = [args.name] if args.name else suites(project)
        report = {"suites": {}, "experiments": {}}
        loaded = {}
        for name in names:
            loaded[name] = load_suite(project, name)
            report["suites"][name] = check_suite(project, loaded[name])
        if not args.name:
            for exp in experiments(project):
                suite = loaded.get(str(exp.get("suite")))
                report["experiments"][exp["path"]] = check_experiment(exp, suite=suite)
        bad = {k: v for part in report.values() for k, v in part.items() if v}
        human = "\n".join([f"{k}: " + ("; ".join(v) if v else "pass") for part in report.values()
                           for k, v in part.items()]) or "no suites"
        emit.result({**report, "ok": not bad}, human)
        return 1 if bad else (0 if names or report["experiments"] else 3)
    if a == "run":
        if not args.name:
            raise EvalError("run needs a suite", 2)
        summary = run_suite(project, args.name, args.variant, args.dry_run)
        emit.result(summary, f"{summary['suite']} {summary['run']}: {summary['written']} row(s), "
                             f"{summary['passed']} passed, {len(summary['errors'])} error(s), "
                             f"{len(summary['skipped'])} skipped, mirror {summary['mirror'] or 'none'}")
        return 1 if summary["errors"] else 0
    if a == "show":
        if not args.name:
            raise EvalError("show needs a run id or an experiment id", 2)
        rows = read_rows(project, run=args.name)
        if rows:
            emit.result({"run": args.name, "rows": rows},
                        "\n".join(f"{r['case']}: {'pass' if r['pass'] else 'FAIL'} {r['metrics']}" for r in rows))
            return 0
        match = [e for e in experiments(project) if str(e.get("id")) == args.name or
                 Path(e["path"]).stem == args.name]
        if not match:
            raise EvalError(f"no run or experiment {args.name!r}", 1)
        exp = match[0]
        emit.result(exp, "\n".join(f"{k}: {v}" for k, v in exp.items()))
        return 0
    if a == "compare":
        if not args.name or not args.a or not args.b:
            raise EvalError("compare needs a suite, --a and --b", 2)
        suite = load_suite(project, args.name)
        result = compare(suite, read_rows(project, suite=args.name), args.a, args.b)
        emit.result(result, _human_compare(result))
        return 0
    if a == "history":
        outcomes = [o for o in (args.outcome or "").split(",") if o]
        unknown = [o for o in outcomes if o not in STATES]
        if unknown:
            raise EvalError(f"--outcome takes {', '.join(STATES)}, not {', '.join(unknown)}", 2)
        rows = history(project, args.subject, outcomes, args.search)
        emit.result({"experiments": rows},
                    "\n".join(f"{e.get('id')} [{e.get('state')}] {e.get('hypothesis')}"
                              + (f" — {e['reason']}" if e.get("reason") else "") for e in rows) or "no experiments")
        return 0
    if a == "list":
        listing = {name: check_suite(project, load_suite(project, name)) for name in suites(project)}
        emit.result({"suites": listing}, "\n".join(listing) or "no suites")
        return 0
    raise EvalError(f"unknown action {a!r}", 2)


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("eval", help="eval suites and experiments: check, run, show, compare, history (dk#724)")
    p.add_argument("action", choices=["check", "run", "show", "compare", "history", "list"],
                   help="check a suite (or every suite and experiment); run a suite's cases; show a run or an "
                        "experiment; compare two variants; list experiments; list suites")
    p.add_argument("name", nargs="?", help="the suite (check, run, compare) or a run/experiment id (show)")
    p.add_argument("--variant", help="run: the variant to run (default: the suite's baseline)")
    p.add_argument("--a", help="compare: the variant to compare against (usually the baseline)")
    p.add_argument("--b", help="compare: the variant being judged")
    p.add_argument("--dry-run", action="store_true", help="run: list the cases and run none")
    p.add_argument("--subject", help="history: only experiments on this subject, as kind:name (e.g. station:judge)")
    p.add_argument("--outcome", help="history: only these states, comma-separated (e.g. failed,shelved)")
    p.add_argument("--search", help="history: only experiments whose text has all these words")
    p.set_defaults(fn=cmd_eval)
