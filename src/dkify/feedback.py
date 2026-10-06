"""dkify's own incidents (#552): crashes, hook errors, slow hooks and friction an agent reports,
kept on this machine so they can be fixed in the dkify checkout and later offered upstream.

    ~/.dk/feedback/<fp>.json          one dk.dkify-incident.v1 record per fingerprint
    ~/.dk/feedback/occurrences.jsonl  every occurrence, appended

The fingerprint is version (major.minor) + kind + command + exception type + innermost dkify
frame (file:function, no line), so the same bug in 3.6.1 and 3.6.4 is one incident. Recording
never raises: a broken record must not turn a dkify bug into a second one. Text is redacted
(credential shapes) and paths under $HOME become `~` before anything is written.

    dkify feedback add "<what went wrong>" [--command X]
    dkify feedback list [--all] | show <fp> | fix <fp> --sha <sha> | wontfix <fp> | reopen <fp>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
import traceback
from pathlib import Path

from dkify import __version__, build_sha, emit, paths

SCHEMA = "dk.dkify-incident.v1"
KINDS = ("exception", "hook_error", "hook_slow", "friction")
STATUSES = ("open", "fixed", "wontfix")
PACKAGE = Path(__file__).resolve().parent


def store() -> Path:
    return paths.dk_home() / "feedback"


def _scrub(text: str) -> str:
    from dkify import gates

    return gates.redact(text).replace(str(Path.home()), "~")


def _frame(exc: BaseException | None) -> str:
    """The innermost frame inside the dkify package: `dkify/hooks.py:plan_gate`."""
    if exc is None:
        return ""
    inside = [f for f in traceback.extract_tb(exc.__traceback__) if Path(f.filename).resolve().is_relative_to(PACKAGE)]
    if not inside:
        return ""
    return f"dkify/{Path(inside[-1].filename).resolve().relative_to(PACKAGE)}:{inside[-1].name}"


def fingerprint(kind: str, command: str, exc_type: str = "", frame: str = "", text: str = "") -> str:
    minor = ".".join(__version__.split(".")[:2])
    return hashlib.sha256(f"{minor}|{kind}|{command}|{exc_type}|{frame}|{text}".encode()).hexdigest()[:16]


def capture_on(project: Path | None) -> bool:
    try:
        from dkify import config

        return config.get(config.load(project)[0], "feedback.capture", True) is not False
    except Exception:  # an unreadable config must not stop a crash being recorded
        return True


def record(kind: str, command: str, *, exc: BaseException | None = None, message: str = "",
           project: Path | None = None, **data: object) -> str | None:
    """Count one occurrence; returns the fingerprint, or None when capture is off or it failed."""
    try:
        if not capture_on(project):
            return None
        from dkify import report

        exc_type = type(exc).__name__ if exc is not None else ""
        frame = _frame(exc)
        text = _scrub(message or (f"{exc_type}: {exc}" if exc is not None else ""))
        fp = fingerprint(kind, command, exc_type, frame, text if kind == "friction" else "")
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        root = store()
        root.mkdir(parents=True, exist_ok=True)
        path = root / f"{fp}.json"
        try:
            rec = json.loads(path.read_text())
        except (OSError, ValueError):
            rec = {"schema": SCHEMA, "fp": fp, "kind": kind, "command": command, "exc_type": exc_type,
                   "frame": frame, "summary": report.normalise_error(text) if exc is not None else text[:300],
                   "first": now, "count": 0, "status": "open", "projects": []}
        rec.update(count=int(rec.get("count", 0)) + 1, last=now, version=__version__, sha=build_sha())
        if rec.get("status") == "fixed":
            rec["seen_after_fix"] = now  # doctor says whether this install even has the fix
        if project is not None and project.name not in rec["projects"]:
            rec["projects"] = [*rec["projects"], project.name][-20:]
        tmp = root / f".{fp}.{os.getpid()}.tmp"
        tmp.write_text(json.dumps(rec, indent=2) + "\n")
        os.replace(tmp, path)
        occurrence = {"ts": now, "fp": fp, "kind": kind, "command": command, "version": __version__,
                      "project": project.name if project else None, "detail": _scrub(str(data))[:500] if data else None}
        with (root / "occurrences.jsonl").open("a") as fh:
            fh.write(json.dumps(occurrence) + "\n")
        if project is not None:
            emit._append_event({"ts": now, "event": "incident", "fp": fp, "kind": kind, "command": command})
        return fp
    except Exception:
        return None


def incidents() -> list[dict]:
    out = []
    for path in sorted(store().glob("*.json")):
        try:
            rec = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if rec.get("schema") == SCHEMA:
            out.append(rec)
    return sorted(out, key=lambda r: r.get("last", ""), reverse=True)


def _load(fp: str) -> tuple[Path, dict] | None:
    matches = [p for p in store().glob(f"{fp}*.json")] if fp and "/" not in fp else []
    if len(matches) != 1:
        return None
    return matches[0], json.loads(matches[0].read_text())


def _save(path: Path, rec: dict) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(rec, indent=2) + "\n")
    os.replace(tmp, path)


def source_checkout(project: Path | None) -> Path:
    from dkify import config

    return Path(os.path.expanduser(str(config.get(config.load(project)[0], "feedback.source", "~/Code/dkify"))))


def cmd_feedback(args: argparse.Namespace) -> int:
    project = paths.find_project()
    if args.action == "add":
        args.text = [w for w in (args.fp, *args.text) if w]  # argparse puts the first word in fp
        if not args.text:
            emit.event("feedback.error", "feedback add needs the text: what dkify did, and what you expected")
            return 2
        fp = record("friction", args.command_name or "", message=" ".join(args.text), project=project)
        if fp is None:
            emit.event("feedback.off", "not recorded: [feedback] capture = false")
            return 0
        emit.result({"fp": fp}, f"recorded {fp}; `dkify feedback list` shows it")
        return 0
    if args.action == "list":
        rows = [r for r in incidents() if args.all or r.get("status") == "open"]
        human = "\n".join(f"{r['fp']}  {r['kind']:10} ×{r.get('count', 1):<3} {r.get('status', 'open'):7} "
                          f"{r.get('last', '')[:10]}  {r.get('command') or '-'}: {r.get('summary', '')[:70]}" for r in rows)
        emit.result({"incidents": rows}, human or "no open dkify incidents on this machine")
        return 0
    found = _load(args.fp or "")
    if found is None:
        emit.event("feedback.error", f"no single incident matches {args.fp!r}; `dkify feedback list --all`")
        return 2
    path, rec = found
    if args.action == "show":
        emit.result(rec, json.dumps(rec, indent=2))
        return 0
    if args.action == "fix":
        if not args.sha:
            emit.event("feedback.error", "feedback fix needs --sha: the dkify commit that fixes it")
            return 2
        source = source_checkout(project)
        if paths.git(source, "cat-file", "-e", f"{args.sha}^{{commit}}") is None:
            emit.event("feedback.error", f"{args.sha} is not a commit in {source} ([feedback] source); fetch it first")
            return 2
        rec.update(status="fixed", fixed_in=args.sha)
        _save(path, rec)
        emit.result(rec, f"{rec['fp']} fixed in {args.sha[:12]}. Install it: DKIFY_SOURCE={source} bash {source}/install.sh")
        return 0
    rec["status"] = "wontfix" if args.action == "wontfix" else "open"
    _save(path, rec)
    emit.result(rec, f"{rec['fp']} is {rec['status']}")
    return 0


def doctor_findings() -> list[tuple[str, str, str]]:
    """Open incidents, and fixes this install predates (needs the source checkout to tell)."""
    recs = incidents()
    out = []
    open_ = [r for r in recs if r.get("status") == "open"]
    if open_:
        out.append(("warn", f"{len(open_)} open dkify incident(s) on this machine (crashes, hook errors, friction)",
                    "`dkify feedback list`; fix them in the dkify checkout, then `dkify feedback fix <fp> --sha <sha>`"))
    installed = build_sha()
    if installed:
        try:
            source = source_checkout(paths.find_project())
        except Exception:
            source = None
        for r in recs:
            if r.get("status") == "fixed" and source and \
                    paths.git(source, "merge-base", "--is-ancestor", r["fixed_in"], installed) is None:
                out.append(("warn", f"incident {r['fp']} is fixed in {r['fixed_in'][:12]}, but the installed dkify "
                            f"({installed[:12]}) predates it", f"DKIFY_SOURCE={source} bash {source}/install.sh"))
    return out


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("feedback", help="dkify's own incidents on this machine: record, list, mark fixed")
    p.add_argument("action", choices=["add", "list", "show", "fix", "wontfix", "reopen"])
    p.add_argument("fp", nargs="?", help="incident fingerprint (a unique prefix is enough)")
    p.add_argument("text", nargs="*", help="for add: what dkify did, and what you expected")
    p.add_argument("--command", dest="command_name", help="for add: the dkify command it concerns")
    p.add_argument("--sha", help="for fix: the dkify commit that fixes it")
    p.add_argument("--all", action="store_true", help="for list: include fixed and wontfix")
    p.set_defaults(fn=cmd_feedback)
