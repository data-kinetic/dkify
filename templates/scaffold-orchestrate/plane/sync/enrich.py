"""Enrich seeded projects: enable Epics, ensure a real Epic per manifest workstream,
wire work items under their Epic, fill assignees + dates, and remove leftover
[Tracking] placeholders. Idempotent and manifest-driven (matched by NAME, which is
stable — the earlier index-based external_id numbering did not line up between epics
and work items).

Plane mechanics (confirmed live):
- Epics are a per-project feature (PATCH .../features/ {epics:true}).
- A work item nests under an Epic via its `parent` field ONLY when the work item is
  untyped (type=None) and `is_issue_type_enabled` is off — otherwise the type-level
  check rejects it (400). Seeded work items are untyped, so parenting works.
- Epics also appear in the work-items list (they are Epic-typed work items); exclude
  them when matching task work items.
"""

from __future__ import annotations

from ..errors import PlaneError

TRACKING_PREFIX = "[Tracking] "
WI_FIELDS = ["id", "name", "external_id", "parent", "assignees",
             "start_date", "target_date"]


def enrich(manifest, make_client, *, assignee, start_date, target_date_for, dry_run):
    default_ws = manifest.get("default_workspace", "dkc")
    result = {"epics_enabled": [], "epics_created": [], "wired": 0,
              "assigned": 0, "tracking_deleted": 0, "errors": [], "dry_run": dry_run}
    cache = {}
    for client in manifest.get("clients", []):
        ws = client.get("workspace", default_ws)
        try:
            _enrich_client(client, ws, make_client, cache, result,
                           assignee=assignee, start_date=start_date,
                           target_date_for=target_date_for, dry_run=dry_run)
        except Exception as exc:  # noqa: BLE001
            result["errors"].append({"client": client.get("name"), "error": str(exc)})
    return result


def _projects(ws, make_client, cache):
    if ws not in cache:
        wsc = make_client(ws, None)
        idx = {}
        for p in wsc.list_projects():
            idx[("ident", p.get("identifier"))] = p
            idx[("name", p.get("name"))] = p
        cache[ws] = idx
    return cache[ws]


def _enrich_client(client, ws, make_client, cache, result, *,
                   assignee, start_date, target_date_for, dry_run):
    from .seed import identifier_for
    idx = _projects(ws, make_client, cache)
    proj = idx.get(("ident", identifier_for(client))) or \
        idx.get(("name", client.get("project", client["name"])))
    if not proj:
        return
    pc = make_client(ws, proj["id"])

    if dry_run:
        for i, ep in enumerate(client.get("epics", []), 1):
            result["epics_created"].append({"name": ep["name"], "dry_run": True})
        result["epics_enabled"].append(proj["name"])
        return

    # 1. enable epics
    try:
        pc.enable_epics()
    except PlaneError as exc:
        result["errors"].append({"client": client["name"], "error": f"enable_epics: {exc}"})
    result["epics_enabled"].append(proj["name"])

    epics_by_name = {e["name"]: e for e in pc.list_epics()}
    epic_ids = {e["id"] for e in epics_by_name.values()}
    wis = pc.list_work_items(fields=WI_FIELDS)
    wis_by_name = {w["name"]: w for w in wis if w["id"] not in epic_ids}

    # 2/3. per manifest workstream: ensure Epic, then wire + assign/date its work items
    for i, ep in enumerate(client.get("epics", []), 1):
        ename = ep["name"]
        epic = epics_by_name.get(ename)
        if not epic:
            epic = pc.create_epic({
                "name": ename, "external_source": "dkplane",
                "external_id": f"ep:{client['slug']}/{i}",
                "assignees": [assignee], "start_date": start_date,
                "target_date": target_date_for(0)})
            epics_by_name[ename] = epic
            result["epics_created"].append({"name": ename, "id": epic.get("id")})
        elif not epic.get("assignees"):
            _try(pc.patch_epic, epic["id"], {"assignees": [assignee],
                 "start_date": start_date, "target_date": target_date_for(0)},
                 result=result)
        for j, wname in enumerate(ep.get("work_items", []), 1):
            w = wis_by_name.get(wname)
            if not w:
                continue
            body = {}
            if w.get("parent") != epic["id"]:
                body["parent"] = epic["id"]
            if not w.get("assignees"):
                body["assignees"] = [assignee]
            if not (w.get("start_date") and w.get("target_date")):
                body["start_date"] = start_date
                body["target_date"] = target_date_for(j)
            if not body:
                continue
            if _try(pc.patch_work_item, w["id"], body, result=result):
                if "parent" in body:
                    result["wired"] += 1
                if "assignees" in body:
                    result["assigned"] += 1

    # 4. delete leftover [Tracking] placeholders
    for w in wis:
        if w["name"].startswith(TRACKING_PREFIX):
            if _try(pc.delete_work_item, w["id"], result=result):
                result["tracking_deleted"] += 1


def _try(fn, *args, result):
    try:
        fn(*args)
        return True
    except PlaneError as exc:
        result["errors"].append({"op": getattr(fn, "__name__", "?"), "error": str(exc)})
        return False
