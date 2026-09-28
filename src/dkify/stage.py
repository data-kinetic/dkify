"""`dkify stage status|next|close`: the stage-status.md checkpoint a cold session resumes from.

Phase (structure, from /dk-tasks) ≠ stage (a PR, from /dk-stage) ≠ wave (a parallel
batch, from the graph). The file format (share/templates/stage-status.md):

    **Pipeline state**: init | in-progress | closing | done
    **Current stage pointer**: Stage 2
    ## Stage 2 — Refresh endpoint + client ⏳
    **Entry gate**: … / **Exit gate type**: runtime-green | code-only-safe / **Exit gate**: …
    **Task range**: T018-T031,T040
    **PR**: … / **Merge sha**: …
    ## Cumulative production state        (append-only table)
    **Next action**: …                    (ALWAYS the last line, never empty)

Invariants: stage numbers never change; a closed (✅) stage is immutable; every close adds
at least one production-state row (or the sentinel "no runtime state changed"); a
deferral carries a tag from the closed vocabulary below.
"""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from dkify import emit

FILE = "stage-status.md"
GLYPH = "[✅⏳⏸⛔]"
PIPELINE = re.compile(r"^\*\*Pipeline state\*\*:\s*(?P<v>.*)$")
POINTER = re.compile(r"^\*\*Current stage pointer\*\*:\s*Stage\s*(?P<n>\d+)")
LAST_UPDATED = re.compile(r"^\*\*Last updated by\*\*:")
HEADING = re.compile(rf"^##\s+Stage\s+(?P<n>\d+)\s*[—\-–]\s*(?P<title>.+?)\s*(?P<glyph>{GLYPH})?️?\s*$")
SECTION = re.compile(r"^##\s+")
FIELD = re.compile(r"^\*\*(?P<k>Entry gate|Exit gate type|Exit gate|Task range|Delegated via|PR|Merge sha|Closed by)\*\*:\s*(?P<v>.*)$")
STAGE_ROW = re.compile(rf"^-\s*(?P<glyph>{GLYPH})️?\s*(?P<id>T\d+)\b")
DEFERRED_ROW = re.compile(r"^-\s*⏸️?\s*(?P<id>T\d+)\b\s*[—\-–:]*\s*(?P<tag>[a-z-]+):")
NEXT_LINE = re.compile(r"^\*\*Next action\*\*:\s*(?P<v>.*)$")
NEXT_HEADING = re.compile(r"^##\s+Next action\s*$", re.I)
PROD_HEADING = re.compile(r"^##\s+Cumulative production state\s*$", re.I)
RANGE_PART = re.compile(r"T(?P<lo>\d+)(?:\s*[-–—]\s*T?(?P<hi>\d+))?")
DEFER_TAGS = ("hardware-block", "operator-sign-off", "dependent-task", "scope-split", "risk-defer")
SENTINEL = "no runtime state changed"
FIELD_KEYS = {"Entry gate": "entry_gate", "Exit gate type": "exit_gate_type", "Exit gate": "exit_gate",
              "Task range": "task_range", "Delegated via": "delegated_via", "PR": "pr", "Merge sha": "merge_sha",
              "Closed by": "closed_by"}


class StageError(Exception):
    pass


@dataclass
class Stage:
    number: int
    title: str
    glyph: str
    start: int            # heading line index
    end: int              # exclusive
    fields: dict[str, str] = field(default_factory=dict)
    deferred: dict[str, str] = field(default_factory=dict)  # id -> tag

    @property
    def closed(self) -> bool:
        return self.glyph == "✅"

    def ranges(self) -> list[tuple[int, int]]:
        return parse_range(self.fields.get("task_range", ""))

    def contains(self, task_id: str) -> bool:
        n = int(task_id[1:])
        return any(lo <= n <= hi for lo, hi in self.ranges())

    def as_dict(self) -> dict:
        return {"number": self.number, "title": self.title, "glyph": self.glyph, "closed": self.closed,
                **self.fields, "deferred": self.deferred}


@dataclass
class StageFile:
    path: Path
    lines: list[str]
    pipeline_state: str | None
    pointer: int | None
    stages: list[Stage]
    next_action: str
    next_action_last: bool

    def stage(self, number: int) -> Stage:
        for s in self.stages:
            if s.number == number:
                return s
        raise StageError(f"{self.path.name} has no Stage {number}")


def parse_range(text: str) -> list[tuple[int, int]]:
    """`T010-T017,T050` → [(10, 17), (50, 50)]."""
    found = []
    for m in RANGE_PART.finditer(text):
        lo = int(m.group("lo"))
        hi = int(m.group("hi")) if m.group("hi") else lo
        found.append((min(lo, hi), max(lo, hi)))
    return found


def parse_text(text: str, path: Path = Path(FILE)) -> StageFile:
    lines = text.lstrip("﻿").splitlines()
    pipeline = pointer = None
    stages: list[Stage] = []
    next_action = ""
    next_index = None
    in_next_section = False
    for i, line in enumerate(lines):
        s = line.strip()
        if (m := PIPELINE.match(s)) and pipeline is None:
            pipeline = m.group("v").strip()
        elif (m := POINTER.match(s)) and pointer is None:
            pointer = int(m.group("n"))
        if SECTION.match(s):
            in_next_section = bool(NEXT_HEADING.match(s))
            if in_next_section:
                next_index = i
        if (m := NEXT_LINE.match(s)):
            next_action, next_index = m.group("v").strip(), i
        elif in_next_section and s and not SECTION.match(s):
            next_action, next_index = s, i  # legacy form: the section's last non-empty line
        if (m := HEADING.match(s)):
            if stages:
                stages[-1].end = i
            stages.append(Stage(int(m.group("n")), m.group("title").strip(), m.group("glyph") or "⏳", i, len(lines)))
        elif SECTION.match(s) and stages and stages[-1].end == len(lines):
            stages[-1].end = i
        elif stages and stages[-1].end == len(lines):
            if (m := FIELD.match(s)):
                stages[-1].fields[FIELD_KEYS[m.group("k")]] = m.group("v").strip()
            elif (m := DEFERRED_ROW.match(s)):
                stages[-1].deferred[m.group("id")] = m.group("tag")
    last_content = max((i for i, l in enumerate(lines) if l.strip()), default=None)
    return StageFile(path, lines, pipeline, pointer, stages, next_action,
                     next_index is not None and next_index == last_content and bool(next_action))


def load(feature_dir: Path) -> StageFile | None:
    path = feature_dir / FILE
    if not path.is_file():
        return None
    return parse_text(path.read_text(encoding="utf-8"), path)


def write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.dkify-tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def deferral_tag(row, stage: Stage) -> str | None:
    """The closed-vocabulary tag for a ⏸ row: from the tasks.md note
    `(deferred — operator-sign-off: …)` or the stage's `**Deferred from Stage N**` list."""
    note = re.search(r"\(deferred\b[^)\n]*\)", row.raw)
    text = note.group(0) if note else ""
    for tag in DEFER_TAGS:
        if re.search(rf"\b{tag}\b", text):
            return tag
    tag = stage.deferred.get(row.id)
    return tag if tag in DEFER_TAGS else None


def signed_off(feature_dir: Path, task_id: str) -> bool:
    doc = feature_dir / "verification" / f"{task_id}.md"
    if not doc.is_file():
        return False
    m = re.search(r"^\*\*Signed-off-by\*\*:[ \t]*(\S.*)$", doc.read_text(encoding="utf-8"), re.M)
    return bool(m)


# ----------------------------------------------------------------------------- evidence and closure

CLOSED_BY = re.compile(r"^(?P<sha>[0-9a-f]{40})\s*·\s*CI\s+(?P<url>\S+)\s*·\s*(?P<conclusion>[\w-]+)\s*·\s*recorded\s+"
                       r"(?P<at>\S+)(?:\s*·\s*source:\s*(?P<source>gh|actions|manual))?\s*$")
CLOSURES = ("verified", "claimed", "unverifiable", "contradicted", "open")
PASSING = ("success", "skipped", "neutral")


def parse_evidence(value: str | None) -> dict | None:
    """`**Closed by**: <sha> · CI <url> · <conclusion> · recorded <ts> · source: <src>` (3.0's format)."""
    m = CLOSED_BY.match(value.strip()) if value else None
    return None if m is None else {"sha": m["sha"], "ci_url": m["url"], "ci_conclusion": m["conclusion"],
                                   "recorded_at": m["at"], "source": m["source"] or "manual"}


def evidence_line(ev: dict) -> str:
    return (f"**Closed by**: {ev['sha']} · CI {ev['ci_url']} · {ev['ci_conclusion']} · recorded {ev['recorded_at']}"
            f" · source: {ev['source']}")


def with_evidence(sf: StageFile, stage: Stage, ev: dict) -> tuple[list[str], str | None, bool]:
    """(new lines, replaced line or None, changed). One Closed by line per stage; the same sha, CI
    run and conclusion again is a no-op; nothing else in the file moves."""
    lines = list(sf.lines)
    for i in range(stage.start + 1, stage.end):
        fm = FIELD.match(lines[i].strip())
        if fm and fm.group("k") == "Closed by":
            old = parse_evidence(fm.group("v"))
            if old and all(old[k] == ev[k] for k in ("sha", "ci_url", "ci_conclusion")):
                return lines, None, False
            replaced, lines[i] = lines[i].strip(), evidence_line(ev)
            return lines, replaced, True
    anchor = max((i for i in range(stage.start + 1, stage.end) if FIELD.match(lines[i].strip())), default=stage.start)
    lines.insert(anchor + 1, evidence_line(ev))
    return lines, None, True


def closure(project: Path, stage: Stage, default: str | None) -> tuple[str, str | None]:
    """verified | claimed | unverifiable | contradicted | open, and why it is not verified.
    The ✅ mark is the claim; evidence without it proves nothing is closed."""
    from dkify import paths

    ev = parse_evidence(stage.fields.get("closed_by"))
    if not stage.closed:
        return "open", None
    if ev is None:
        return "claimed", "✅ with no **Closed by** evidence"
    sha = ev["sha"]
    if paths.git(project, "cat-file", "-e", f"{sha}^{{commit}}") is None:
        return "unverifiable", f"{sha[:12]} is not in this clone; run `git fetch`"
    if ev["ci_conclusion"] not in PASSING:
        return "contradicted", f"CI concluded {ev['ci_conclusion']} for {sha[:12]}"
    if default is None:
        return "unverifiable", "no default branch to judge against (set origin/HEAD, or create main)"
    if paths.git(project, "merge-base", "--is-ancestor", sha, default) is None:
        return "contradicted", f"{sha[:12]} is not on {default}"
    return "verified", None


def _gh(project: Path, *args: str) -> str | None:
    import subprocess

    try:
        out = subprocess.run(["gh", *args], cwd=project, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout if out.returncode == 0 else None


NO_SOURCE = "run `gh auth login`, or pass --sha REV --ci-url URL --ci-conclusion CONCLUSION"


def gather(project: Path, pr: str | None, sha: str | None, ci_url: str | None, conclusion: str | None) -> dict:
    """Evidence from gh (--pr), the Actions environment (--sha inside GitHub Actions), or by hand."""
    import json

    from dkify import paths

    source = "manual"
    if pr:
        view = _gh(project, "pr", "view", str(pr).lstrip("#"), "--json", "mergeCommit,state")
        if view is None:
            raise StageError(f"`gh pr view {pr}` failed (gh missing or not authenticated): {NO_SOURCE}")
        data = json.loads(view)
        if data.get("state") != "MERGED" or not data.get("mergeCommit"):
            raise StageError(f"PR {pr} is {str(data.get('state', 'unknown')).lower()}, not merged: nothing closed it yet")
        sha, source = data["mergeCommit"]["oid"], "gh"
    elif sha and not ci_url and os.environ.get("GITHUB_ACTIONS") == "true":
        env = os.environ
        ci_url = f"{env.get('GITHUB_SERVER_URL', 'https://github.com')}/{env.get('GITHUB_REPOSITORY')}/actions/runs/{env.get('GITHUB_RUN_ID')}"
        source = "actions"
    if not sha:
        raise StageError(f"no evidence source: pass --pr N, or {NO_SOURCE}")
    full = (paths.git(project, "rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}") or "").strip()
    if not re.fullmatch(r"[0-9a-f]{40}", full):
        raise StageError(f"{sha} is not a commit in this clone; run `git fetch`")
    if source == "gh" and not (ci_url and conclusion):
        runs = json.loads(_gh(project, "run", "list", "--commit", full, "--json", "url,conclusion,status") or "[]")
        if not runs:
            raise StageError(f"no CI run found for {full[:12]}; pass --ci-url and --ci-conclusion")
        if any(r.get("status") != "completed" for r in runs):
            raise StageError(f"CI on {full[:12]} is still running; record the evidence once it has concluded")
        failed = [r for r in runs if r.get("conclusion") not in PASSING]
        pick = (failed or runs)[0]
        ci_url, conclusion = ci_url or pick["url"], conclusion or pick["conclusion"]
    if not (ci_url and conclusion):
        raise StageError(f"no CI evidence for {full[:12]}: {NO_SOURCE}")
    if not ci_url.startswith("https://"):
        raise StageError(f"--ci-url must be an https URL, got {ci_url!r}")
    return {"sha": full, "ci_url": ci_url, "ci_conclusion": conclusion,
            "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "source": source}


def _load(args):
    """(project, feature_dir, stage_file) or an exit code — evidence and verify need no tasks.md."""
    from dkify import features, paths

    project = paths.find_project()
    if project is None:
        emit.event("error", "not inside a dkify project (no .dk/config.toml); run `dkify init`", log=False)
        return 2
    try:
        feature_dir = features.resolve(project, args.feature)
    except features.FeatureError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    sf = load(feature_dir)
    if sf is None:
        emit.event("error", f"{feature_dir.name}: no {FILE}; run /dk-stage init", log=False)
        return 3
    return project, feature_dir, sf


def record(project: Path, sf: StageFile, stage: Stage, ev: dict) -> tuple[bool, str | None]:
    lines, replaced, changed = with_evidence(sf, stage, ev)
    if changed:
        write_atomic(sf.path, "\n".join(lines) + "\n")
        if replaced:
            emit.warn(f"Stage {stage.number}: replaced {replaced}")
    emit.event("stage.evidence", f"Stage {stage.number}: {evidence_line(ev)}" + ("" if changed else " (unchanged)"),
               stage=stage.number, evidence=ev, changed=changed, replaced=replaced)
    return changed, replaced


def cmd_evidence(args) -> int:
    ctx = _load(args)
    if isinstance(ctx, int):
        return ctx
    project, feature_dir, sf = ctx
    try:
        stage = sf.stage(args.stage if args.stage is not None else (sf.pointer or 0))
        ev = gather(project, args.pr, args.sha, args.ci_url, args.ci_conclusion)
    except StageError as exc:
        emit.event("error", f"{exc}; nothing was written", log=False)
        return 2
    changed, replaced = record(project, sf, stage, ev)
    emit.result({"feature": feature_dir.name, "stage": stage.number, "evidence": ev, "changed": changed,
                 "replaced": replaced}, f"Stage {stage.number}: evidence {'recorded' if changed else 'unchanged'}")
    return 0


def cmd_verify(args) -> int:
    ctx = _load(args)
    if isinstance(ctx, int):
        return ctx
    project, feature_dir, sf = ctx
    doc = view(project, feature_dir, sf, 2)
    default, rows = doc["default_branch"], doc["stages"]
    for r in rows:
        level = {"claimed": "warn  ", "contradicted": "error ", "unverifiable": "warn  "}.get(r["closure"], "      ")
        emit.say(f"{level}Stage {r['id']} — {r['title']}: {r['closure']}"
                 + (f" ({r['closure_reason']})" if r["closure_reason"] else ""))
    bad = [r for r in rows if r["closure"] in ("claimed", "unverifiable", "contradicted")]
    emit.result(view(project, feature_dir, sf, 1) if args.v1 else doc,
                f"{feature_dir.name}: " + ", ".join(f"{k} {sum(r['closure'] == k for r in rows)}" for k in CLOSURES))
    if default is None and any(r["evidence"] for r in rows if r["closure"] != "open"):
        emit.event("error", "no default branch (origin/HEAD, main or master) to judge evidence against", log=False)
        return 2
    if args.strict and bad:
        for r in bad:
            emit.event("stage.unverified", f"Stage {r['id']} is {r['closure']}: {r['closure_reason']}", log=False)
        return 1
    return 1 if any(r["closure"] == "contradicted" for r in rows) else 0


# ----------------------------------------------------------------------------- dk.stage-status v1 / v2

V1, V2 = "dk.stage-status.v1", "dk.stage-status.v2"
STATES = {"✅": "closed", "⏳": "open", "⏸": "deferred", "⛔": "blocked"}
PIPELINES = ("init", "in-progress", "closing", "done")
STAMP = re.compile(r"(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})(?::(\d{2}))?(Z|[+-]\d{2}:?\d{2})?")
AS_OF = re.compile(r"\(as of (\d{4}-\d{2}-\d{2})\)")


def updated_at(sf: StageFile) -> str | None:
    """**Last updated by** time (zoneless = UTC), else the title's `as of` date at 00:00Z."""
    for line in sf.lines:
        if LAST_UPDATED.match(line.strip()) and (m := STAMP.search(line)):
            zone = m[4] or "Z"
            zone = zone if zone == "Z" or ":" in zone else f"{zone[:3]}:{zone[3:]}"
            return f"{m[1]}T{m[2]}:{m[3] or '00'}{zone}"
    m = AS_OF.search(sf.lines[0]) if sf.lines else None
    return f"{m[1]}T00:00:00Z" if m else None


def view(project: Path, feature_dir: Path, sf: StageFile, version: int = 2) -> dict:
    """The machine-readable stage view: v1 is release/3.0's frozen shape, v2 adds closure."""
    from dkify import paths, tasks
    from dkify.graph import id_key

    ids = []
    if (feature_dir / "tasks.md").is_file():
        ids = sorted(tasks.parse(feature_dir / "tasks.md").by_id(), key=id_key)
    default = paths.default_branch(project) if version == 2 else None
    stages = []
    for s in sf.stages:
        mark = HEADING.match(sf.lines[s.start].strip())["glyph"]
        met = "met" if s.closed else "pending"
        entry = s.fields.get("entry_gate")
        entry_met = "met" if s.closed or (sf.pointer is not None and s.number <= sf.pointer) else "pending"
        kind = s.fields.get("exit_gate_type", "")
        row = {"id": s.number, "title": s.title, "state": STATES.get(mark or "", "unknown"),
               "task_ids": [t for t in ids if s.contains(t)],
               "deferred_task_ids": sorted(s.deferred, key=id_key),
               "entry_gates": [{"type": "prerequisite", "condition": entry, "state": entry_met}] if entry else [],
               "exit_gates": [{"type": kind if kind in ("runtime-green", "code-only-safe") else "unspecified",
                               "condition": s.fields["exit_gate"], "state": met}] if s.fields.get("exit_gate") else []}
        if version == 2:
            closed, why = closure(project, s, default)
            row.update(closure=closed, closure_reason=why, evidence=parse_evidence(s.fields.get("closed_by")))
        stages.append(row)
    doc = {"schema": V2 if version == 2 else V1, "feature": feature_dir.name}
    if version == 2:
        doc["default_branch"] = default
    return {**doc, "pipeline_state": sf.pipeline_state if sf.pipeline_state in PIPELINES else "unknown",
            "pointer": sf.pointer, "next_action": sf.next_action or "", "updated_at": updated_at(sf), "stages": stages}


def schema(v1: dict) -> dict:
    """dk.stage-status.v2, generated from the frozen v1 schema: a strict superset."""
    import copy

    doc = copy.deepcopy(v1)
    doc["$id"] = doc["$id"].replace(V1, V2)
    doc["title"] = "dkify stage status with closure (stage-status.md)"
    doc["description"] = ("dkify.stage.view(..., version=2): every dk.stage-status.v1 field, plus each stage's "
                          "closure derived from its **Closed by** evidence and the default branch.")
    doc["properties"]["schema"] = {"const": V2}
    doc["properties"]["default_branch"] = {"type": ["string", "null"],
                                           "description": "The ref ancestry was judged against; null without one."}
    doc["required"] = [*doc["required"], "default_branch"]
    item = doc["properties"]["stages"]["items"]
    evidence = {"sha": {"type": "string", "pattern": "^[0-9a-f]{40}$"}, "ci_url": {"type": "string", "pattern": "^https://"},
                "ci_conclusion": {"type": "string", "minLength": 1}, "recorded_at": {"type": "string", "format": "date-time"},
                "source": {"enum": ["gh", "actions", "manual"]}}
    item["properties"].update(
        closure={"enum": list(CLOSURES), "description": "Derived; `state` still comes from the mark alone."},
        closure_reason={"type": ["string", "null"], "maxLength": 200},
        evidence={"type": ["object", "null"], "additionalProperties": False, "required": list(evidence),
                  "properties": evidence})
    item["required"] = [*item["required"], "closure", "closure_reason", "evidence"]
    return doc


# ----------------------------------------------------------------------------- cli


def register(sub) -> None:
    p = sub.add_parser("stage", help="stage-status.md: status, next action, close a stage")
    ssub = p.add_subparsers(dest="stage_action", metavar="<action>", required=True)
    for name, fn, text in (
        ("status", cmd_status, "current stage, its tasks' states and the Next action (exit 3: no stage-status.md)"),
        ("next", cmd_next, "the Next action and the runnable tasks of the current stage"),
        ("close", cmd_close, "verify the stage's tasks landed (or are tagged deferrals), mark it ✅, advance"),
        ("evidence", cmd_evidence, "record the commit and CI run that closed a stage (**Closed by**)"),
        ("verify", cmd_verify, "derive every stage's closure from its evidence (exit 1 on contradicted; --strict: "
                               "also claimed or unverifiable)"),
    ):
        q = ssub.add_parser(name, help=text)
        q.add_argument("--feature", help="feature name, number or slug (default: the current branch's feature)")
        q.add_argument("--stage", type=int, help="stage number (default: the current stage pointer)")
        q.set_defaults(fn=fn)
        if name == "close":
            q.add_argument("--next-action", help="required: the new Next action line (never empty)")
            q.add_argument("--prod", action="append", default=[], metavar="CHANGE|WHERE|REVERSAL",
                           help="a production-state row to append (repeatable); default is the sentinel "
                                f"'{SENTINEL}'")
            q.add_argument("--pr", help="record the stage's PR (URL or #number)")
            q.add_argument("--merge-sha", help="record the stage's merge commit")
            q.add_argument("--no-evidence", action="store_true",
                           help="close without recording evidence; `stage verify` then reports it as claimed")
        if name == "evidence":
            q.add_argument("--pr", help="the merged PR (evidence from gh: merge commit and its CI runs)")
            q.add_argument("--sha", help="the closing commit (any rev); inside GitHub Actions the run URL is derived")
            q.add_argument("--ci-url", help="the CI run URL (https), when not taken from gh or Actions")
            q.add_argument("--ci-conclusion", help="the CI conclusion (success, failure, …)")
        if name == "verify":
            q.add_argument("--strict", action="store_true", help="exit 1 on any claimed, unverifiable or contradicted stage")
            q.add_argument("--v1", action="store_true", help="--json prints the frozen dk.stage-status.v1 projection")


def _context(args):
    """(project, feature_dir, stage_file, stage, view) or an exit code."""
    from dkify import features, paths, state

    project = paths.find_project()
    if project is None:
        emit.event("error", "not inside a dkify project (no .dk/config.toml); run `dkify init`", log=False)
        return 2
    try:
        feature_dir = features.resolve(project, args.feature)
    except features.FeatureError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    sf = load(feature_dir)
    if sf is None:
        emit.result({"feature": feature_dir.name, "stage_status_exists": False, "next_action": None},
                    f"{feature_dir.name}: no {FILE} — run /dk-stage init to group tasks into stages")
        return 3
    number = args.stage if args.stage is not None else sf.pointer
    if number is None:
        emit.event("error", f"{sf.path} has no **Current stage pointer** line; pass --stage N", log=False)
        return 2
    try:
        stage = sf.stage(number)
    except StageError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    if not state.tasks_path(feature_dir).is_file():
        emit.event("error", f"{feature_dir.name}: no tasks.md", log=False)
        return 2
    try:
        view = state.view(project, feature_dir)
    except state.StateError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    return project, feature_dir, sf, stage, view


def _stage_tasks(stage: Stage, view) -> list:
    from dkify.graph import id_key

    return [view.tasks[t] for t in sorted(view.tasks, key=id_key) if stage.contains(t)]


def cmd_status(args) -> int:
    ctx = _context(args)
    if isinstance(ctx, int):
        return ctx
    project, feature_dir, sf, stage, view = ctx
    rows = _stage_tasks(stage, view)
    counts: dict[str, int] = {}
    for s in rows:
        counts[s.state] = counts.get(s.state, 0) + 1
    payload = {
        "feature": feature_dir.name, "stage_status_exists": True, "pipeline_state": sf.pipeline_state,
        "current_stage": sf.pointer, "stage": stage.as_dict(),
        "dashboard": [{"number": s.number, "title": s.title, "glyph": s.glyph} for s in sf.stages],
        "tasks": [{"id": s.id, "state": s.state, "reasons": s.reasons, "description": s.row.description} for s in rows],
        "counts": counts, "next_action": sf.next_action or None, "next_action_ok": sf.next_action_last,
    }
    lines = [f"{feature_dir.name} — pipeline {sf.pipeline_state or '?'}, pointer Stage {sf.pointer}",
             "  ".join(f"Stage {s.number} {s.glyph}" for s in sf.stages),
             f"Stage {stage.number} — {stage.title} {stage.glyph}  [{stage.fields.get('task_range', 'no task range')}]"]
    lines += [f"  {s.id:<6} {s.state:<15} {'; '.join(s.reasons)}".rstrip() for s in rows]
    lines.append(f"Next action: {sf.next_action or '(missing)'}")
    emit.result(payload, "\n".join(lines))
    if not sf.next_action_last:
        emit.warn(f"{FILE}: the Next action line must be the last line and never empty "
                  "(write one with `dkify stage close --next-action` or by hand)")
        return 1
    return 0


def cmd_next(args) -> int:
    ctx = _context(args)
    if isinstance(ctx, int):
        return ctx
    project, feature_dir, sf, stage, view = ctx
    runnable = view.next(within=[s.id for s in _stage_tasks(stage, view)])
    payload = {"feature": feature_dir.name, "stage": stage.number, "next_action": sf.next_action or None,
               "runnable": [{"id": s.id, "description": s.row.description, "files": s.row.files} for s in runnable]}
    lines = [f"Next action: {sf.next_action or '(missing)'}"]
    if runnable:
        lines.append(f"runnable in Stage {stage.number}:")
        lines += [f"  {s.id}  {s.row.description}" for s in runnable]
    else:
        lines.append(f"nothing runnable in Stage {stage.number}")
    emit.result(payload, "\n".join(lines))
    return 0 if sf.next_action else 1


def cmd_close(args) -> int:
    next_action = (args.next_action or "").strip()
    if not next_action:
        emit.event("error", "stage close needs --next-action \"<text>\": the Next action is never empty", log=False)
        return 2
    prod_rows = []
    for raw in args.prod:
        cells = [c.strip() for c in raw.split("|")]
        if len(cells) != 3 or not cells[0]:
            emit.event("error", f"--prod takes CHANGE|WHERE|REVERSAL, got {raw!r}", log=False)
            return 2
        prod_rows.append(cells)
    ctx = _context(args)
    if isinstance(ctx, int):
        return ctx
    project, feature_dir, sf, stage, view = ctx
    if stage.closed:
        emit.event("error", f"Stage {stage.number} is already closed (✅); closed stages are immutable", log=False)
        return 2
    rows = _stage_tasks(stage, view)
    if not rows:
        emit.event("error", f"Stage {stage.number} task range {stage.fields.get('task_range', '(none)')!r} "
                            "matches no rows of tasks.md", log=False)
        return 2
    problems = []
    deferred = []
    for s in rows:
        if s.state == "landed":
            continue
        if s.state == "held" and s.row.held == "deferred":
            tag = deferral_tag(s.row, stage)
            if tag is None:
                problems.append((s.id, f"deferred without a tag ({', '.join(DEFER_TAGS)})"))
            elif tag == "operator-sign-off" and not signed_off(feature_dir, s.id):
                problems.append((s.id, f"operator-sign-off: verification/{s.id}.md has no **Signed-off-by** line"))
            else:
                deferred.append({"id": s.id, "tag": tag})
            continue
        problems.append((s.id, s.state + (f" — {'; '.join(s.reasons)}" if s.reasons else "")))
    if problems:
        emit.result({"feature": feature_dir.name, "stage": stage.number, "closed": False,
                     "blocking": [{"id": i, "reason": r} for i, r in problems]},
                    "\n".join([f"Stage {stage.number} cannot close: {len(problems)} task(s) not landed"]
                              + [f"  {i}: {r}" for i, r in problems]))
        return 1

    evidence = None
    if args.pr and not args.no_evidence:
        try:
            evidence = gather(project, args.pr, args.merge_sha, None, None)
        except StageError as exc:
            emit.event("error", f"Stage {stage.number} not closed: evidence could not be recorded ({exc}); "
                                "pass --no-evidence to close it as claimed", log=False)
            return 2
    landed = {s.id for s in rows if s.state == "landed"}
    later = sorted(s.number for s in sf.stages if s.number > stage.number and not s.closed)
    new_pointer = later[0] if later else stage.number
    pipeline = "in-progress" if later else "done"
    stamp = time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime())
    text = close_text(sf, stage, landed=landed, pointer=new_pointer, pipeline=pipeline,
                      prod_rows=prod_rows or [[SENTINEL, f"Stage {stage.number}", "—"]],
                      next_action=next_action, pr=args.pr,
                      merge_sha=args.merge_sha or (evidence and evidence["sha"]), stamp=stamp)
    if evidence:
        closed = parse_text(text, sf.path)
        text = "\n".join(with_evidence(closed, closed.stage(stage.number), evidence)[0]) + "\n"
    write_atomic(sf.path, text)
    emit.event("stage.close", f"Stage {stage.number} — {stage.title} ✅; pointer → Stage {new_pointer}, "
                              f"pipeline {pipeline}", feature=feature_dir.name, stage=stage.number,
               pointer=new_pointer, pipeline_state=pipeline, deferred=deferred, next_action=next_action)
    emit.result({"feature": feature_dir.name, "stage": stage.number, "closed": True, "pointer": new_pointer,
                 "pipeline_state": pipeline, "deferred": deferred, "next_action": next_action},
                f"Next action: {next_action}")
    return 0


def close_text(sf: StageFile, stage: Stage, *, landed: set[str], pointer: int, pipeline: str,
               prod_rows: list[list[str]], next_action: str, pr: str | None, merge_sha: str | None,
               stamp: str) -> str:
    """The new stage-status.md text. Pure: every edit is to a line the format names."""
    lines = list(sf.lines)
    # the stage's own section: heading glyph, PR / merge sha, landed row glyphs
    heading = lines[stage.start]
    m = HEADING.match(heading.strip())
    lines[stage.start] = f"## Stage {stage.number} — {m.group('title').strip()} ✅"
    inserts: list[str] = []
    for key, value in (("PR", pr), ("Merge sha", merge_sha)):
        if value is None:
            continue
        for i in range(stage.start + 1, stage.end):
            fm = FIELD.match(lines[i].strip())
            if fm and fm.group("k") == key:
                lines[i] = f"**{key}**: {value}"
                break
        else:
            inserts.append(f"**{key}**: {value}")
    for i in range(stage.start + 1, stage.end):
        rm = STAGE_ROW.match(lines[i].strip())
        if rm and rm.group("id") in landed and rm.group("glyph") != "✅":
            lines[i] = lines[i].replace(rm.group("glyph"), "✅", 1)
    if inserts:
        anchor = next((i for i in range(stage.start + 1, stage.end)
                       if (fm := FIELD.match(lines[i].strip())) and fm.group("k") == "Task range"), stage.start)
        lines[anchor + 1:anchor + 1] = inserts
    # header lines and the dashboard
    dashboard = re.compile(rf"(Stage\s+{stage.number}\s*){GLYPH}️?")
    in_dashboard = False
    for i, line in enumerate(lines):
        s = line.strip()
        if PIPELINE.match(s):
            lines[i] = f"**Pipeline state**: {pipeline}"
        elif POINTER.match(s):
            lines[i] = f"**Current stage pointer**: Stage {pointer}"
        elif LAST_UPDATED.match(s):
            lines[i] = f"**Last updated by**: dkify stage close at {stamp}"
        if SECTION.match(s):
            in_dashboard = s.lower().startswith("## dashboard")
        elif in_dashboard:
            lines[i] = dashboard.sub(r"\g<1>✅", line)
    # drop every Next action (line or section); it is re-appended last
    kept: list[str] = []
    skipping = False
    for line in lines:
        s = line.strip()
        if NEXT_HEADING.match(s):
            skipping = True
            continue
        if skipping and SECTION.match(s):
            skipping = False
        if skipping or NEXT_LINE.match(s):
            continue
        kept.append(line)
    lines = kept
    # the append-only production-state table
    table_rows = [f"| {c} | {w} | {r} |" for c, w, r in prod_rows]
    start = next((i for i, l in enumerate(lines) if PROD_HEADING.match(l.strip())), None)
    if start is None:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ["", "## Cumulative production state", "", "| Change | Where | Reversal |", "|---|---|---|", *table_rows]
    else:
        end = next((i for i in range(start + 1, len(lines)) if SECTION.match(lines[i].strip())), len(lines))
        last_row = max((i for i in range(start + 1, end) if lines[i].strip().startswith("|")), default=None)
        if last_row is None:
            block = ["", "| Change | Where | Reversal |", "|---|---|---|", *table_rows]
            lines[start + 1:start + 1] = block
        else:
            lines[last_row + 1:last_row + 1] = table_rows
    while lines and not lines[-1].strip():
        lines.pop()
    lines += ["", f"**Next action**: {next_action}"]
    return "\n".join(lines) + "\n"
