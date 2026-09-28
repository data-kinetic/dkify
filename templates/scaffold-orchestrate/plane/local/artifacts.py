"""Read-only parsers for a dk feature directory.

Maps .dk/specs/<feature>/ into the canonical local_ref forms used by the link table
(see .dk/memory/plane-schema-mapping.md):

    specs/<feature>/                 -> epic
    stage:<feature>/<stage-id>       -> work item, parented to the epic
    specs/<feature>/tasks.md#<T-id>  -> work item, parented to its stage's work item

A stage is a work item, never a cycle. Its tasks are its children, taken from the
stage's task range; its state is Verifying once the stage is closed, and dkify
never writes Done.

Stages come from `load_stage_view()`: the `dkify feature verify F --json` view
(task ranges and evidence-derived closure) when that command is available, else the
`stage-status.md` headings, which carry no task ranges and only the ✅ mark. The
view reports which source it used, so a push can say why task parents are missing.

This module NEVER writes; maptable.py is the only local writer.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from typing import List, Optional

TASK_RE = re.compile(r"^\s*[-*]\s*\[(?P<done>[ xX])\]\s*(?P<body>.+)$")
TID_RE = re.compile(r"\b(T\d{1,4})\b")
MODEL_RE = re.compile(r"\[model:(?P<alias>[^\]]+)\]")
TAG_RE = re.compile(r"\[(?P<tag>[A-Z]{3,6})\]")
STAGE_MARKS = "⏳✅⏸🔄⛔"
# dk convention: "⏳ Stage 1: Foundation" or "## Stage 1 — Foundation ⏳". Require a
# numeric-leading id so the "# Stage Status" header is not mistaken for a stage.
STAGE_RE = re.compile(r"^\s*(?:#{1,4}\s*)?(?:(?P<mark>[⏳✅⏸🔄])\s*)?Stage\s+(?P<id>\d[\w.-]*)\s*[:\-—]\s*(?P<title>.*)$")


@dataclass
class TaskRow:
    tid: str
    description: str
    done: bool
    parallel: bool = False
    model_alias: Optional[str] = None
    tags: List[str] = field(default_factory=list)

    @property
    def local_ref(self):
        return None  # set by feature (needs feature slug)


@dataclass
class Stage:
    sid: str
    title: str
    closed: bool = False  # the ✅ mark
    task_ids: List[str] = field(default_factory=list)
    closure: Optional[str] = None  # verified|claimed|unverifiable|contradicted|open; None without evidence


STAGE_VIEW_TIMEOUT = 30


@dataclass
class StageView:
    """The stages of one feature and where they came from.

    stage_source   "dkify" (task ranges known) | "headings" (stage-status.md only)
    closure_source "evidence" (dk.stage-status.v2 closure) | "mark" (the ✅ alone)
    reason         why the view is not "dkify"/"evidence"; None when it is
    """
    stages: List[Stage] = field(default_factory=list)
    stage_source: str = "headings"
    closure_source: str = "mark"
    task_parents_mapped: bool = False
    reason: Optional[str] = None


@dataclass
class Feature:
    slug: str
    path: str
    has_spec: bool = False
    has_plan: bool = False
    tasks: List[TaskRow] = field(default_factory=list)
    stages: List[Stage] = field(default_factory=list)

    def epic_ref(self):
        return f"specs/{self.slug}/"

    def task_ref(self, tid):
        return f"specs/{self.slug}/tasks.md#{tid}"

    def stage_ref(self, sid):
        return f"stage:{self.slug}/{sid}"


def load_feature(specs_root, slug):
    """Load a feature dir; returns a Feature. Missing dir -> Feature with empty lists
    (the caller decides whether that's an error)."""
    fdir = os.path.join(specs_root, slug)
    feat = Feature(slug=slug, path=fdir)
    if not os.path.isdir(fdir):
        return feat
    feat.has_spec = os.path.isfile(os.path.join(fdir, "spec.md"))
    feat.has_plan = os.path.isfile(os.path.join(fdir, "plan.md"))
    feat.tasks = _parse_tasks(os.path.join(fdir, "tasks.md"))
    feat.stages = _parse_stages(os.path.join(fdir, "stage-status.md"))
    return feat


def _parse_tasks(path):
    rows = []
    if not os.path.isfile(path):
        return rows
    seen = set()
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            m = TASK_RE.match(line)
            if not m:
                continue
            body = m.group("body")
            tid_m = TID_RE.search(body)
            if not tid_m:
                continue
            tid = tid_m.group(1)
            if tid in seen:
                continue
            seen.add(tid)
            model = MODEL_RE.search(body)
            tags = TAG_RE.findall(body)
            desc = TID_RE.sub("", body)
            desc = MODEL_RE.sub("", desc)
            desc = re.sub(r"\[P\]", "", desc).strip(" —-:[]")
            rows.append(TaskRow(
                tid=tid,
                description=desc.strip(),
                done=m.group("done").lower() == "x",
                parallel="[P]" in body,
                model_alias=model.group("alias") if model else None,
                tags=tags,
            ))
    return rows


def _parse_stages(path):
    stages = []
    if not os.path.isfile(path):
        return stages
    seen = set()
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            m = STAGE_RE.match(line)
            if not m:
                continue
            sid = m.group("id")
            if sid in seen:
                continue
            seen.add(sid)
            title, trailing = _split_mark(m.group("title"))
            stages.append(Stage(sid=sid, title=title,
                                closed="✅" in (m.group("mark"), trailing)))
    return stages


def _split_mark(title):
    """`/dk-stage` writes the mark last ("## Stage 1 — Foundation ⏳"): split it off."""
    title = title.strip().rstrip("\ufe0f").rstrip()
    if title and title[-1] in STAGE_MARKS:
        return title[:-1].rstrip(), title[-1]
    return title, None


def load_stage_view(feature_dir):
    """Read a feature's stages from `dkify feature verify F --json`, else from headings.

    Any failure to get that view -- dkify not on PATH, a non-zero exit (an older dkify
    has no `feature verify` and exits 2), a timeout, output that is not the expected
    document -- falls back to the stage-status.md headings, with the reason recorded.
    """
    feature_dir = os.path.abspath(feature_dir)
    slug = os.path.basename(feature_dir.rstrip(os.sep))
    headings = _parse_stages(os.path.join(feature_dir, "stage-status.md"))

    stages, reason = _dkify_stages(feature_dir, slug)
    if stages is None:
        return StageView(stages=headings, reason=reason)
    has_closure = all(s.closure is not None for s in stages)
    return StageView(
        stages=stages,
        stage_source="dkify",
        closure_source="evidence" if has_closure else "mark",
        task_parents_mapped=True,
        reason=None if has_closure else "dkify stage view carries no closure; using the ✅ mark",
    )


def _project_root(feature_dir):
    """The directory holding `.dk/`, so dkify resolves the feature in its own project."""
    cur = feature_dir
    while True:
        if os.path.basename(cur) == ".dk":
            return os.path.dirname(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            return os.path.dirname(os.path.dirname(feature_dir))
        cur = parent


def _stderr_detail(stderr):
    """The line that says what went wrong. Typer prints usage first and boxes the error:

        Usage: dkify feature [OPTIONS] COMMAND [ARGS]...
        Try 'dkify feature --help' for help.
        ╭─ Error ───╮
        │ No such command 'verify'. │
    """
    for line in stderr.splitlines():
        line = line.strip("│╭╮╰╯─ \t")
        if line and line != "Error" and not line.startswith(("Usage:", "Try '")):
            return line
    return ""


def _dkify_stages(feature_dir, slug):
    """(stages, None) from dkify, or (None, reason) when the view is unavailable."""
    exe = shutil.which("dkify")
    if not exe:
        return None, "dkify not on PATH"
    try:
        proc = subprocess.run(
            [exe, "feature", "verify", slug, "--json"],
            cwd=_project_root(feature_dir),
            capture_output=True, text=True, timeout=STAGE_VIEW_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return None, f"`dkify feature verify` timed out after {STAGE_VIEW_TIMEOUT}s"
    except OSError as exc:
        return None, f"`dkify feature verify` could not run: {exc}"
    if proc.returncode != 0:
        detail = _stderr_detail(proc.stderr or "")
        reason = f"`dkify feature verify` exited {proc.returncode}"
        return None, f"{reason}: {detail[:200]}" if detail else reason
    try:
        doc = json.loads(proc.stdout)
        stages = []
        for row in doc["stages"]:
            closure = row.get("closure")
            stages.append(Stage(
                sid=str(row["id"]),
                title=str(row["title"]),
                closed=row.get("state") == "closed",
                task_ids=[str(t) for t in row.get("task_ids") or []],
                closure=str(closure) if closure is not None else None,
            ))
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        return None, f"`dkify feature verify --json` output unreadable: {exc!r}"[:240]
    return stages, None
