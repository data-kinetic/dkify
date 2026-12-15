"""One local Factory build lane. Reports are single-use and never authorize a merge."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
import uuid
from collections import Counter
from pathlib import Path

from dkify import config, emit, factory, features, intent, intent_sweep, paths, stage
from dkify.factory import Refused

HOLD = ("⏸", "⛔")


def _file(project: Path) -> Path:
    file = factory._file(project).with_name("build.json")
    if file.is_symlink():
        raise Refused("refusing redirected Factory build state")
    return file


def _idle(record: dict) -> dict:
    return {"state": "idle", **{key: record[key] for key in ("blockers", "history", "completed")}}


def _valid(record: dict) -> bool:
    def feature(name):
        return isinstance(name, str) and features.FEATURE_DIR.fullmatch(name)

    if (not isinstance(record, dict) or not isinstance(record.get("blockers"), dict)
            or not all(feature(k) and isinstance(v, str) and v.strip() for k, v in record["blockers"].items())
            or not isinstance(record.get("completed"), list) or not all(map(feature, record["completed"]))
            or not isinstance(record.get("history"), list) or not all(isinstance(h, dict) and feature(h.get("feature"))
                                                                     for h in record["history"])):
        return False
    if record.get("state") == "idle":
        return record == _idle(record)
    return (record.get("state") == "held" and feature(record.get("feature"))
            and record["feature"] not in record["blockers"] and record["feature"] not in record["completed"]
            and type(record.get("stage")) is int and record["stage"] > 0
            and type(record.get("rounds")) is int and 0 <= record["rounds"] < 3
            and isinstance(record.get("expires"), float) and math.isfinite(record["expires"])
            and all(isinstance(record.get(k), str) and record[k] for k in
                    ("worktree", "host", "intent", "brief", "claim", "digest"))
            and re.fullmatch(r"[0-9]{3,}", record["intent"]) is not None
            and re.fullmatch(record["intent"] + r"-[a-z0-9-]+\.md", record["brief"]) is not None
            and re.fullmatch(r"[0-9a-f]{64}", record["digest"]) is not None
            and re.fullmatch(r"[0-9a-f]{32}", record["claim"]) is not None)


def _read(file: Path) -> dict:
    try:
        record = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"state": "idle", "blockers": {}, "history": [], "completed": []}
    except ValueError:
        raise Refused("unreadable Factory build state") from None
    if not _valid(record):
        raise Refused("invalid Factory build state")
    if record["state"] == "held" and record["expires"] <= time.time():
        record["state"] = "expired"
    return record


def status(project: Path) -> dict:
    record = _read(_file(project))
    record.pop("claim", None)
    return record


def _remember(record: dict, name: str, event: str) -> None:
    entry = {"feature": name, "event": event, "at": time.time()}
    if name == record.get("feature"):
        entry.update(stage=record["stage"], rounds=record["rounds"])
    record["history"] = [*record["history"][-63:], entry]


def _check_owner(project: Path, record: dict, claim: str, *, stopping: bool = False) -> None:
    # A named stop can release an expired claim, never advance it or replace a successor.
    allowed = ("held", "expired") if stopping else ("held",)
    if (record["state"] not in allowed or not claim or claim != record["claim"]
            or record["worktree"] != str(project) or record["host"] != os.uname().nodename
            or (not stopping and record["expires"] <= time.time())):
        raise Refused("only the current build owner may report or advance")


def _issue(project: Path, record: dict) -> None:
    ttl = config.get(config.load(project)[0], "factory.claim_ttl_s", 21600)
    if type(ttl) is not int or not 0 < ttl <= 2**53:
        raise Refused("factory.claim_ttl_s must be a positive integer")
    record.update(state="held", worktree=str(project), host=os.uname().nodename,
                  expires=time.time() + ttl, claim=uuid.uuid4().hex, command=f"/dk-build {record['feature']}")


def _shape(sf: stage.StageFile | None) -> int | None:
    if (not sf or not sf.stages or sum(bool(stage.POINTER.match(line.strip())) for line in sf.lines) != 1
            or sum(bool(stage.PIPELINE.match(line.strip())) for line in sf.lines) != 1):
        raise Refused("missing or ambiguous stage status")
    numbers = [s.number for s in sf.stages]
    if min(numbers) < 1 or sorted(set(numbers)) != numbers or sf.pointer not in numbers:
        raise Refused("invalid stage numbers or pointer")
    current = next((s for s in sf.stages if not s.closed), None)
    if current is None:
        if sf.pipeline_state != "done":
            raise Refused("closed stages require a done pipeline")
        return None
    if current.number != sf.pointer or sf.pipeline_state not in ("planned", "in-progress"):
        raise Refused("pipeline must point to the first open stage")
    return current.number


def _landed_on_hold(project: Path, name: str, brief: str, sf: stage.StageFile) -> bool:
    """Verify closed stages and check the next stage in the same default-branch snapshot."""
    if not any(s.closed for s in sf.stages):
        return False

    def layout(plan):
        return [(s.number, s.title, s.closed) for s in plan.stages]

    branch = intent_sweep.default_branch(project)
    # Resolve both regular files together. A moving ref must not mix two plans.
    folder = f".dk/specs/{name}"
    spec, status = f"{folder}/spec.md", f"{folder}/{stage.FILE}"
    tree = branch and paths.git(project, "ls-tree", "-z", branch, "--", spec, status)
    blobs = {}
    for entry in (tree or "").split("\0"):
        header, _, path = entry.partition("\t")
        if header.startswith(("100644 blob ", "100755 blob ")):
            blobs[path] = header.split()[-1]
    linked = spec in blobs and paths.git(project, "cat-file", "blob", blobs[spec])
    if not linked or intent_sweep.spec_brief(linked.split("\n")) != brief:
        raise Refused(f"spec for {name} does not confirm {brief} on the default branch")
    text = status in blobs and paths.git(project, "cat-file", "blob", blobs[status])
    if text:
        landed = stage.parse_text(text)
        pointer = _shape(landed)
        if layout(landed) == layout(sf):
            return pointer is not None and landed.stage(pointer).glyph in HOLD
    raise Refused(f"closed stages for {name} are not verified on the default branch")


def _plan(project: Path, brief: Path, name: str, states=None) -> tuple[stage.StageFile, int | None, str]:
    """Check the local plan again on every report. Dependency-free reports need no Git sweep."""
    iid = brief.name.split("-", 1)[0]
    folder = features.resolve(project, name)
    spec = folder / "spec.md"
    if any(p.resolve() != p for p in (brief, spec, folder / stage.FILE)) or not brief.is_file():
        raise Refused("missing or redirected build input")
    if len(list(brief.parent.glob(f"{iid}-*.md"))) != 1:
        raise Refused("ambiguous build intent")
    sf = stage.load(folder)
    pointer = _shape(sf)
    assert sf is not None
    doc = intent.Document(brief)
    meta = doc.meta
    allowed = ("ready", "in-progress", "complete") if pointer is None else ("ready", "in-progress")
    if (meta.get("id") != iid or meta.get("status") not in allowed
            or meta.get("kind") == "spike" or intent.first_violation(doc)
            or (meta.get("features") and name not in meta["features"])):
        raise Refused("invalid or ineligible build intent")
    dependencies = meta.get("depends_on", [])
    if not isinstance(dependencies, list) or not all(isinstance(d, str) for d in dependencies):
        raise Refused("invalid build dependencies")
    if dependencies:
        if states is None:
            states = intent_sweep.sweep(project).states
        for dep in dependencies:
            if [s.derived for s in states if s.id == intent_sweep._dependency_id(dep)] != ["complete"]:
                raise Refused("unresolved or ambiguous build dependency")
    blockers = folder / "memory/blockers.md"
    if blockers.is_file() and intent_sweep.active_blockers(blockers.read_text(encoding="utf-8")):
        raise Refused("this feature has an active blocker")
    identity = [factory._digest(doc), spec.read_text(encoding="utf-8"), [(s.number, s.title) for s in sf.stages]]
    return sf, pointer, hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def _select(project: Path, record: dict, requested: str | None) -> dict:
    planning = factory._load(factory._file(project))
    report = intent_sweep.sweep(project)
    links = intent_sweep.spec_links(project)
    counts = Counter(s.id for s in report.states)
    complete = {s.id for s in report.states if counts[s.id] == 1 and s.derived == "complete"}
    index = intent_sweep._dependant_index(report)
    for item in sorted(report.states, key=lambda s: intent_sweep._priority(s, index.get(s.id, []))[0]):
        if (item.status not in ("ready", "in-progress") or item.kind == "spike" or item.missing
                or item.id in planning.get("pending", {})
                or (planning["state"] in ("held", "expired") and planning["intent"] == item.id)
                or any(intent_sweep._dependency_id(dep) not in complete for dep in item.depends_on)):
            continue
        for evidence in item.features:
            name = evidence.feature
            if (requested is not None and name != requested or name in record["blockers"] or name in record["completed"]
                    or name not in links.get(item.path.name, []) or evidence.ref or evidence.blockers):
                continue
            sf, pointer, digest = _plan(project, item.path, name, report.states)
            if pointer is None or sf.stage(pointer).glyph in HOLD:
                continue
            if _landed_on_hold(project, name, item.path.name, sf):
                continue
            record.update(feature=name, intent=item.id, brief=item.path.name, stage=pointer, rounds=0, digest=digest)
            _issue(project, record)
            _remember(record, name, "build")
            return record
    if requested is not None:
        raise Refused(f"feature {requested} is not eligible")
    return record


def _current(project: Path, record: dict) -> tuple[stage.StageFile, int | None]:
    sf, pointer, digest = _plan(project, project / ".dk/intents" / record["brief"], record["feature"])
    if digest != record["digest"] or record["stage"] not in {s.number for s in sf.stages}:
        raise Refused("the claimed build plan changed")
    return sf, pointer


def build(project: Path, *, feature: str | None = None, claim: str | None = None, resume: str | None = None) -> dict:
    file = _file(project)
    with factory._exclusive(file):
        record = _read(file)
        if record["state"] == "idle":
            if claim is not None or resume is not None:
                raise Refused("no active build to advance or resume")
            record = _select(project, record, feature)
        else:
            name = record["feature"]
            if feature is not None or record["worktree"] != str(project) or record["host"] != os.uname().nodename:
                raise Refused("build lane occupied in its original worktree")
            expired = record["state"] == "expired"
            if expired:
                if resume != name or claim is not None:
                    raise Refused(f"expired build requires --resume {name}")
            elif resume is not None or (claim is not None and claim != record["claim"]):
                raise Refused("stale build claim")
            sf, pointer = _current(project, record)
            if pointer is not None and not expired and (claim is None or pointer == record["stage"]):
                raise Refused("build lane occupied, use --claim after stage closure")
            if _landed_on_hold(project, name, record["brief"], sf):
                raise Refused(f"stage {pointer} of {name} is on hold on the default branch")
            if not expired:
                _check_owner(project, record, record["claim"])
            if pointer is None:
                _remember(record, name, "completed")
                record["completed"].append(name)
                record = _select(project, _idle(record), None)
            else:
                if pointer < record["stage"] or sf.stage(pointer).glyph in HOLD:
                    raise Refused("stage moved backwards or is on hold")
                if pointer != record["stage"]:
                    record.update(stage=pointer, rounds=0)
                _issue(project, record)
                _remember(record, name, "resume" if expired else "advance")
        factory._save(file, record)
        return record


def report(project: Path, claim: str, number: int, *, result: str | None = None, reason: str | None = None) -> dict:
    file = _file(project)
    with factory._exclusive(file):
        record = _read(file)
        _check_owner(project, record, claim, stopping=reason is not None and result is None)
        if number != record["stage"]:
            raise Refused("report does not match the claimed stage")
        # A human stop remains possible after a prerequisite fails or local closure awaits a merge.
        if reason is None:
            sf, pointer = _current(project, record)
            if pointer != number or sf.stage(number).glyph in HOLD:
                raise Refused("report does not match the current open stage")
        if reason is not None:
            if result is not None or not reason.strip():
                raise Refused("block requires a reason")
            reason = reason.strip()
        elif result not in ("red", "green"):
            raise Refused("round requires a red or green result")
        elif result == "red":
            record["rounds"] += 1
            if record["rounds"] == 3:
                reason = f"red-after-3-rounds: {number}"
        _check_owner(project, record, claim, stopping=reason is not None and result is None)
        name = record["feature"]
        _remember(record, name, reason or result or "block")
        if reason:
            record["blockers"][name] = reason
            factory._save(file, _idle(record))
            return {"state": "blocked", "feature": name, "stage": number, "rounds": record["rounds"], "blocker": reason}
        _issue(project, record)
        factory._save(file, record)
        return record


def clear(project: Path, feature: str) -> dict:
    file = _file(project)
    with factory._exclusive(file):
        record = _read(file)
        if feature not in record["blockers"]:
            raise Refused("feature has no Factory blocker")
        del record["blockers"][feature]
        _remember(record, feature, "clear")
        if record["state"] == "expired":
            record["state"] = "held"  # preserve its timestamp, never renew another owner's claim
        factory._save(file, record)
        return {"state": "cleared", "feature": feature}


def run(args) -> int:
    root = paths.find_project()
    if root is None or paths.git_root(root) is None:
        emit.event("error", "Factory requires a dkify Git checkout", log=False)
        return 2
    try:
        if args.action == "build":
            result = build(root, feature=args.feature, claim=args.claim, resume=args.resume)
        elif args.action == "clear":
            result = clear(root, args.feature)
        elif args.action == "round":
            result = report(root, args.claim, args.stage, result=args.result)
        else:
            result = report(root, args.claim, args.stage, reason=args.reason)
    except (Refused, features.FeatureError, intent_sweep.SweepError, intent.IntentError,
            config.ConfigError, OSError, ValueError) as exc:
        emit.event("error", str(exc), log=False)
        return 1
    emit.event(f"factory.{args.action}", f"build lane {result['state']}", feature=result.get("feature"))
    emit.result(result, json.dumps(result, sort_keys=True))
    return 0


def register(verbs) -> None:
    start = verbs.add_parser("build", help="claim the next staged feature or verify a stage handoff")
    choice = start.add_mutually_exclusive_group()
    choice.add_argument("--feature", help="choose this eligible feature by full name")
    choice.add_argument("--claim", help="advance the current claim after stage closure")
    choice.add_argument("--resume", metavar="FEATURE", help="recover an expired claim in its original checkout")
    start.set_defaults(fn=run)
    for verb, description in (("round", "record a fix result"), ("block", "stop for a person-only decision")):
        parser = verbs.add_parser(verb, help=description)
        parser.add_argument("--claim", required=True, help="latest build claim ID, consumed on use")
        parser.add_argument("--stage", required=True, type=int, help="current stage number")
        if verb == "round":
            parser.add_argument("--result", required=True, choices=("red", "green"), help="observed result")
        else:
            parser.add_argument("reason", help="decision or merge blocker")
        parser.set_defaults(fn=run)
    release = verbs.add_parser("clear", help="clear one named Factory build blocker")
    release.add_argument("feature", help="blocked feature's full name")
    release.set_defaults(fn=run)
