"""dkify's own incidents (#552): crashes, hook errors, slow hooks and friction an agent reports,
kept on this machine so they can be fixed in the dkify checkout and later offered upstream.
A slow hook is dkify's own time over its 80 ms budget: what a tag's `command` check takes on an
edit is the project's, and is never an incident here.

    ~/.dk/feedback/<fp>.json          one dk.dkify-incident.v1 record per fingerprint
    ~/.dk/feedback/occurrences.jsonl  every occurrence, appended

The fingerprint is version (major.minor) + kind + command + exception type + innermost dkify
frame (file:function, no line), so the same bug in 3.6.1 and 3.6.4 is one incident. Recording
never raises: a broken record must not turn a dkify bug into a second one. Text is redacted
(credential shapes) and paths under $HOME become `~` before anything is written.

    dkify feedback add "<what went wrong>" [--command X]
    dkify feedback list [--all] | show <fp> | fix <fp> --sha <sha> | wontfix <fp> | reopen <fp>
    dkify feedback send [<fp>] [--yes]   draft (or, with --yes, file) them on [feedback] repo via gh

Sending is the only network step: the draft holds kind, command, version, sha, exception type,
dkify frame, summary, count and allowlisted agent counts; never project names, paths or occurrence details. Nothing leaves
without --yes, and [feedback] share = "never" turns send off. A named <fp> sends only that incident. A
`hook_slow` record is a local measurement of dkify's own time, not an upstream bug: it is kept in
`~/.dk/feedback/` and never filed, so a cold hook cannot open an issue (#983).
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import sys
import time
import traceback
from pathlib import Path

from dkify import __version__, build_sha, emit, paths

SCHEMA = "dk.dkify-incident.v1"
AGENTS = ("claude", "codex", "omp", "unknown")
PACKAGE = Path(__file__).resolve().parent
HOST = (sys.platform, "%d.%d" % sys.version_info[:2])  # dk.incident.v1 `os` and `python`: this machine's
_PATH = re.compile(r"(?:~|[A-Za-z]:)?[/\\]\S*")  # an absolute or ~ path, anywhere in a string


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

        return config.get(config.load(project)[0], "feedback.capture", True) is True  # "true" is not true: no record
    except Exception:  # an unreadable config must not stop a crash being recorded
        return True


def agent_counts(rec: dict) -> dict[str, int]:
    """Keep bounded known counts; legacy/unattributed observations are unknown, never guessed."""
    remaining = max(0, int(rec.get("count", 0)))
    stored = rec.get("agent_counts")
    counts = {}
    for agent in AGENTS[:-1]:
        value = stored.get(agent, 0) if isinstance(stored, dict) else 0
        counts[agent] = min(remaining, max(0, value)) if type(value) is int else 0
        remaining -= counts[agent]
    counts["unknown"] = remaining
    return counts


def record(kind: str, command: str, *, exc: BaseException | None = None, message: str = "",
           project: Path | None = None, agent: str | None = None, **data: object) -> str | None:
    """Count one occurrence; returns the fingerprint, or None when capture is off or it failed."""
    try:
        if not capture_on(project):
            return None
        from dkify import report
        from dkify.taskrun import detect_agent

        exc_type = type(exc).__name__ if exc is not None else ""
        frame = _frame(exc)
        text = _scrub(message or (f"{exc_type}: {exc}" if exc is not None else ""))
        fp = fingerprint(kind, command, exc_type, frame, text if kind == "friction" else "")
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        root = store()
        root.mkdir(parents=True, exist_ok=True)
        path = root / f"{fp}.json"
        with (root / "occurrences.jsonl").open("a") as lock:  # one writer per fingerprint; append-only is the lock
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                rec = json.loads(path.read_text())
            except (OSError, ValueError):
                rec = {"schema": SCHEMA, "fp": fp, "kind": kind, "command": command, "exc_type": exc_type,
                       "frame": frame, "summary": report.normalise_error(text) if exc is not None else text[:300],
                       "first": now, "count": 0, "status": "open", "projects": []}
            who = agent if agent is not None else detect_agent()
            who = who if who in AGENTS else "unknown"
            counts = agent_counts(rec)
            counts[who] += 1
            rec.update(count=int(rec.get("count", 0)) + 1, last=now, version=__version__, sha=build_sha(),
                       agent=who, agent_counts=counts)
            if rec.get("status") == "fixed":
                rec["seen_after_fix"] = now  # doctor says whether this install even has the fix
            detail = _scrub(str(data))[:500] if data else None
            if exc is not None:  # the last occurrence's traceback, for `feedback show` (never in a send draft)
                rec["traceback"] = _scrub("".join(traceback.format_exception(exc)))[-4000:]
            if detail:
                rec["detail"] = detail
            if project is not None and project.name not in rec["projects"]:
                rec["projects"] = [*rec["projects"], project.name][-20:]
            _save(path, rec)
            lock.write(json.dumps({"ts": now, "fp": fp, "kind": kind, "command": command, "version": __version__,
                                   "project": project.name if project else None, "detail": detail, "agent": who}) + "\n")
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


def incident(rec: dict) -> dict:
    """The `dk.incident.v1` of one record (schemas/contracts/dk.incident.v1.md): no summary, path, project or traceback."""
    return {"schema": "dk.incident.v1", "fingerprint": f"dkfp{rec.get('fp')}", "kind": rec.get("kind"),
            "command": _PATH.sub("<path>", _scrub(str(rec.get("command") or ""))), "exc_type": rec.get("exc_type") or None,
            "dkify_version": rec.get("version"), "os": HOST[0], "python": HOST[1], "count": rec.get("count"),
            "first_seen": rec.get("first"), "last_seen": rec.get("last"), "status": rec.get("status", "open"),
            "fixed_in": rec["fixed_in"] if re.fullmatch(r"[0-9a-f]{7,40}", str(rec.get("fixed_in"))) else None}


def incident_v2(rec: dict) -> dict:
    return {**incident(rec), "schema": "dk.incident.v2", "agent_counts": agent_counts(rec)}


def _load(fp: str) -> tuple[Path, dict] | None:
    matches = [p for p in store().glob(f"{fp}*.json")] if fp and "/" not in fp else []
    if len(matches) != 1:
        return None
    return matches[0], json.loads(matches[0].read_text())


def _save(path: Path, rec: dict) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(rec, indent=2) + "\n")
    os.replace(tmp, path)


def source_checkout(project: Path | None) -> Path | None:
    from dkify import config

    raw = config.choice(config.load(project)[0], "feedback.source", "")
    return Path(os.path.expanduser(raw)) if raw else None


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
    if args.action == "send":
        return send(project, args.yes, args.fp)
    if args.action == "incidents":  # default DK-OS v1 pull, opt-in attributed v2; records only, never emit
        project_incident = incident_v2 if args.incident_schema == "dk.incident.v2" else incident
        sys.stdout.write("".join(json.dumps(project_incident(r), sort_keys=True, separators=(",", ":")) + "\n" for r in incidents()))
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
        if source is None:
            emit.event("feedback.error", "feedback fix needs [feedback] source: the dkify checkout where the fix "
                                        "commit lives; set it in ~/.dk/config.toml")
            return 2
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


def unsent() -> list[dict]:
    """Not wontfix, and new since it was last filed (never filed, or counted again since)."""
    return [r for r in incidents() if r.get("status") != "wontfix" and r.get("count", 0) > r.get("filed_count", 0)]


def draft(rec: dict) -> tuple[str, str]:
    title = f"dkify incident: {rec['kind']} in `{rec.get('command') or 'dkify'}`: {rec.get('summary', '')[:80]}"
    rows = [("kind", rec["kind"]), ("command", rec.get("command")), ("version", rec.get("version")),
            ("build", (rec.get("sha") or "")[:12]),
            ("agents", ", ".join(f"{a}: {n}" for a, n in agent_counts(rec).items() if n)),
            ("exception", rec.get("exc_type")), ("where", rec.get("frame")),
            ("seen", f"{rec.get('count', 1)}× from {rec.get('first', '')[:10]} to {rec.get('last', '')[:10]}"),
            ("status", rec.get("status") + (f" in {rec['fixed_in'][:12]}" if rec.get("fixed_in") else ""))]
    body = "\n".join([f"Reported by `dkify feedback send` (#552). Fingerprint `dkfp{rec['fp']}`.", "",
                      f"> {rec.get('summary', '')}", "", "| | |", "|---|---|",
                      *(f"| {k} | `{v}` |" for k, v in rows if v)])
    return title, body


def filable(rec: dict) -> bool:
    """Whether `send` may file this record upstream. A hook over its 80 ms budget is dkify's own local
    measurement (a cold import, a slow disk), not a bug a maintainer can act on from the issue: it stays
    on this machine so `feedback show` can still prove the timing (#983)."""
    return rec.get("kind") != "hook_slow"


def send(project: Path | None, yes: bool, fp: str | None = None) -> int:
    """`feedback send [<fp>]`: without --yes, write and show the draft; with it, file or comment via gh."""
    import subprocess

    from dkify import config

    cfg = config.load(project)[0]
    share = config.choice(cfg, "feedback.share", "ask")  # a misspelt "never" is not "ask": main() says it, exit 2
    if share == "never":
        emit.event("feedback.off", "not sent: [feedback] share = \"never\"")
        return 0
    repo, pending = config.choice(cfg, "feedback.repo", "data-kinetic/dkify"), unsent()
    recs, local = [r for r in pending if filable(r)], [r for r in pending if not filable(r)]
    if fp:
        found = _load(fp)
        if found is None:
            emit.event("feedback.error", f"no single incident matches {fp!r}; `dkify feedback list --all`")
            return 2
        _, named = found
        if not filable(named):
            emit.result({"sent": 0, "fp": named["fp"], "local_only": True},
                        f"{named['fp']} is a {named.get('kind')} record: it stays on this machine and is never filed "
                        "(`dkify feedback show` has the count and the timing)")
            return 0
        if not any(r["fp"] == named["fp"] for r in recs):
            emit.result({"sent": 0, "fp": named["fp"]},
                        f"{named['fp']} is {named.get('status', 'open')} with nothing new since it was last filed")
            return 0
        recs, local = [named], []  # the named one only: `send` used to file every pending incident (#981)
    quiet = f" ({len(local)} hook_slow record(s) stay local)" if local else ""
    if not recs:
        emit.result({"sent": 0, "local_only": len(local)},
                    f"nothing new to send{quiet}" if local else "nothing new to send")
        return 0
    drafts = [(r, *draft(r)) for r in recs]
    outbox = store() / "outbox.md"
    outbox.write_text("\n\n---\n\n".join(f"## {t}\n\n{b}" for _, t, b in drafts) + "\n")
    if not yes:
        emit.result({"draft": str(outbox), "incidents": len(drafts), "repo": repo, "local_only": len(local)},
                    f"{outbox.read_text()}\n{len(drafts)} incident(s) drafted in {outbox}{quiet}. Nothing was sent: "
                    f"review it, then `dkify feedback send --yes` files them on {repo}.")
        return 0
    filed = 0
    for rec, title, body in drafts:
        found = subprocess.run(["gh", "issue", "list", "--repo", repo, "--state", "all", "--search", f"dkfp{rec['fp']}",
                                "--json", "url", "--jq", ".[0].url // empty"], capture_output=True, text=True)
        if found.returncode:
            emit.event("feedback.error", f"gh could not search {repo} (`gh auth login`?); stopped after {filed}")
            return 1
        url = found.stdout.strip()
        cmd = ["gh", "issue", "comment", url, "--body", body] if url else \
              ["gh", "issue", "create", "--repo", repo, "--title", title, "--body", body]
        out = subprocess.run(cmd, capture_output=True, text=True)
        if out.returncode:
            emit.event("feedback.error", f"gh refused {rec['fp']}: {out.stderr.strip()[:200]}")
            return 1
        path = store() / f"{rec['fp']}.json"
        issue = url or (out.stdout.strip().splitlines() or [""])[-1]
        _save(path, {**rec, "issue": issue, "filed_count": rec.get("count", 0)})
        emit.event("feedback.sent", f"{rec['fp']} → {issue or 'new issue'}", fp=rec["fp"], repo=repo)
        filed += 1
    emit.result({"sent": filed, "repo": repo}, f"sent {filed} incident(s) to {repo}")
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
        stale: dict[tuple[str, str], list[str]] = {}  # (where the fix is, how to get it) -> fingerprints (#762)
        for r in recs:
            if r.get("status") == "fixed" and source and \
                    paths.git(source, "merge-base", "--is-ancestor", r["fixed_in"], installed) is None:
                tag = (paths.git(source, "tag", "--list", "v*", "--contains", r["fixed_in"], "--sort=v:refname") or "").split()
                stale.setdefault((f"release {tag[0]}", f"DKIFY_REF={tag[0]} bash {source}/install.sh") if tag else
                                 ("main, unreleased", f"bash {source}/install.sh (it installs main)") if paths.git(
                                     source, "merge-base", "--is-ancestor", r["fixed_in"], "origin/main") is not None else
                                 ("an unmerged branch only", "wait for it to reach main or a release: a feature branch "
                                  "is not an upgrade"), []).append(r["fp"][:8])
        out += [("warn", f"{len(fps)} incident(s) fixed in {where} that the installed dkify ({installed[:12]}) predates: "
                 + ", ".join(fps), fix) for (where, fix), fps in stale.items()]
    return out


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("feedback", help="dkify's own incidents on this machine: record, list, mark fixed")
    p.add_argument("action", choices=["add", "list", "show", "fix", "wontfix", "reopen", "send", "incidents"],
                   help="incidents: print each incident as one dk.incident.v1 JSON line (what dkify-ops pulls)")
    p.add_argument("fp", nargs="?", help="incident fingerprint (a unique prefix is enough); for send: the only one filed")
    p.add_argument("text", nargs="*", help="for add: what dkify did, and what you expected")
    p.add_argument("--command", dest="command_name", help="for add: the dkify command it concerns")
    p.add_argument("--sha", help="for fix: the dkify commit that fixes it")
    p.add_argument("--schema", dest="incident_schema", choices=["dk.incident.v1", "dk.incident.v2"],
                   default="dk.incident.v1", help="for incidents: v1 (default), or v2 with allowlisted agent counts")
    p.add_argument("--all", action="store_true", help="for list: include fixed and wontfix")
    p.add_argument("--yes", action="store_true", help="for send: file them (without it, only the draft is written)")
    p.set_defaults(fn=cmd_feedback)
