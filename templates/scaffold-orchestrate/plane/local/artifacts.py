"""Read-only parsers for a dk feature directory.

Maps .dk/specs/<feature>/ into the canonical local_ref forms used by the link table
(see .dk/memory/plane-schema-mapping.md):

    specs/<feature>/                 -> epic
    specs/<feature>/tasks.md#<T-id>  -> work item
    stage:<feature>/<stage-id>       -> cycle | milestone

This module NEVER writes; maptable.py is the only local writer.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import List, Optional

TASK_RE = re.compile(r"^\s*[-*]\s*\[(?P<done>[ xX])\]\s*(?P<body>.+)$")
TID_RE = re.compile(r"\b(T\d{1,4})\b")
MODEL_RE = re.compile(r"\[model:(?P<alias>[^\]]+)\]")
TAG_RE = re.compile(r"\[(?P<tag>[A-Z]{3,6})\]")
# dk convention: "⏳ Stage 1: Foundation". Require a numeric-leading id so the
# "# Stage Status" header is not mistaken for a stage.
STAGE_RE = re.compile(r"^\s*(?:#{1,4}\s*)?(?:[⏳✅⏸🔄]\s*)?Stage\s+(?P<id>\d[\w.-]*)\s*[:\-—]\s*(?P<title>.*)$")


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
            stages.append(Stage(sid=sid, title=m.group("title").strip()))
    return stages
