"""Scaffold a project's delivery lifecycle in Plane: initiation → validation →
delivery → handoff.

Each stage becomes an Epic "Lifecycle — <stage>" whose Work Items are that stage's
checklist (from .dk/templates/plane-lifecycle-template.yaml), and a Milestone gate that
renders in the Overview "Milestones" widget. Every checklist item carries a comment
naming the Plane features to use at that stage, so the project takes full advantage of
milestones / cycles / intake / project-updates.

Reuses handover.apply_project for the Epic + Work-Item upsert (state/assignee/comment,
idempotent by external_id) and overview.upsert_milestones for the gate milestones — so
this module is thin and rides on already-tested machinery.
"""

from __future__ import annotations

from . import handover
from .overview import upsert_milestones


def apply_lifecycle(make_client, spec, template, *, assignee, dry_run, stage=None):
    """Apply the lifecycle template to one client's project. Returns a structured result."""
    slug = spec["slug"]
    ws = spec.get("workspace", "blai")
    proj_name = spec.get("project", spec["name"])
    stages = template.get("stages", [])
    if stage:
        stages = [s for s in stages if s["name"].lower() == stage.lower()]

    # 1. Epics + checklist work items, via the handover engine (idempotent).
    epics = []
    for i, st in enumerate(stages, 1):
        note = (st.get("features") or "").strip()
        work_items = [
            {"name": item, "external_id": f"lc:{slug}/{i}.{j}",
             "state": "Backlog", "comment": note}
            for j, item in enumerate(st.get("checklist", []), 1)
        ]
        # pin the epic in lifecycle's own namespace so it never collides with
        # handover's positional `ho-ep:<slug>/<n>` epic ids on the same project.
        epics.append({"name": f"Lifecycle — {st['name']}",
                      "external_id": f"lc-ep:{slug}/{i}", "work_items": work_items})
    ho_spec = {"name": spec["name"], "slug": slug, "workspace": ws,
               "project": proj_name, "epics": epics}
    result = handover.apply_project(make_client, ho_spec, assignee=assignee,
                                    dry_run=dry_run)
    result["lifecycle_stages"] = [s["name"] for s in stages]

    # 2. Stage-gate milestones (shared `ov-ms:` namespace → render on the Overview,
    #    idempotent with the overview command).
    gates = [{"title": st.get("gate", {}).get("title", st["name"]),
              "target": st.get("gate", {}).get("target")}
             for st in stages if st.get("gate")]
    counts = {"create": 0, "update": 0, "skipped": 0}
    errors = []
    wsc = make_client(ws, None)
    proj = next((p for p in wsc.list_projects() if p.get("name") == proj_name), None)
    if proj:
        pc = make_client(ws, proj["id"])
        upsert_milestones(pc, gates, slug, dry_run, counts, errors)
    elif dry_run:
        counts["create"] = len(gates)
    result["milestones"] = counts
    if errors:
        result.setdefault("errors", []).extend(errors)
    return result
