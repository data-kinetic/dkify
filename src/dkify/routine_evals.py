"""dk-routine-evals (dk#724): run the suites that are due and decide the experiments that are running.

- **Due suites.** A suite with a `runner` whose `cadence` (hourly, daily, weekly) has passed since its last baseline
  row is run on its baseline (`evals.run_suite`). A suite with no runner is skipped and recorded, not run.
- **Running experiments.** An experiment's own rows are the rows of its variant whose run id starts
  `exp-<experiment file stem>-` (the routine runs it with that prefix; rows added by hand must use it too), so a
  changed repeat of a failed experiment is decided on fresh rows, never on the old ones. A `running` experiment
  with no rows of its own is run on its suite. Then `evals.compare(suite, rows, baseline, variant)` decides it:
  `better` with the deciding metric past its `margin` → `graduated`, and the suite's `baseline` becomes the variant;
  `worse` → `failed`; still `inconclusive` once its own rows have spent its `budget_usd`, or after its `deadline` →
  `failed`. Every decision of one run goes out as **one PR** that edits the experiment files (state and reason) and
  the suites whose baseline moved, made in a
  throwaway worktree of the default branch like hygiene's repair. While a `routine/evals-*` PR is open, no second one
  is opened. An experiment is never deleted.
- **The cap.** `[routines.budget] evals` (USD per day) bounds what this routine spends: today's `cost_usd` across
  every row already written counts against it, and each suite or experiment run gets at most what is left (and at
  most its own `budget_usd`). At the cap, the rest is skipped and recorded.
- A suite or experiment that fails its check is one `eval-check-<name>` finding, filed once per cause.

`--from DIR` reads `issues.json` and `heads.json` and records an opened PR in `opened.json` (as hygiene). [NSHLL]
[NOLOG] [IMMUT]
"""

from __future__ import annotations

import argparse
import calendar
import datetime
import json
import shutil
import tempfile
import time
from pathlib import Path

from dkify import config, emit, evals, routine, routine_file, routine_hygiene

NAME = "evals"
BRANCH = "routine/evals-"
CADENCE_S = {"hourly": 3600, "daily": 24 * 3600, "weekly": 7 * 24 * 3600}
SourceDown = routine_file.SourceDown
GitHub = routine_hygiene.GitHub


def _epoch(stamp: str | None) -> float:
    try:
        return float(calendar.timegm(time.strptime(str(stamp)[:19], "%Y-%m-%dT%H:%M:%S")))
    except ValueError:
        return 0.0


def cap(project: Path, key: str) -> float:
    value = config.get(config.load(project)[0], f"routines.budget.{key}", 0) or 0
    return float(value)


class _History:
    """Index the append-only log once per routine run, refreshing after local or concurrent writes."""

    def __init__(self, project: Path) -> None:
        self.project = project
        self.stamp: tuple | None = None
        self.rows: dict[str | None, list[dict]] = {}

    def clear(self) -> None:
        self.rows.clear()
        self.stamp = None

    def read(self, suite: str | None = None) -> list[dict]:
        path = evals.results_path(self.project)
        try:
            stat = path.stat()
        except OSError:
            # Preserve the reader's handling of missing files and errors. Never serve stale evidence.
            self.clear()
            return evals.read_rows(self.project, suite=suite)
        stamp = (path, stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        if stamp != self.stamp:
            # Sample before reading so a concurrent append invalidates the next lookup.
            self.clear()
            rows = evals.read_rows(self.project)
            self.rows[None] = rows
            for row in rows:
                name = row.get("suite")
                if isinstance(name, str):
                    self.rows.setdefault(name, []).append(row)
            self.stamp = stamp
        return self.rows.get(suite, [])


def spent_today(project: Path, now: float, *, history: _History | None = None) -> float:
    rows = history.read() if history is not None else evals.read_rows(project)
    day = time.strftime("%Y-%m-%d", time.gmtime(now))
    return sum(float(r["metrics"].get("cost_usd", 0.0)) for r in rows
               if str(r.get("ts", "")).startswith(day))


def due(project: Path, suite: dict, now: float, *, history: _History | None = None) -> bool:
    every = CADENCE_S.get(str(suite.get("cadence")))
    if every is None:
        return False
    rows = history.read(suite["name"]) if history is not None else evals.read_rows(project, suite=suite["name"])
    last = max((_epoch(r.get("ts")) for r in rows if r.get("variant") == suite.get("baseline")), default=0.0)
    return now - last >= every


def _past(deadline: object, now: float) -> bool:
    if isinstance(deadline, datetime.datetime):
        return deadline.timestamp() < now
    if isinstance(deadline, datetime.date):
        return calendar.timegm(deadline.timetuple()) + 24 * 3600 <= now
    try:
        return calendar.timegm(time.strptime(str(deadline)[:10], "%Y-%m-%d")) + 24 * 3600 <= now
    except ValueError:
        return False


def run_prefix(exp: dict) -> str:
    """The run-id prefix of an experiment's own rows: `exp-<file stem>-`."""
    return f"exp-{Path(str(exp['path'])).stem}-"


def own_rows(exp: dict, suite: dict, rows: list[dict]) -> list[dict]:
    """The suite's baseline rows plus only the rows this experiment's own runs wrote for its variant. Older rows of
    the same variant (a failed experiment this one repeats with a change) never decide it."""
    variant, baseline, prefix = str(exp.get("variant")), str(suite.get("baseline")), run_prefix(exp)
    return [r for r in rows if r.get("variant") == baseline
            or (r.get("variant") == variant and str(r.get("run", "")).startswith(prefix))]


def spent_on(exp: dict, rows: list[dict]) -> float:
    prefix = run_prefix(exp)
    return sum(float(r["metrics"].get("cost_usd", 0.0)) for r in rows if str(r.get("run", "")).startswith(prefix))


def decide(exp: dict, suite: dict, rows: list[dict], now: float) -> tuple[str, str] | None:
    """(new state, reason) for a running experiment, or None while it is still undecided. Only the experiment's own
    rows count (`own_rows`); still inconclusive once its `budget_usd` is spent, it fails."""
    rows = own_rows(exp, suite, rows)
    metric = str(exp.get("metric") or evals.primary(suite))
    result = evals.compare(suite, rows, str(suite.get("baseline")), str(exp.get("variant")),
                           promotion=(metric, float(exp.get("margin") or 0)))
    m = result["metrics"].get(metric)
    if result["verdict"] == "worse":
        return "failed", f"worse than {suite.get('baseline')} on {suite['name']}: {result['why']}"
    if result["verdict"] == "better" and m is not None:
        return "graduated", (f"{metric} {m['mean_a']} → {m['mean_b']} on {m['n']} case(s) of "
                             f"{suite['name']}, met the margin {exp.get('margin')}")
    budget = float(exp.get("budget_usd") or 0)
    spent = spent_on(exp, rows)
    if budget > 0 and spent >= budget:
        return "failed", f"budget ${budget:g} spent (${spent:.2f}) with no verdict: {result['why']}"
    if _past(exp.get("deadline"), now):
        return "failed", f"no effect by the deadline {exp.get('deadline')}: {result['why']}"
    return None


def set_baseline(path: Path, variant: str) -> None:
    """Rewrite a suite file's `baseline` line to `variant`, keeping every other line. Temp then replace."""
    out = [f"baseline = {json.dumps(variant)}" if "=" in line and not line.lstrip().startswith("#")
           and line.split("=", 1)[0].strip() == "baseline" else line
           for line in path.read_text(encoding="utf-8").splitlines()]
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
    tmp.replace(path)


def set_state(path: Path, state: str, reason: str) -> None:
    """Rewrite one experiment file's `state` and `reason` lines, keeping every other line. Temp then replace."""
    lines = path.read_text(encoding="utf-8").splitlines()
    quoted = '"' + reason.replace("\\", "\\\\").replace('"', '\\"') + '"'
    out, seen = [], set()
    for line in lines:
        key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else ""
        if key == "state":
            out.append(f'state = "{state}"')
            seen.add(key)
        elif key == "reason":
            out.append(f"reason = {quoted}")
            seen.add(key)
        else:
            out.append(line)
    if "state" not in seen:
        out.append(f'state = "{state}"')
    if "reason" not in seen:
        out.append(f"reason = {quoted}")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
    tmp.replace(path)


def _git(cwd: Path, *args: str, timeout: float = 120) -> int:
    return routine_hygiene._git(cwd, *args, timeout=timeout)


def open_pr(project: Path, run: routine.Run, gh: GitHub, prefix: str, cause: str, edit, title: str,
            body: str) -> None:
    """One PR from a throwaway worktree of the default branch: `edit(tree)` returns the relative paths it changed.
    Nothing is opened when the default branch is unknown, a fetch fails, open PRs cannot be read, a `prefix` PR is
    already open, or `edit` changed nothing."""
    base = routine_hygiene.default_branch(project)
    if base is None:
        run.sources.append({"name": "origin", "status": "unavailable", "detail": "default-branch-unknown"})
        return
    if _git(project, "fetch", "--quiet", "origin", base, timeout=300) != 0:
        run.sources.append({"name": "origin", "status": "unavailable", "detail": "git-fetch-failed"})
        return
    try:
        heads = gh.open_heads()
    except SourceDown as exc:
        run.sources.append({"name": "open-prs", "status": "unavailable", "detail": str(exc)})
        return
    if any(h.startswith(prefix) for h in heads):
        run.sources.append({"name": "open-prs", "status": "ok", "detail": f"a {prefix}* PR is already open"})
        return
    branch = prefix + run.run_id.lower()
    if routine.check_action(run, "branch.push") or run.dry_run:
        routine.append_action(run, "branch.push", branch, cause)
        routine.append_action(run, "pr.open", branch, cause)
        return
    scratch = Path(tempfile.mkdtemp(prefix="dk-routine-"))
    tree = scratch / "tree"
    try:
        if _git(project, "worktree", "add", "--quiet", "--detach", str(tree), f"refs/remotes/origin/{base}") != 0:
            run.sources.append({"name": "worktree", "status": "unavailable", "detail": "git-worktree-failed"})
            return
        rel = edit(tree)
        if not rel:
            return
        ok = (_git(tree, "switch", "--quiet", "-c", branch) == 0 and _git(tree, "add", "--", *rel) == 0
              and _git(tree, "commit", "--quiet", "-m", f"{title}\n\n{body}\n") == 0
              and _git(tree, "push", "--quiet", "origin", f"HEAD:refs/heads/{branch}", timeout=300) == 0)
        routine.append_action(run, "branch.push", branch, cause, "done" if ok else "failed",
                              "" if ok else "git-push-failed")
        if not ok:
            return
        try:
            gh.open_pr(branch, base, title, body)
        except SourceDown as exc:
            routine.append_action(run, "pr.open", branch, cause, "failed", str(exc))
        else:
            routine.append_action(run, "pr.open", branch, cause)
    finally:
        _git(project, "worktree", "remove", "--force", str(tree))
        shutil.rmtree(scratch, ignore_errors=True)
        _git(project, "worktree", "prune")


def _run(project: Path, run: routine.Run, name: str, variant: str | None, left: float, budget: float,
         label: str, prefix: str | None = None, *, history: _History) -> float:
    """Run a suite inside what is left of the cap; record it as a source. Returns what it spent."""
    allowed = min(left, budget)
    if allowed <= 0:
        run.sources.append({"name": label, "status": "unavailable", "detail": "budget-cap"})
        return 0.0
    if run.dry_run:
        run.sources.append({"name": label, "status": "ok", "detail": f"would run (up to ${allowed:.2f})"})
        return 0.0
    # The writer reads the entire log under its own lock. Release our copy first.
    history.clear()
    try:
        summary = evals.run_suite(project, name, variant, budget_usd=allowed, run_prefix=prefix)
    except evals.EvalError as exc:
        run.sources.append({"name": label, "status": "unavailable", "detail": str(exc)})
        return 0.0
    run.sources.append({"name": label, "status": "ok" if not summary["errors"] else "unavailable",
                        "detail": f"run {summary['run']}: {summary['written']} row(s), {len(summary['errors'])} "
                                  f"error(s), ${summary['spent_usd']:.2f}"})
    return float(summary["spent_usd"])


def run_evals(project: Path, repo: str, source_dir: Path | None = None, dry_run: bool = False,
              now: float | None = None) -> routine.Run:
    gh = GitHub(project, repo, source_dir)
    now = time.time() if now is None else now

    def work(run: routine.Run) -> None:
        history = _History(project)
        left = cap(project, "evals") - spent_today(project, now, history=history)
        run.sources.append({"name": "budget", "status": "ok", "detail": f"${max(left, 0):.2f} left today"})
        found: list[dict] = []
        suites = {}
        for name in evals.suites(project):
            try:
                suite = evals.load_suite(project, name)
            except evals.EvalError as exc:
                found.append(routine_file.finding(f"eval-check-{name}", "bug", f"suite {name} is unreadable",
                                                  "evals", str(exc)))
                continue
            problems = evals.check_suite(project, suite)
            if problems:
                found.append(routine_file.finding(f"eval-check-{name}", "bug", f"suite {name} fails `eval check`",
                                                  "evals", "\n".join(problems)))
                continue
            suites[name] = suite
            if not suite.get("runner"):
                run.sources.append({"name": f"suite:{name}", "status": "ok", "detail": "no runner: not run"})
            elif due(project, suite, now, history=history):
                left -= _run(project, run, name, None, left, float(suite["budget_usd"]), f"suite:{name}",
                             history=history)
            else:
                run.sources.append({"name": f"suite:{name}", "status": "ok", "detail": "not due"})
        decisions: dict[str, tuple[str, str]] = {}
        graduations: dict[str, tuple[str, str]] = {}  # experiment path -> (suite path, the variant that won)
        for exp in evals.experiments(project):
            stem = Path(exp["path"]).stem
            suite = suites.get(str(exp.get("suite")))
            problems = evals.check_experiment(exp, suite=suite)
            if problems:
                found.append(routine_file.finding(f"eval-check-{stem}", "bug", f"experiment {stem} fails its check",
                                                  "evals", "\n".join(problems)))
                continue
            if exp.get("state") != "running":
                continue
            if suite is None:
                run.sources.append({"name": f"experiment:{stem}", "status": "unavailable", "detail": "no-suite"})
                continue
            variant = str(exp["variant"])
            prefix = run_prefix(exp)
            if suite.get("runner") and not any(r.get("variant") == variant and str(r.get("run", "")).startswith(prefix)
                                               for r in history.read(suite["name"])):
                left -= _run(project, run, suite["name"], variant, left, float(exp.get("budget_usd") or 0),
                             f"experiment:{stem}", prefix, history=history)
            decision = decide(exp, suite, history.read(suite["name"]), now)
            if decision:
                decisions[exp["path"]] = decision
                if decision[0] == "graduated":
                    graduations[exp["path"]] = (str(evals.suite_path(project, suite["name"]).relative_to(project)),
                                                variant)
                run.sources.append({"name": f"experiment:{stem}", "status": "ok", "detail": decision[0]})
        if decisions:
            def edit(tree: Path) -> list[str]:
                changed = []
                for rel, (state, reason) in sorted(decisions.items()):
                    path = tree / rel
                    if path.is_file():
                        set_state(path, state, reason)
                        changed.append(rel)
                for suite_rel, variant in sorted(graduations.values()):
                    path = tree / suite_rel
                    if path.is_file():  # the winner becomes the suite's baseline in the same PR
                        set_baseline(path, variant)
                        changed.append(suite_rel)
                return sorted(set(changed))

            listing = "\n".join(f"- `{Path(rel).stem}`: **{s}**. {why}" for rel, (s, why) in sorted(decisions.items()))
            open_pr(project, run, gh, BRANCH, "experiment-decided", edit,
                    f"evals: decide {len(decisions)} experiment(s)",
                    "`dk-routine-evals` compared each running experiment with its suite's baseline:\n\n" + listing)
        routine_file.file_read(run, gh, found)

    return routine_file.run_routine(project, NAME, repo, work, dry_run)


def cmd(project: Path, args: argparse.Namespace) -> int:
    source_dir = Path(args.source_dir).resolve() if args.source_dir else None
    run = run_evals(project, args.repo or routine._repo(project), source_dir, args.dry_run)
    emit.result(run.record(), routine._human(run))
    return routine_file.exit_code(run)

