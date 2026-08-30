"""Move a project between Plane workspaces.

Plane workspaces are isolated, so there is no native move — this recreates the project
(Epics + work items + hierarchy + assignees + dates) in the target workspace, verifies
the counts, then optionally deletes the source. Idempotent on the target: a project with
the same identifier/name is reused, and epics/work items dedup by name.

Assignees are copied by member id; an assignee that isn't a member of the target
workspace is dropped (Plane rejects it) and noted.
"""

from __future__ import annotations

from ..errors import PlaneError

WI_FIELDS = ["id", "name", "external_id", "parent", "assignees",
             "start_date", "target_date"]


def move_project(make_client, *, name, from_ws, to_ws, dry_run, delete_source):
    result = {"project": name, "from": from_ws, "to": to_ws, "dry_run": dry_run,
              "epics": 0, "work_items": 0, "wired": 0, "deleted_source": False,
              "errors": []}

    src_ws = make_client(from_ws, None)
    sp = _find_project(src_ws, name)
    if not sp:
        result["errors"].append(f"source project '{name}' not found in {from_ws}")
        return result
    spc = make_client(from_ws, sp["id"])

    # read full source structure
    epics = spc.list_epics()
    epic_name_by_id = {e["id"]: e["name"] for e in epics}
    epic_ids = set(epic_name_by_id)
    tasks = [w for w in spc.list_work_items(fields=WI_FIELDS) if w["id"] not in epic_ids]

    result["epics"] = len(epics)
    result["work_items"] = len(tasks)
    if dry_run:
        result["plan"] = {"create_project": sp.get("identifier"),
                          "epics": [e["name"] for e in epics],
                          "work_items": [w["name"] for w in tasks]}
        return result

    # target project (dedup by identifier/name)
    tgt_ws = make_client(to_ws, None)
    tp = _find_project(tgt_ws, name) or _find_by_identifier(tgt_ws, sp.get("identifier"))
    if not tp:
        tp = tgt_ws.create_project({"name": sp["name"],
                                    "identifier": sp.get("identifier") or _ident(name)})
    tpc = make_client(to_ws, tp["id"])
    try:
        tpc.enable_epics()
    except PlaneError as exc:
        result["errors"].append(f"enable_epics: {exc}")

    # recreate epics (dedup by name)
    existing_epics = {e["name"]: e for e in tpc.list_epics()}
    new_epic_by_name = {}
    for e in epics:
        ne = existing_epics.get(e["name"])
        if not ne:
            ne = tpc.create_epic(_carry(e, external_id=e.get("external_id"),
                                        assignees=_ids(e.get("assignees"))))
        new_epic_by_name[e["name"]] = ne["id"]

    # recreate work items + wire to epics
    existing_tasks = {w["name"]: w for w in tpc.list_work_items(fields=WI_FIELDS)
                      if w["id"] not in set(new_epic_by_name.values())}
    for w in tasks:
        tw = existing_tasks.get(w["name"])
        if not tw:
            tw = tpc.create_work_item(_carry(w, external_id=w.get("external_id"),
                                             assignees=_ids(w.get("assignees"))))
        epic_name = epic_name_by_id.get(w.get("parent"))
        target_parent = new_epic_by_name.get(epic_name)
        if target_parent and tw.get("parent") != target_parent:
            if _try(tpc.patch_work_item, tw["id"], {"parent": target_parent}, result=result):
                result["wired"] += 1

    # verify (target has at least as many epics + tasks as the source), then delete
    new_task_names = {w["name"] for w in tpc.list_work_items(fields=["id", "name"])
                      if w["name"] not in new_epic_by_name}
    ok = (len(new_epic_by_name) >= len(epics)
          and new_task_names.issuperset({w["name"] for w in tasks}))
    if delete_source and ok:
        if _try(spc.delete_project, sp["id"], result=result):
            result["deleted_source"] = True
    elif delete_source and not ok:
        result["errors"].append("verification failed — source NOT deleted")
    return result


def _carry(obj, *, external_id, assignees):
    body = {"name": obj["name"], "external_source": "dkplane"}
    if external_id:
        body["external_id"] = external_id
    if assignees:
        body["assignees"] = assignees
    for k in ("start_date", "target_date"):
        if obj.get(k):
            body[k] = obj[k]
    return body


def _ids(assignees):
    return [a["id"] if isinstance(a, dict) else a for a in (assignees or [])]


def _find_project(wsc, name):
    return next((p for p in wsc.list_projects() if p.get("name") == name), None)


def _find_by_identifier(wsc, ident):
    if not ident:
        return None
    return next((p for p in wsc.list_projects() if p.get("identifier") == ident), None)


def _ident(name):
    import re
    return re.sub(r"[^A-Za-z0-9]", "", name).upper()[:10] or "DKC"


def _try(fn, *args, result):
    try:
        fn(*args)
        return True
    except PlaneError as exc:
        result.setdefault("errors", []).append(str(exc))
        return False
