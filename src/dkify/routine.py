"""The routine contract (dk#719): one `dk.routine-run.v1` record per run, single flight, tiers, the marker.

A routine is a scheduled dkify skill with one job and one record (`common/routines/README.md` in the dk hub). This
module is what every routine runs through, whoever schedules it:

- **The record.** `<store>/<name>/<run_id>.json`, written temp-then-replace. `[routines] store` defaults to
  `.dk/runs/routines`, which is gitignored: a record is an artifact, never a commit to main.
- **Single flight.** `<store>/<name>/flight` holds the open run's id, created with O_EXCL. A second `begin` while
  that run's record says `running` is refused and names it. A stale flight (the process died) is freed only by a
  person (`abandon`): two writers are never let in silently.
- **Tiers.** `read` writes nothing outside its record; `file` writes issues; `pr` also pushes its own branches and
  opens or arms PRs; `sweep` also deletes refs `main` provably holds. Each recorded action is checked against the
  run's tier; one above it is stored `refused` (reason `tier`) and the command exits 1. An unknown kind is above
  every tier.
- **Dry runs** live under `<store>/<name>/dry-run/`, take no flight and are never read by a real run.
- **The marker** `<!-- dk-routine:<name>:<cause> -->` on everything a routine writes; `markers_in` reads them back.

Gathered text is redacted (`gates.redact`) before it is recorded or printed. [NOLOG] [SECRT]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from dkify import config, emit, paths

SCHEMA = "dk.routine-run.v1"
TIERS = ("read", "file", "pr", "sweep")
STATES = ("running", "finished", "abandoned")
OUTCOMES = ("done", "would", "refused", "failed")
CLASSES = ("bug", "improve", "unknown")
SOURCE_STATUS = ("ok", "unavailable")

_FILE = frozenset({"issue.create", "issue.comment", "issue.reopen", "issue.update"})
#: The action kinds each tier allows. `read` records only; the others add to `file`.
ALLOWED: dict[str, frozenset[str]] = {
    "read": frozenset(),
    "file": _FILE,
    "pr": _FILE | {"branch.push", "pr.open", "pr.comment", "pr.arm", "pr.update-branch", "pr.close"},
    "sweep": _FILE | {"ref.delete", "worktree.prune"},
}
#: Built-in ceilings; `[routines.tiers]` overrides them. A routine in neither is refused.
CEILINGS = {"triage": "file", "security": "file", "prs": "pr", "sweep": "sweep", "hygiene": "pr", "ci": "file",
            "digest": "read", "evals": "pr", "experiments": "pr", "closeout": "file", "factory": "file",
            "system": "pr", "reliability": "file"}

#: Routines with a built-in runner: `dkify routine <name>` runs `dkify.routine_<name>.cmd`.
RUNNERS = ("triage", "prs", "sweep", "hygiene", "ci", "digest", "evals", "experiments", "closeout")

NAME = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")
CAUSE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,119}$")
MARKER = re.compile(r"<!-- dk-routine:([a-z][a-z0-9-]*):([a-z0-9][a-z0-9._-]{0,119}) -->")


class RoutineError(Exception):
    """A refusal with its reason; the CLI prints it and exits 1 (2 for usage)."""

    def __init__(self, message: str, code: int = 1) -> None:
        super().__init__(message)
        self.code = code


@dataclass
class Run:
    routine: str
    repo: str
    run_id: str
    tier: str
    dry_run: bool
    head_sha: str | None
    state: str = "running"
    started: str = ""
    ended: str | None = None
    sources: list[dict] = field(default_factory=list)
    actions: list[dict] = field(default_factory=list)
    findings: list[dict] = field(default_factory=list)
    abandon_reason: str | None = None

    def record(self) -> dict:
        return {"schema": SCHEMA, **asdict(self)}

    @classmethod
    def load(cls, path: Path) -> Run:
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise RoutineError(f"{path} is not a readable routine record ({type(exc).__name__})") from exc
        if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
            raise RoutineError(f"{path} is not a {SCHEMA} record")
        doc.pop("schema")
        try:
            return cls(**doc)
        except TypeError as exc:
            raise RoutineError(f"{path} has fields {SCHEMA} does not define") from exc

    def taken(self) -> list[dict]:
        """Actions that wrote something."""
        return [a for a in self.actions if a["outcome"] == "done"]


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def redact(text: str) -> str:
    from dkify import gates

    return gates.redact(text).replace(str(Path.home()), "~")


def marker(name: str, cause: str) -> str:
    if not NAME.match(name) or not CAUSE.match(cause):
        raise RoutineError(f"a marker needs a routine name and a cause key in lowercase kebab form: {name!r} {cause!r}", 2)
    return f"<!-- dk-routine:{name}:{cause} -->"


def markers_in(text: str) -> list[tuple[str, str]]:
    return MARKER.findall(text or "")


def cause_key(text: str) -> str:
    """A cause key from free text: lowercase, kebab, bounded."""
    key = re.sub(r"[^a-z0-9._-]+", "-", text.lower()).strip("-.")
    return (key or "unknown")[:120]


def store(project: Path) -> Path:
    cfg = config.load(project)[0]
    rel = str(config.get(cfg, "routines.store", ".dk/runs/routines") or ".dk/runs/routines")
    return (project / rel).resolve()


def ceiling(project: Path, name: str) -> str:
    cfg = config.load(project)[0]
    tier = config.get(cfg, f"routines.tiers.{name}", None) or CEILINGS.get(name)
    if tier is None:
        raise RoutineError(f"routine {name} has no tier: set [routines.tiers] {name} = \"read|file|pr|sweep\"")
    if tier not in TIERS:
        raise RoutineError(f"[routines.tiers] {name} = {tier!r} is none of: {', '.join(TIERS)}")
    return tier


def _dir(project: Path, name: str, dry_run: bool) -> Path:
    if not NAME.match(name):
        raise RoutineError(f"a routine name is lowercase kebab-case: {name!r}", 2)
    base = store(project) / name
    return base / "dry-run" if dry_run else base


def _write(path: Path, run: Run) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(run.record(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _head(project: Path) -> str | None:
    from dkify import proc

    try:
        code, out, _, _ = proc.run(["git", "rev-parse", "HEAD"], cwd=project, timeout=30, watchdog=False)
    except OSError:
        return None
    return out.decode().strip() if code == 0 else None


def _repo(project: Path) -> str:
    from dkify import proc

    try:
        code, out, _, _ = proc.run(["git", "remote", "get-url", "origin"], cwd=project, timeout=30, watchdog=False)
    except OSError:
        return project.name
    url = out.decode().strip() if code == 0 else ""
    m = re.search(r"github\.com[:/]+([^/]+/[^/]+?)(\.git)?$", url)
    return m.group(1) if m else project.name


def open_run(project: Path, name: str, dry_run: bool = False) -> Run | None:
    """The routine's open run (its pointer's record while that says `running`), else None."""
    d = _dir(project, name, dry_run)
    pointer = d / "flight"
    if not pointer.is_file():
        return None
    run_id = pointer.read_text(encoding="utf-8").strip()
    path = d / f"{run_id}.json"
    if not path.is_file():
        return None
    run = Run.load(path)
    return run if run.state == "running" else None


def _require(project: Path, name: str, dry_run: bool) -> tuple[Run, Path]:
    run = open_run(project, name, dry_run)
    if run is None:
        raise RoutineError(f"routine {name} has no open {'dry ' if dry_run else ''}run: `dkify routine begin {name}`")
    return run, _dir(project, name, dry_run) / f"{run.run_id}.json"


def begin(project: Path, name: str, tier: str | None = None, dry_run: bool = False, repo: str | None = None) -> Run:
    top = ceiling(project, name)
    tier = tier or top
    if tier not in TIERS:
        raise RoutineError(f"tier {tier!r} is none of: {', '.join(TIERS)}", 2)
    if not ALLOWED[tier] <= ALLOWED[top]:
        raise RoutineError(f"tier {tier} is above routine {name}'s ceiling ({top})")
    d = _dir(project, name, dry_run)
    d.mkdir(parents=True, exist_ok=True)
    pointer = d / "flight"
    run = Run(routine=name, repo=repo or _repo(project), tier=tier, dry_run=dry_run, head_sha=_head(project),
              run_id=time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + secrets.token_hex(3), started=_now())
    if dry_run:  # a dry run never holds or checks single flight; it only replaces its own pointer
        _write(d / f"{run.run_id}.json", run)
        tmp = d / f".flight.{os.getpid()}.tmp"
        tmp.write_text(run.run_id + "\n", encoding="utf-8")
        os.replace(tmp, pointer)
        _began(run)
        return run
    held = open_run(project, name)
    if held is not None:
        raise RoutineError(f"routine {name} already has an open run {held.run_id} (started {held.started}); "
                           f"finish it, or `dkify routine abandon {name} --reason …` if it died")
    _write(d / f"{run.run_id}.json", run)
    try:
        fd = os.open(pointer, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:  # a finished or abandoned run's pointer: replace it under an exclusive claim
        _replace_stale(project, name, d, pointer, run)
    else:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(run.run_id + "\n")
    _began(run)
    return run


def _began(run: Run) -> None:
    emit.event("routine.begin", f"{run.routine} {run.run_id} began [{run.tier}{', dry run' if run.dry_run else ''}]",
               routine=run.routine, run_id=run.run_id, tier=run.tier, dry_run=run.dry_run)


def _replace_stale(project: Path, name: str, d: Path, pointer: Path, run: Run) -> None:
    """Point `flight` at `run` when the run it names is closed. The check and the replace happen under `flight.lock`
    (O_EXCL), so two racers cannot both see the same stale pointer and both win."""
    lock = d / "flight.lock"
    try:
        fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        (d / f"{run.run_id}.json").unlink(missing_ok=True)
        raise RoutineError(f"routine {name} is being started by another process ({lock} exists; remove it if no "
                           "begin is running)") from None
    try:
        os.close(fd)
        held = open_run(project, name)
        if held is not None:
            (d / f"{run.run_id}.json").unlink(missing_ok=True)
            raise RoutineError(f"routine {name} already has an open run {held.run_id}")
        tmp = d / f".flight.{os.getpid()}.tmp"
        tmp.write_text(run.run_id + "\n", encoding="utf-8")
        os.replace(tmp, pointer)
    finally:
        lock.unlink(missing_ok=True)


def record_source(project: Path, name: str, source: str, status: str, detail: str = "", dry_run: bool = False) -> Run:
    if status not in SOURCE_STATUS:
        raise RoutineError(f"a source's status is ok or unavailable, not {status!r}", 2)
    run, path = _require(project, name, dry_run)
    run.sources.append({"name": source, "status": status, "detail": redact(detail)})
    _write(path, run)
    return run


def check_action(run: Run, kind: str) -> str | None:
    """Why `kind` is refused for this run, or None."""
    if kind not in ALLOWED[run.tier]:
        return "tier"
    return None


def record_action(project: Path, name: str, kind: str, target: str, cause: str, outcome: str = "done",
                  reason: str = "", dry_run: bool = False) -> dict:
    """Record one action; refused when above the tier. A dry run's actions are `would`, whatever was asked."""
    run, path = _require(project, name, dry_run)
    action = append_action(run, kind, target, cause, outcome, reason)
    _write(path, run)
    return action


def append_action(run: Run, kind: str, target: str, cause: str, outcome: str = "done", reason: str = "") -> dict:
    if outcome not in OUTCOMES:
        raise RoutineError(f"an action's outcome is one of {', '.join(OUTCOMES)}, not {outcome!r}", 2)
    why = check_action(run, kind)
    if why:
        outcome, reason = "refused", why
    elif run.dry_run and outcome == "done":
        outcome = "would"
    action = {"kind": kind, "target": redact(target), "cause": cause, "outcome": outcome, "reason": redact(reason)}
    run.actions.append(action)
    emit.event("routine.action", f"{run.routine}: {kind} {action['target']} {outcome}", routine=run.routine,
               run_id=run.run_id, **action)
    return action


def record_finding(project: Path, name: str, cause: str, klass: str, title: str, source: str = "",
                   evidence: str = "", dry_run: bool = False) -> Run:
    run, path = _require(project, name, dry_run)
    append_finding(run, cause, klass, title, source, evidence)
    _write(path, run)
    return run


def fingerprint(evidence: str) -> str:
    import hashlib

    return hashlib.sha256(redact(evidence).encode("utf-8")).hexdigest()[:16]


def append_finding(run: Run, cause: str, klass: str, title: str, source: str = "", evidence: str = "") -> dict:
    if klass not in CLASSES:
        raise RoutineError(f"a finding's class is one of {', '.join(CLASSES)}, not {klass!r}", 2)
    if not CAUSE.match(cause):
        raise RoutineError(f"a cause key is lowercase kebab form: {cause!r}", 2)
    finding = {"cause": cause, "class": klass, "title": redact(title), "source": source,
               "fingerprint": fingerprint(evidence)}
    run.findings.append(finding)
    return finding


def close(project: Path, run: Run, state: str, reason: str | None = None) -> Run:
    run.state, run.ended = state, _now()
    if reason is not None:
        run.abandon_reason = redact(reason)
    _write(_dir(project, run.routine, run.dry_run) / f"{run.run_id}.json", run)
    emit.event("routine.close", f"{run.routine} {run.run_id} {state}", routine=run.routine, run_id=run.run_id,
               state=state, dry_run=run.dry_run)
    return run


def finish(project: Path, name: str, dry_run: bool = False) -> Run:
    run, _ = _require(project, name, dry_run)
    return close(project, run, "finished")


def abandon(project: Path, name: str, reason: str) -> Run:
    if not reason.strip():
        raise RoutineError("abandon needs --reason: why the open run will never finish", 2)
    run, _ = _require(project, name, False)
    return close(project, run, "abandoned", reason)


def save(project: Path, run: Run) -> None:
    _write(_dir(project, run.routine, run.dry_run) / f"{run.run_id}.json", run)


def latest(project: Path, name: str, dry_run: bool = False, run_id: str | None = None) -> Run | None:
    d = _dir(project, name, dry_run)
    if run_id:
        path = d / f"{run_id}.json"
        return Run.load(path) if path.is_file() else None
    runs = sorted(p for p in d.glob("*.json") if not p.name.startswith("."))
    if not runs:
        return None
    # run ids sort by their second; within one second the random suffix says nothing, so the flight pointer
    # (the run begun last) breaks the tie
    second = runs[-1].name[:16]
    tied = [p for p in runs if p.name[:16] == second]
    pointer = d / "flight"
    named = pointer.read_text(encoding="utf-8").strip() if pointer.is_file() else ""
    pick = next((p for p in tied if p.stem == named), tied[-1])
    return Run.load(pick)


# --- CLI -------------------------------------------------------------------------------------------------------

def _human(run: Run) -> str:
    taken = len(run.taken())
    return (f"{run.routine} {run.run_id} [{run.tier}{', dry run' if run.dry_run else ''}] {run.state}: "
            f"{len(run.sources)} source(s), {len(run.findings)} finding(s), {taken} write(s), "
            f"{sum(a['outcome'] == 'refused' for a in run.actions)} refused")


def cmd_routine(args: argparse.Namespace) -> int:
    project = paths.find_project()
    if project is None:
        emit.event("routine.error", "not in a dkify project (no .dk/config.toml above here)")
        return 2
    try:
        return _dispatch(project, args)
    except RoutineError as exc:
        emit.event("routine.refused", str(exc), reason=str(exc))
        return exc.code
    except config.ConfigError as exc:
        emit.event("routine.refused", str(exc), reason=str(exc))
        return 1


def _dispatch(project: Path, args: argparse.Namespace) -> int:
    a, name, dry = args.action, args.name, getattr(args, "dry_run", False)
    if a == "marker":
        text = marker(name, args.arg or "")
        emit.result({"marker": text}, text)
        return 0
    if a == "begin":
        run = begin(project, name, args.tier, dry)
        emit.event("routine.begin", f"{name}: run {run.run_id} open [{run.tier}]", run_id=run.run_id, tier=run.tier,
                   dry_run=dry)
        emit.result(run.record(), _human(run))
        return 0
    if a == "source":
        if not args.arg or not args.status:
            raise RoutineError("source needs a source name and --status ok|unavailable", 2)
        run = record_source(project, name, args.arg, args.status, args.detail or "", dry)
        emit.result({"run_id": run.run_id, "source": run.sources[-1]}, f"{name}: source {args.arg} {args.status}")
        return 0
    if a == "action":
        if not args.arg or args.target is None or not args.cause:
            raise RoutineError("action needs a kind, --target and --cause", 2)
        action = record_action(project, name, args.arg, args.target, args.cause, args.outcome or "done",
                               args.detail or "", dry)
        emit.result({"action": action}, f"{name}: {args.arg} {action['outcome']}"
                    + (f" ({action['reason']})" if action["reason"] else ""))
        return 1 if action["outcome"] == "refused" else 0
    if a == "finding":
        if not args.cause or not args.klass or not args.title:
            raise RoutineError("finding needs --cause, --class and --title", 2)
        run = record_finding(project, name, args.cause, args.klass, args.title, args.arg or "", args.detail or "", dry)
        emit.result({"finding": run.findings[-1]}, f"{name}: finding {args.cause} [{args.klass}]")
        return 0
    if a == "finish":
        run = finish(project, name, dry)
        emit.event("routine.finish", f"{name}: run {run.run_id} finished", run_id=run.run_id)
        emit.result(run.record(), _human(run))
        return 0
    if a == "abandon":
        run = abandon(project, name, args.detail or "")
        emit.event("routine.abandon", f"{name}: run {run.run_id} abandoned", run_id=run.run_id)
        emit.result(run.record(), _human(run))
        return 0
    if a == "show":
        run = latest(project, name, dry, args.run)
        if run is None:
            emit.result({"routine": name, "run": None}, f"{name}: no {'dry ' if dry else ''}runs recorded")
            return 3
        emit.result(run.record(), _human(run))
        return 0
    if a in RUNNERS:
        import importlib

        return importlib.import_module(f"dkify.routine_{a}").cmd(project, args)
    raise RoutineError(f"unknown action {a!r}", 2)


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("routine", help="the routine contract: run records, single flight, tiers, markers; "
                                       "triage runs dk-routine-triage")
    p.add_argument("action", choices=["begin", "source", "action", "finding", "finish", "abandon", "show", "marker",
                                      *RUNNERS],
                   help="begin|finish|abandon a run; record a source, action or finding on the open run; show the "
                        "latest record; print a marker; " + "|".join(RUNNERS) + ": run that dk-routine-* end to end")
    p.add_argument("name", nargs="?", default="triage",
                   help="the routine (lowercase kebab, e.g. triage); a runner verb ignores it")
    p.add_argument("arg", nargs="?",
                   help="source: its name; action: its kind (e.g. issue.create); finding: its source; marker: the cause")
    p.add_argument("--tier", choices=TIERS, help="begin: the run's tier (default: the routine's ceiling)")
    p.add_argument("--dry-run", action="store_true",
                   help="work on the routine's dry run: kept apart, no single flight, writes nothing a real run reads")
    p.add_argument("--status", choices=SOURCE_STATUS, help="source: whether it answered")
    p.add_argument("--target", help="action: what it acted on (an issue number, a ref)")
    p.add_argument("--cause", help="action, finding: the cause key the marker carries")
    p.add_argument("--outcome", choices=["done", "failed"], help="action: done (the default) or failed")
    p.add_argument("--class", dest="klass", choices=CLASSES, help="finding: bug, improve or unknown")
    p.add_argument("--title", help="finding: one line")
    p.add_argument("--detail", "--evidence", "--reason", dest="detail",
                   help="source: what it said; finding: the evidence; action: the reason; abandon: why")
    p.add_argument("--run", help="show: a run id instead of the latest")
    p.add_argument("--repo", help="a runner verb: owner/name (default: origin's)")
    p.add_argument("--from", dest="source_dir",
                   help="a runner verb: read its JSON facts (issues.json, runs.json, prs.json, …) from this directory "
                        "and write there instead of GitHub (fixtures)")
    p.add_argument("--verdict", action="store_true",
                   help="a runner verb that reads a published verdict: compare the declared pins against its images")
    p.set_defaults(fn=cmd_routine)
