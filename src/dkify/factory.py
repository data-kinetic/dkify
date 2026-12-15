"""Local Factory coordination. The CLI records decisions and never runs a build or a merge."""

from __future__ import annotations

import fcntl
import hashlib
import json
import math
import os
import re
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from dkify import config, emit, features, intent, intent_sweep, paths, stage


class Refused(Exception):
    """A named blocker. Leave existing evidence intact."""


def _file(project: Path) -> Path:
    base = paths.connection_root(project)
    file = base / ".dk/runs/factory/plan.json"
    if file.resolve() != file:
        raise Refused("refusing redirected Factory state")
    return file


@contextmanager
def _exclusive(file: Path):
    file.parent.mkdir(parents=True, exist_ok=True)
    # A process crash releases the kernel lock. Never unlink it and race a second inode.
    flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW
    with os.fdopen(os.open(file.with_suffix(".lock"), flags, 0o600), "r+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refused("planning state busy") from None
        yield


def _save(file: Path, state: dict) -> None:
    temp = file.with_name(f".{file.name}.{uuid.uuid4().hex}")
    with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as stream:
        stream.write(json.dumps(state, sort_keys=True) + "\n")
    temp.replace(file)


def _load(file: Path) -> dict:
    try:
        record = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"state": "idle"}
    except ValueError:
        raise Refused(f"unreadable planning record at {file}") from None
    if (not isinstance(record, dict) or record.get("state") not in ("held", "done", "abandoned")
            or not all(isinstance(record.get(k), str) and record[k] for k in
                       ("intent", "brief", "holder", "host", "worktree"))
            or not isinstance(record.get("expires"), float) or not math.isfinite(record["expires"])
            or not re.fullmatch(r"[0-9]{3,}-[a-z0-9-]+\.md", record["brief"])
            or not isinstance(record.get("planned"), dict) or not isinstance(record.get("pending", {}), dict)
            or not all(isinstance(saved, dict) for saved in record.get("pending", {}).values())
            or not re.fullmatch(r"[a-f0-9]{64}", str(record.get("digest", "")))
            or (record["state"] == "held" and not isinstance(record.get("claim"), str))):
        raise Refused(f"invalid planning record at {file}")
    if record["state"] == "held" and not re.fullmatch(r"[a-f0-9]{32}", record["claim"]):
        raise Refused("planning claim ID is invalid")
    if record["state"] == "held" and record["expires"] <= time.time():
        record["state"] = "expired"
    return record


def status(project: Path) -> dict:
    record = _load(_file(project))
    record.pop("claim", None)
    record["pending"] = {
        iid: {field: saved.get(field) for field in ("host", "worktree")}
        for iid, saved in record.get("pending", {}).items()
    }
    return record


def _digest(doc: intent.Document) -> str:
    """Planning updates status, date and feature linkage. The rest of the brief is fixed."""
    meta = {k: v for k, v in doc.meta.items() if k not in ("features", "status", "updated")}
    data = json.dumps([meta, doc.body], sort_keys=True).encode()
    return hashlib.sha256(data).hexdigest()


def _check_dependencies(state: intent_sweep.State, report: intent_sweep.Report) -> None:
    for dependency in state.depends_on:
        parent = intent_sweep._dependency_id(dependency)
        if [s.derived for s in report.states if s.id == parent] != ["complete"]:
            raise Refused("a planning dependency is unresolved or ambiguous")


def _pick(project: Path, requested: str | None, planned: dict) -> intent.Document:
    report = intent_sweep.sweep(project)
    queue = intent_sweep.recommend(project, report)
    by_id: dict[str, list[intent_sweep.State]] = {}
    for state in report.states:
        by_id.setdefault(state.id, []).append(state)
    for iid in queue.candidates:
        if requested is not None and requested != iid:
            continue
        matches = by_id[iid]
        if len(matches) != 1:
            raise Refused(f"ambiguous intent {iid}")
        path = matches[0].path
        if iid in planned or matches[0].status != "ready":
            continue
        if matches[0].kind == "spike":
            if requested:
                raise Refused("a spike follows the research workflow, outside staged planning")
            continue
        _check_dependencies(matches[0], report)
        doc = intent.Document(path)
        if (doc.meta.get("id") != iid or doc.meta.get("status") != "ready"
                or intent.first_violation(doc) or doc.meta.get("features")):
            raise Refused(f"invalid planning input for intent {iid}")
        return doc
    raise Refused(f"intent {requested} is not eligible" if requested else "no eligible unplanned intent")


def _recover(project: Path, iid: str, pending: dict) -> tuple[intent.Document, str]:
    saved = pending.get(iid)
    if (not isinstance(saved, dict) or saved.get("worktree") != str(project)
            or saved.get("host") != os.uname().nodename):
        raise Refused("no interrupted plan to resume in this worktree")
    report = intent_sweep.sweep(project)
    matches = [s for s in report.states if s.id == iid]
    if len(matches) != 1 or matches[0].path.name != saved.get("brief"):
        raise Refused("the original intent is unavailable or ambiguous")
    state = matches[0]
    doc = intent.Document(state.path)
    if (doc.meta.get("status") not in ("ready", "in-progress") or state.derived != "in-progress"
            or state.kind == "spike" or intent.first_violation(doc) or _digest(doc) != saved.get("digest")):
        raise Refused("resume needs the original eligible brief and its unfinished feature")
    _check_dependencies(state, report)
    links = intent_sweep.spec_links(project).get(state.path.name, [])
    if len(links) != 1 or (doc.meta["features"] and doc.meta["features"] != links):
        raise Refused("resume requires exactly one matching local specification")
    return doc, links[0]


def claim(project: Path, requested: str | None = None, *, resume: str | None = None) -> dict:
    file = _file(project)
    with _exclusive(file):
        previous = _load(file)
        if previous["state"] == "held":
            raise Refused(f"planning lane occupied by {previous['holder']} on {previous['host']}")
        planned = previous.get("planned", {})
        pending = previous.get("pending", {})
        if previous["state"] == "expired":
            pending[previous["intent"]] = {k: previous[k] for k in ("worktree", "host", "brief", "digest")}
        if resume is not None:
            doc, feature = _recover(project, resume, pending)
            command = f"/dk-auto --resume {feature}"
        else:
            # A sibling cannot tell whether another worktree already created the spec.
            reserved = {i: r for i, r in pending.items() if r.get("worktree") != str(project)
                        or r.get("host") != os.uname().nodename}
            doc = _pick(project, requested, {**planned, **reserved})
            command = f"/dk-auto .dk/intents/{doc.path.name}"
        pending.pop(doc.meta["id"], None)
        path = doc.path
        if path.is_symlink() or not re.fullmatch(r"[0-9]{3,}-[a-z0-9-]+\.md", path.name):
            raise Refused("invalid brief path")
        ttl = config.get(config.load(project)[0], "factory.claim_ttl_s", 21600)
        if type(ttl) is not int or ttl <= 0 or ttl > 2**53:
            raise Refused("factory.claim_ttl_s must be a positive integer")
        start = time.time()
        record = {"state": "held", "intent": path.name.split("-", 1)[0], "brief": path.name,
                  "claim": uuid.uuid4().hex, "digest": _digest(doc), "planned": planned,
                  "holder": f"pid-{os.getpid()}", "host": os.uname().nodename,
                  "worktree": str(project), "started": start, "expires": start + ttl,
                  "pending": pending, "command": command, "next": "/dk-stage init"}
        _save(file, record)
        return {k: v for k, v in record.items() if k != "pending"}


def finish(project: Path, token: str, reason: str | None = None) -> dict:
    file = _file(project)
    with _exclusive(file):
        record = _load(file)
        if (record["state"] != "held" or not token or record.get("claim") != token
                or record["worktree"] != str(project) or record["host"] != os.uname().nodename):
            raise Refused("only the current owner may release this planning lane")
        if reason is not None:
            if not reason.strip():
                raise Refused("abandon requires a reason")
            if intent_sweep.spec_links(project).get(record["brief"]):
                record.setdefault("pending", {})[record["intent"]] = {
                    k: record[k] for k in ("worktree", "host", "brief", "digest")
                }
            record.update(state="abandoned", reason=reason.strip())
        else:
            brief = project / ".dk/intents" / record["brief"]
            if brief.is_symlink() or not brief.is_file():
                raise Refused("claimed intent is missing or redirected")
            doc = intent.Document(brief)
            if (intent.first_violation(doc) or _digest(doc) != record["digest"]
                    or doc.meta.get("status") not in ("ready", "in-progress")):
                raise Refused("intent changed during planning")
            report = intent_sweep.sweep(project)
            current = [s for s in report.states if s.id == record["intent"]]
            if len(current) != 1 or current[0].path != brief:
                raise Refused("claimed intent is unavailable or ambiguous")
            _check_dependencies(current[0], report)
            matches = intent_sweep.spec_links(project).get(record["brief"], [])
            if len(matches) != 1:
                raise Refused("expected one feature naming the claimed intent in its spec header")
            folder = features.specs_dir(project) / matches[0]
            if doc.meta["features"] and doc.meta["features"] != matches:
                raise Refused("the intent and feature name different plans")
            sf = stage.load(folder)
            if (not sf or sf.pointer is None or sum(s.number == sf.pointer for s in sf.stages) != 1
                    or (folder / stage.FILE).is_symlink()):
                raise Refused("feature has no valid stage pointer")
            if record["expires"] <= time.time():
                raise Refused("claim expired while verifying the feature")
            record["planned"][record["intent"]] = folder.name
            record.update(state="done", feature=folder.name)
        for key in ("claim", "command", "next"):
            record.pop(key)
        _save(file, record)
        return {k: v for k, v in record.items() if k != "pending"}


def run(args) -> int:
    root = paths.find_project()
    if root is None or paths.git_root(root) is None:
        emit.event("error", "Factory requires a dkify Git checkout", log=False)
        return 2
    try:
        if args.action == "status":
            from dkify import factory_build

            result = status(root)
            result["build"] = factory_build.status(root)
        elif args.done or args.abandon is not None:
            result = finish(root, args.claim, args.abandon)
        elif args.claim is not None:
            raise Refused("use --claim only with --done or --abandon")
        else:
            result = claim(root, args.intent, resume=args.resume)
    except (Refused, intent_sweep.SweepError, intent.IntentError, config.ConfigError, OSError, ValueError) as exc:
        emit.event("error", str(exc), log=False)
        return 1
    if args.action != "status":
        emit.event("factory.plan", f"planning lane {result['state']}", intent=result["intent"])
    emit.result(result, json.dumps(result, sort_keys=True))
    return 0


def register(sub) -> None:
    from dkify import factory_build

    parser = sub.add_parser("factory", help="coordinate local planning and bounded build stages")
    verbs = parser.add_subparsers(dest="action", required=True)
    plan = verbs.add_parser("plan", help="claim the next intent, finish a plan or record a blocker")
    group = plan.add_mutually_exclusive_group()
    group.add_argument("--intent", help="choose this eligible intent ID instead of the queue head")
    group.add_argument("--resume", metavar="ID", help="reclaim an interrupted partial plan in its original worktree")
    group.add_argument("--done", action="store_true", help="release after verifying the feature and its stage pointer")
    group.add_argument("--abandon", metavar="REASON", help="release with a named blocker")
    plan.add_argument("--claim", help="the current planning claim ID for --done or --abandon")
    plan.set_defaults(fn=run)
    verbs.add_parser("status", help="inspect the local planning and build lanes").set_defaults(fn=run)
    factory_build.register(verbs)
