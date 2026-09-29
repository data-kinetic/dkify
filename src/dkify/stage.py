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


# ----------------------------------------------------------------------------- evidence, closure, stage view

CLOSED_BY = re.compile(r"^(?P<sha>[0-9a-f]{40}) · CI (?P<ci_url>\S+) · (?P<ci_conclusion>[\w-]+) · recorded (?P<recorded_at>\S+)"
                       r"(?: · source: (?P<source>gh|actions|manual))?$")
CLOSURES = ("verified", "claimed", "unverifiable", "contradicted", "open")
STATES = {"✅": "closed", "⏳": "open", "⏸": "deferred", "⛔": "blocked"}


def evidence(stage: Stage) -> dict | None:
    """3.0's line: `**Closed by**: <sha> · CI <url> · <conclusion> · recorded <ts> · source: <src>`."""
    m = CLOSED_BY.match(stage.fields.get("closed_by", ""))
    return m and {**m.groupdict(), "source": m["source"] or "manual"}


def closure(project: Path, stage: Stage, default: str | None) -> tuple[str, str | None]:
    """The ✅ mark is the claim; evidence without it proves nothing is closed."""
    from dkify.paths import git

    ev = evidence(stage)
    if not (stage.closed and ev):
        return ("claimed", "✅ with no **Closed by** evidence") if stage.closed else ("open", None)
    if git(project, "cat-file", "-e", ev["sha"] + "^{commit}") is None:
        return "unverifiable", f"{ev['sha'][:12]} is not in this clone; run `git fetch`"
    if ev["ci_conclusion"] not in ("success", "skipped", "neutral"):
        return "contradicted", f"CI concluded {ev['ci_conclusion']} for {ev['sha'][:12]}"
    if default is None or git(project, "merge-base", "--is-ancestor", ev["sha"], default) is None:
        return ("unverifiable", "no default branch to judge against") if default is None else \
            ("contradicted", f"{ev['sha'][:12]} is not on {default}")
    return "verified", None


def with_evidence(project: Path, sf: StageFile, stage: Stage, a) -> tuple[list[str], dict, str | None]:
    """(lines, evidence, the line it replaced). The values come from /dk-stage (read with gh), or from
    the GitHub Actions run this is. One Closed by line per stage; nothing else moves."""
    from dkify.paths import git

    e, url, source = os.environ, a.ci_url, a.source
    if not url and e.get("GITHUB_ACTIONS") == "true":
        url, source = f"{e.get('GITHUB_SERVER_URL')}/{e.get('GITHUB_REPOSITORY')}/actions/runs/{e.get('GITHUB_RUN_ID')}", "actions"
    sha = (git(project, "rev-parse", "--verify", "--quiet", f"{a.sha}^{{commit}}") or "").strip() if a.sha else ""
    if not (sha and a.ci_conclusion and (url or "").startswith("https://")):
        raise StageError("evidence needs --sha/--merge-sha (a commit in this clone), an https --ci-url and --ci-conclusion: "
                         "/dk-stage reads them from `gh pr view` and `gh run list`")
    ev = {"sha": sha, "ci_url": url, "ci_conclusion": a.ci_conclusion, "source": source,
          "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    lines, new = list(sf.lines), "**Closed by**: {sha} · CI {ci_url} · {ci_conclusion} · recorded {recorded_at} · source: {source}".format(**ev)
    at = [i for i in range(stage.start + 1, stage.end) if FIELD.match(lines[i].strip())]
    old = next((i for i in at if lines[i].startswith("**Closed by**")), None)
    i = old if old is not None else max(at, default=stage.start) + 1
    lines[i:i + (old is not None)] = [new]  # replace the old line, or insert after the last field
    return lines, ev, None if old is None else sf.lines[old]


def view(project: Path, feature_dir: Path, sf: StageFile) -> dict:
    """dk.stage-status.v2: release/3.0's frozen v1 fields, plus closure from evidence."""
    from dkify import tags, tasks
    from dkify.graph import id_key

    default, ids = tags.default_branch(project), sorted(tasks.parse(feature_dir / "tasks.md").by_id(), key=id_key)
    stamp = next((m[1] for l in sf.lines if LAST_UPDATED.match(l) and (m := re.search(r"(\d{4}-\d\d-\d\dT\d\d:\d\d)", l))), None)
    gate = lambda kind, text, met: [{"type": kind, "condition": text, "state": met}] if text else []  # noqa: E731
    return {"schema": "dk.stage-status.v2", "feature": feature_dir.name, "default_branch": default,
            "pipeline_state": sf.pipeline_state if sf.pipeline_state in ("init", "in-progress", "closing", "done") else "unknown",
            "pointer": sf.pointer, "next_action": sf.next_action, "updated_at": stamp and stamp + ":00Z", "stages": [
                {"id": s.number, "title": s.title, "state": STATES.get(HEADING.match(sf.lines[s.start].strip())["glyph"] or "", "unknown"),
                 "task_ids": [t for t in ids if s.contains(t)], "deferred_task_ids": sorted(s.deferred, key=id_key),
                 "entry_gates": gate("prerequisite", s.fields.get("entry_gate"), "met" if s.closed or s.number <= (sf.pointer or 0) else "pending"),
                 "exit_gates": gate(s.fields.get("exit_gate_type") if s.fields.get("exit_gate_type") in ("runtime-green", "code-only-safe")
                                    else "unspecified", s.fields.get("exit_gate"), "met" if s.closed else "pending"),
                 **dict(zip(("closure", "closure_reason"), closure(project, s, default))), "evidence": evidence(s)} for s in sf.stages]}


def cmd_evidence(args) -> int:
    ctx = _context(args)
    if isinstance(ctx, int):
        return ctx
    try:
        lines, ev, replaced = with_evidence(ctx[0], ctx[2], ctx[3], args)
    except StageError as exc:
        emit.event("error", f"{exc}; nothing was written", log=False)
        return 2
    if replaced:
        emit.warn(f"Stage {ctx[3].number}: replaced {replaced}")
    write_atomic(ctx[2].path, "\n".join(lines) + "\n")
    emit.result({"feature": ctx[1].name, "stage": ctx[3].number, "evidence": ev, "replaced": replaced},
                f"Stage {ctx[3].number}: evidence recorded ({ev['sha'][:12]}, CI {ev['ci_conclusion']})")
    return 0


def cmd_verify(args) -> int:
    ctx = _context(args)
    if isinstance(ctx, int):
        return ctx
    doc = view(*ctx[:3])
    for s in doc["stages"]:
        emit.say(f"Stage {s['id']} — {s['title']}: {s['closure']}" + (f" ({s['closure_reason']})" if s["closure_reason"] else ""))
    emit.result(doc, ", ".join(f"{k} {sum(s['closure'] == k for s in doc['stages'])}" for k in CLOSURES))
    return int(any(s["closure"] == "contradicted" or args.strict and s["closure"] in ("claimed", "unverifiable") for s in doc["stages"]))


# ----------------------------------------------------------------------------- cli


def register(sub) -> None:
    p = sub.add_parser("stage", help="stage-status.md: status, next action, close a stage")
    ssub = p.add_subparsers(dest="stage_action", metavar="<action>", required=True)
    for name, fn, text in (
        ("status", cmd_status, "current stage, its tasks' states and the Next action (exit 3: no stage-status.md)"),
        ("next", cmd_next, "the Next action and the runnable tasks of the current stage"),
        ("close", cmd_close, "verify the stage's tasks landed (or are tagged deferrals), mark it ✅, advance"),
        ("evidence", cmd_evidence, "record the commit and CI run that closed a stage (**Closed by**)"),
        ("verify", cmd_verify, "every stage's closure from its evidence, as dk.stage-status.v2 (exit 1: contradicted)"),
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
            q.add_argument("--no-evidence", action="store_true", help="close with --pr but no evidence (verify: claimed)")
        if name in ("close", "evidence"):
            q.add_argument("--ci-url", help="the CI run (https) on the closing commit")
            q.add_argument("--ci-conclusion", help="that run's conclusion (success, failure, …)")
            q.add_argument("--source", choices=["gh", "manual"], default="manual", help="where the values came from")
        if name == "evidence":
            q.add_argument("--sha", help="the closing commit (any rev)")
        if name == "verify":
            q.add_argument("--strict", action="store_true", help="exit 1 on claimed or unverifiable stages too")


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

    try:
        args.sha = args.merge_sha
        ev = args.pr and not args.no_evidence and with_evidence(project, sf, stage, args)[1]
    except StageError as exc:
        emit.event("error", f"Stage {stage.number} not closed: {exc}; or pass --no-evidence", log=False)
        return 2
    landed = {s.id for s in rows if s.state == "landed"}
    later = sorted(s.number for s in sf.stages if s.number > stage.number and not s.closed)
    new_pointer = later[0] if later else stage.number
    pipeline = "in-progress" if later else "done"
    stamp = time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime())
    text = close_text(sf, stage, landed=landed, pointer=new_pointer, pipeline=pipeline,
                      prod_rows=prod_rows or [[SENTINEL, f"Stage {stage.number}", "—"]],
                      next_action=next_action, pr=args.pr, merge_sha=ev and ev["sha"] or args.merge_sha, stamp=stamp)
    if ev:
        closed = parse_text(text, sf.path)
        text = "\n".join(with_evidence(project, closed, closed.stage(stage.number), args)[0]) + "\n"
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
