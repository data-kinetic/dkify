"""Seed Plane from a client manifest — idempotent, external_id-keyed.

Creates, per client: a Project, a tracking item (a real Epic where the project has
the Epics feature enabled, else a parent Work Item), and child Work Items per
workstream. Every created object is stamped external_source="dkplane" + a stable
external_id so re-running is a no-op and our objects stay identifiable/reversible.

The Epics feature is per-project (a fresh project 404s on POST .../epics/); the tracking
item therefore falls back to a parent Work Item when Epic creation 404s.
"""

from __future__ import annotations

import re

from ..errors import NotFoundError, PlaneError

EXTERNAL_SOURCE = "dkplane"


def slugify(s, maxlen=40):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:maxlen]


def identifier_for(client):
    """Plane project identifier — short uppercase code, <=12 chars, unique-ish."""
    base = re.sub(r"[^A-Za-z0-9]", "", client.get("identifier") or client["slug"]).upper()
    return (base or "DKC")[:10]


def run_seed(manifest, make_client, *, dry_run):
    """make_client(workspace, project_id=None) -> PlaneClient (writes_confirmed)."""
    default_ws = manifest.get("default_workspace", "dkc")
    result = {"created": [], "existing": [], "errors": [], "dry_run": dry_run}
    project_cache = {}   # workspace -> {identifier|name: project}; one list call per ws

    for client in manifest.get("clients", []):
        ws = client.get("workspace", default_ws)
        try:
            _seed_client(client, ws, make_client, dry_run, result, project_cache)
        except Exception as exc:  # noqa: BLE001 — record + continue per client
            result["errors"].append({"client": client.get("name"), "error": str(exc)})
    return result


def _projects_for(ws, make_client, project_cache):
    """List a workspace's projects ONCE and cache (by identifier and by name)."""
    if ws not in project_cache:
        wsc = make_client(ws, None)
        idx = {}
        for p in wsc.list_projects():
            idx[("ident", p.get("identifier"))] = p
            idx[("name", p.get("name"))] = p
        project_cache[ws] = idx
    return project_cache[ws]


def _seed_client(client, ws, make_client, dry_run, result, project_cache):
    name = client["name"]
    project_name = client.get("project", name)
    ident = identifier_for(client)

    # 1. project (dedup by identifier or name) — cached per workspace
    idx = _projects_for(ws, make_client, project_cache)
    proj = idx.get(("ident", ident)) or idx.get(("name", project_name))
    newly_created = False
    if proj:
        proj_id = proj["id"]
        result["existing"].append({"type": "project", "name": project_name, "id": proj_id})
    elif dry_run:
        result["created"].append({"type": "project", "name": project_name,
                                  "identifier": ident, "dry_run": True})
        proj_id = None
    else:
        created = make_client(ws, None).create_project(
            {"name": project_name, "identifier": ident})
        proj_id = created.get("id")
        newly_created = True
        idx[("ident", ident)] = created   # keep cache warm
        result["created"].append({"type": "project", "name": project_name, "id": proj_id})

    pc = make_client(ws, proj_id) if proj_id else None

    # pre-index existing work items by external_id (skip for brand-new empty projects)
    existing_eids = set()
    if pc and not newly_created:
        try:
            existing_eids = {w.get("external_id") for w in pc.list_work_items(
                fields=["id", "name", "external_id", "parent"]) if w.get("external_id")}
        except PlaneError:
            pass

    # 2. tracking item(s) + 3. work items
    for i, epic in enumerate(client.get("epics", []), 1):
        track_eid = f"epic:{client['slug']}/{i}"
        if pc is None:
            # dry-run on a not-yet-created project — report the full plan
            result["created"].append({"type": "tracking(epic|parent)",
                                      "name": epic["name"], "external_id": track_eid,
                                      "dry_run": True})
            for j, wi in enumerate(epic.get("work_items", []), 1):
                result["created"].append({"type": "work_item", "name": wi,
                                          "external_id": f"wi:{client['slug']}/{i}.{j}",
                                          "dry_run": True})
            continue
        track_id = _ensure_tracking(pc, epic["name"], track_eid, existing_eids,
                                    dry_run, result)
        for j, wi in enumerate(epic.get("work_items", []), 1):
            wi_eid = f"wi:{client['slug']}/{i}.{j}"
            _ensure_work_item(pc, wi, wi_eid, track_id, existing_eids,
                              dry_run, result)


def _ensure_tracking(pc, name, eid, existing_eids, dry_run, result):
    if eid in existing_eids:
        result["existing"].append({"type": "tracking", "external_id": eid})
        return _find_by_external_id(pc, eid)
    if dry_run:
        result["created"].append({"type": "tracking(epic|parent)", "name": name,
                                  "external_id": eid, "dry_run": True})
        return None
    body = {"name": name, "external_source": EXTERNAL_SOURCE, "external_id": eid}
    try:
        created = pc.create_epic(body)
        result["created"].append({"type": "epic", "name": name, "id": created.get("id")})
    except NotFoundError:
        # Epics feature not enabled on this project -> tracking parent work item
        created = pc.create_work_item({**body, "name": f"[Tracking] {name}"})
        result["created"].append({"type": "tracking_work_item", "name": name,
                                  "id": created.get("id")})
    existing_eids.add(eid)
    return created.get("id")


def _ensure_work_item(pc, name, eid, parent_id, existing_eids, dry_run, result):
    if eid in existing_eids:
        result["existing"].append({"type": "work_item", "external_id": eid})
        return
    if dry_run:
        result["created"].append({"type": "work_item", "name": name,
                                  "external_id": eid, "parent": parent_id, "dry_run": True})
        return
    body = {"name": name, "external_source": EXTERNAL_SOURCE, "external_id": eid}
    if parent_id:
        body["parent"] = parent_id
    created = pc.create_work_item(body)
    existing_eids.add(eid)
    result["created"].append({"type": "work_item", "name": name, "id": created.get("id")})


def _find_by_external_id(pc, eid):
    for w in pc.list_work_items(fields=["id", "external_id"]):
        if w.get("external_id") == eid:
            return w.get("id")
    return None
