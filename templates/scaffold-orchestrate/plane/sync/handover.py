"""Apply a handover manifest to a Plane project: ensure the project + epics, then per
work item set state / priority / assignee / dates, add doc links, and add one context
comment. Idempotent (work items keyed by `ho:<slug>/<e>.<w>` external_id).

On first create: full body + comment + links. On a re-run: existing items are
field-topped-up (state/priority/assignee/dates/parent), and comments/links are NOT
re-added (they would duplicate). Work items nest under their Epic via `parent`
(untyped items accept an epic parent — confirmed live).
"""

from __future__ import annotations

from ..errors import PlaneError

PRIORITIES = {"urgent", "high", "medium", "low", "none"}
WI_FIELDS = ["id", "name", "external_id", "parent", "state", "priority",
             "assignees", "start_date", "target_date"]


def apply_project(make_client, spec, *, assignee, dry_run):
    """Apply one client's handover spec. Returns a structured plan/result."""
    ws = spec.get("workspace", "blai")
    slug = spec["slug"]
    result = {"project": spec.get("project", spec["name"]), "workspace": ws,
              "dry_run": dry_run, "project_created": False, "planned": [],
              "created": 0, "updated": 0, "comments": 0, "links": 0, "errors": []}

    wsc = make_client(ws, None)
    proj = next((p for p in wsc.list_projects()
                 if p.get("name") == spec.get("project", spec["name"])), None)
    if not proj:
        if dry_run:
            result["project_created"] = "would-create"
        else:
            proj = wsc.create_project({"name": spec.get("project", spec["name"]),
                                       "identifier": _ident(spec)})
            result["project_created"] = True

    if dry_run and not proj:
        # new project: just enumerate the planned items
        for ei, ep in enumerate(spec.get("epics", []), 1):
            for wi, it in enumerate(ep.get("work_items", []), 1):
                result["planned"].append(_plan_row(it, ep["name"], "create"))
        return result

    pc = make_client(ws, proj["id"])
    if not dry_run:
        _try(pc.enable_epics, result=result)
    states = {s["name"]: s["id"] for s in pc.list_states()}
    epics_by_name = {e["name"]: e for e in pc.list_epics()}
    epic_ids = {e["id"] for e in epics_by_name.values()}
    wis = pc.list_work_items(fields=WI_FIELDS)
    by_eid = {w.get("external_id"): w for w in wis if w.get("external_id")}

    for ei, ep in enumerate(spec.get("epics", []), 1):
        epic = epics_by_name.get(ep["name"])
        if not epic and not dry_run:
            # explicit external_id lets a caller (e.g. lifecycle) pin epics in its own
            # namespace and avoid colliding with handover's positional `ho-ep:` ids.
            epic = pc.create_epic({"name": ep["name"], "external_source": "dkplane",
                                   "external_id": ep.get("external_id")
                                   or f"ho-ep:{slug}/{ei}"})
            epics_by_name[ep["name"]] = epic
        epic_id = epic["id"] if epic else None

        for wi, it in enumerate(ep.get("work_items", []), 1):
            # explicit external_id pins an existing item (idempotent re-apply of
            # items created via other namespaces, e.g. seed `wi:` or `vfb:`);
            # otherwise fall back to the positional handover id.
            eid = it.get("external_id") or f"ho:{slug}/{ei}.{wi}"
            existing = by_eid.get(eid)
            body = _body(it, states, assignee)
            if existing:
                patch = {k: v for k, v in body.items() if existing.get(k) != v}
                if epic_id and existing.get("parent") != epic_id:
                    patch["parent"] = epic_id
                if dry_run:
                    result["planned"].append(_plan_row(it, ep["name"], "update", patch))
                elif patch:
                    if _try(pc.patch_work_item, existing["id"], patch, result=result):
                        result["updated"] += 1
                continue
            # new work item
            if dry_run:
                result["planned"].append(_plan_row(it, ep["name"], "create"))
                continue
            created = pc.create_work_item({**body, "external_source": "dkplane",
                                           "external_id": eid})
            wid = created.get("id")
            result["created"] += 1
            if epic_id:
                _try(pc.patch_work_item, wid, {"parent": epic_id}, result=result)
            if it.get("comment") or it.get("responsible"):
                html = _comment_html(it)
                if _try(pc.add_comment, wid, {"comment_html": html}, result=result):
                    result["comments"] += 1
            for ln in it.get("links", []) or []:
                if _try(pc.add_link, wid, {"url": ln["url"], "title": ln.get("title", ln["url"])},
                        result=result):
                    result["links"] += 1
    return result


def _body(it, states, assignee):
    b = {"name": it["name"], "assignees": [assignee]}
    st = states.get(it.get("state", "Todo"))
    if st:
        b["state"] = st
    if it.get("priority") in PRIORITIES:
        b["priority"] = it["priority"]
    if it.get("start"):
        b["start_date"] = it["start"]
    if it.get("target"):
        b["target_date"] = it["target"]
    return b


def _comment_html(it):
    parts = []
    if it.get("responsible"):
        parts.append(f"<p><b>Responsible:</b> {it['responsible']}</p>")
    if it.get("comment"):
        parts.append(f"<p>{it['comment']}</p>")
    parts.append("<p><i>— from Brook handover + email context (dkplane)</i></p>")
    return "".join(parts)


def _plan_row(it, epic, action, patch=None):
    row = {"action": action, "epic": epic, "name": it["name"],
           "state": it.get("state", "Todo"), "priority": it.get("priority", "none"),
           "target": it.get("target"), "links": len(it.get("links", []) or []),
           "has_comment": bool(it.get("comment") or it.get("responsible"))}
    if patch is not None:
        row["patch_fields"] = sorted(patch.keys())
    return row


def _ident(spec):
    import re
    base = spec.get("identifier") or spec["slug"]
    return re.sub(r"[^A-Za-z0-9]", "", base).upper()[:10] or "BLAI"


def _try(fn, *args, result):
    try:
        fn(*args)
        return True
    except PlaneError as exc:
        result["errors"].append(str(exc))
        return False
