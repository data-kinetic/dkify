"""Generic, idempotent population of a Plane instance from a manifest.

One manifest describes `projects[]`, each with `labels`, `cycles`, `modules`, and
`work_items` (with optional `cycle`/`module` membership by key, `description_html`,
`state`, `priority`). Every dkplane-created object is stamped
`external_source="dkplane"` + a stable `external_id` derived from the manifest `key`
fields, so re-running is a no-op and objects stay identifiable / reversible.

Targets only **Community-edition-safe** primitives (projects, work items, cycles,
modules, labels, states) — no Milestones/Epics — so the same manifest works on a
self-hosted Community instance (e.g. moon-knight) and on Cloud.

`--dry-run` plans creates/updates/deletes and writes nothing. Live mode is additive;
deletes require `allow_delete` and only remove `external_source="dkplane"` work items
absent from the manifest.
"""

from __future__ import annotations

import re

from ..errors import PlaneError
from ..schema import STATE_CANDIDATES, VERIFYING_LABEL
from .overview import resolve_member_id

EXTERNAL_SOURCE = "dkplane"
PRIORITIES = {"urgent", "high", "medium", "low", "none"}
DATE_FIELDS = ("start_date", "end_date", "target_date")


def _changed(key, current, wanted):
    """Idempotency comparison. Date fields round-trip as full datetimes
    (`2026-07-01T00:00:00Z`) and may be dropped (None) by the external API — normalise to
    `YYYY-MM-DD` and never re-patch a value the API refused to store. `assignees` compares
    as a set of ids (order-insensitive)."""
    # description_html + assignees are set-on-create only: Plane reformats HTML, and some
    # self-hosted builds silently ignore assignee writes — re-diffing either just churns.
    if key in ("description_html", "assignees"):
        return False
    if key == "labels":      # additive: an item may carry labels the manifest doesn't name
        return not set(wanted or []) <= set(_ids(current))
    if key in DATE_FIELDS:   # normalise to YYYY-MM-DD (round-trips as a full datetime)
        return str(current or "")[:10] != str(wanted or "")[:10]
    return current != wanted


def apply_populate(make_client, manifest, *, dry_run, allow_delete=False):
    ws = manifest.get("workspace") or manifest.get("default_workspace")
    result = {"workspace": ws, "dry_run": dry_run, "allow_delete": allow_delete,
              "projects": [], "errors": []}
    if not ws:
        result["errors"].append("manifest missing `workspace`")
        return result

    wsc = make_client(ws, None)
    proj_index = {}
    for p in wsc.list_projects():
        proj_index[("ident", p.get("identifier"))] = p
        proj_index[("name", p.get("name"))] = p

    # Resolve a manifest-level `assignee` (e.g. "nick") to a member id once.
    assignee_id = resolve_member_id(wsc, manifest["assignee"]) if manifest.get("assignee") else None
    result["assignee_id"] = assignee_id

    for pj in manifest.get("projects", []):
        try:
            result["projects"].append(
                _apply_project(make_client, ws, pj, proj_index, dry_run, allow_delete,
                               assignee_id))
        except PlaneError as exc:
            result["errors"].append({"project": pj.get("key"), "error": str(exc)})
    return result


def _apply_project(make_client, ws, pj, proj_index, dry_run, allow_delete, assignee_id=None):
    pkey = pj["key"]
    name = pj.get("name", pkey)
    ident = _identifier(pj)
    row = {"key": pkey, "project": name, "created": False,
           "labels": {"create": 0}, "cycles": {"create": 0, "update": 0},
           "modules": {"create": 0, "update": 0},
           "work_items": {"create": 0, "update": 0, "delete": 0}, "errors": []}

    # Pre-flight: surface work items that reference a cycle/module not defined on this
    # project (a typo would otherwise silently skip the attach). Runs in dry-run too.
    _check_refs(pj, row)

    # Cycles/modules are gated per project by the `*_view` flags; without them, cycle/
    # module create 400s ("not enabled"). The `/features/` endpoint is 404 on the
    # self-hosted external API, so toggle via the project itself instead.
    views = {}
    if pj.get("cycles"):
        views["cycle_view"] = True
    if pj.get("modules"):
        views["module_view"] = True

    proj = proj_index.get(("ident", ident)) or proj_index.get(("name", name))
    if not proj:
        if dry_run:
            row["created"] = "would-create"
            row["planned"] = _plan_new(pj)
            return row
        body = {"name": name, "identifier": ident, **views}
        if pj.get("description"):
            body["description"] = pj["description"]
        proj = make_client(ws, None).create_project(body)
        proj_index[("ident", ident)] = proj
        row["created"] = True

    pc = make_client(ws, proj["id"])
    if views and not dry_run and not row["created"]:   # ensure flags on an existing project
        _try(pc.patch_project, views, row=row)
    _apply_labels(pc, pj, row, dry_run)
    cyc_ids = _apply_grouping(pc, pj, "cycles", "cy", pkey, row, dry_run)
    mod_ids = _apply_grouping(pc, pj, "modules", "mod", pkey, row, dry_run)
    _apply_work_items(pc, pj, pkey, cyc_ids, mod_ids, row, dry_run, allow_delete,
                      assignee_id)
    return row


# --- labels (seed-once by name) ---------------------------------------------
def _apply_labels(pc, pj, row, dry_run):
    want = pj.get("labels") or []
    if not want:
        return
    have = {l.get("name") for l in pc.list_labels()}
    for lname in want:
        if lname in have:
            continue
        if dry_run:
            row["labels"]["create"] += 1
        elif _try(pc.create_label, {"name": lname}, row=row):
            row["labels"]["create"] += 1


# --- cycles / modules (upsert by external_id) -------------------------------
def _apply_grouping(pc, pj, field, prefix, pkey, row, dry_run):
    """Upsert cycles or modules; returns {manifest_key: object_id} for attach."""
    items = pj.get(field) or []
    key_to_id = {}
    if not items:
        return key_to_id
    lister = pc.list_cycles if field == "cycles" else pc.list_modules
    creator = pc.create_cycle if field == "cycles" else pc.create_module
    patcher = pc.patch_cycle if field == "cycles" else pc.patch_module
    existing = {o.get("external_id"): o for o in lister() if o.get("external_id")}
    for it in items:
        eid = f"{prefix}:{pkey}/{it['key']}"
        body = _grouping_body(it, field, eid)
        cur = existing.get(eid)
        if cur:
            key_to_id[it["key"]] = cur.get("id")
            diff = {k: v for k, v in body.items()
                    if k not in ("external_id", "external_source")
                    and _changed(k, cur.get(k), v)}
            if diff:
                if not dry_run:
                    _try(patcher, cur["id"], diff, row=row)
                row[field]["update"] += 1
        elif dry_run:
            row[field]["create"] += 1
        else:
            try:
                created = creator(body)
            except PlaneError as exc:   # feature/endpoint gap → log + continue (no abort)
                row.setdefault("errors", []).append(str(exc))
                row[field]["failed"] = row[field].get("failed", 0) + 1
                continue
            key_to_id[it["key"]] = (created or {}).get("id")
            row[field]["create"] += 1
    return key_to_id


def _grouping_body(it, field, eid):
    body = {"name": it["name"], "external_source": EXTERNAL_SOURCE, "external_id": eid}
    if it.get("description"):
        body["description"] = it["description"]
    if it.get("start"):
        body["start_date"] = it["start"]
    if it.get("end"):
        body["end_date" if field == "cycles" else "target_date"] = it["end"]
    return body


# --- work items (upsert by external_id, attach to cycle/module on create) ----
def _apply_work_items(pc, pj, pkey, cyc_ids, mod_ids, row, dry_run, allow_delete,
                      assignee_id=None):
    items = pj.get("work_items") or []
    states = {s["name"]: s["id"] for s in pc.list_states()}
    verifying_label = (next((l.get("id") for l in pc.list_labels()
                             if l.get("name") == VERIFYING_LABEL), None)
                       if any(wi.get("state") == "Verifying" for wi in items) else None)
    existing = {w.get("external_id"): w for w in
                pc.list_work_items(fields=["id", "name", "external_id", "state",
                                           "priority", "start_date", "target_date",
                                           "assignees", "labels"]) if w.get("external_id")}
    manifest_eids = set()
    for wi in items:
        eid = f"wi:{pkey}/{wi['key']}"
        manifest_eids.add(eid)
        body = _work_item_body(wi, states, assignee_id, verifying_label)
        cur = existing.get(eid)
        if cur:
            diff = {k: v for k, v in body.items() if _changed(k, cur.get(k), v)}
            if "labels" in diff:     # Plane replaces the set on PATCH: keep the others
                diff["labels"] = _ids(cur.get("labels")) + [
                    l for l in diff["labels"] if l not in _ids(cur.get("labels"))]
            if diff:
                if not dry_run:
                    _try(pc.patch_work_item, cur["id"], diff, row=row)
                row["work_items"]["update"] += 1
        elif dry_run:
            row["work_items"]["create"] += 1
        else:
            created = pc.create_work_item({**body, "external_source": EXTERNAL_SOURCE,
                                           "external_id": eid})
            wid = (created or {}).get("id")
            row["work_items"]["create"] += 1
            _attach(pc, wi, wid, cyc_ids, mod_ids, row)

    # drift deletes: dkplane work items for this project key not in the manifest
    if allow_delete and not dry_run:
        for eid, w in existing.items():
            if eid.startswith(f"wi:{pkey}/") and eid not in manifest_eids:
                if _try(pc.delete_work_item, w["id"], row=row):
                    row["work_items"]["delete"] += 1
    elif allow_delete and dry_run:
        row["work_items"]["delete"] += sum(
            1 for eid in existing if eid.startswith(f"wi:{pkey}/")
            and eid not in manifest_eids)


def _work_item_body(wi, states, assignee_id=None, verifying_label=None):
    body = {"name": wi["name"]}
    if wi.get("description_html"):
        body["description_html"] = wi["description_html"]
    state_id = _state_id(wi.get("state"), states)
    if state_id:
        body["state"] = state_id
    elif wi.get("state") == "Verifying" and verifying_label:
        # No Verifying state in this project: the label is the fallback (FR-013).
        body["labels"] = [verifying_label]
    if wi.get("priority") in PRIORITIES:
        body["priority"] = wi["priority"]
    if wi.get("start"):
        body["start_date"] = wi["start"]
    if wi.get("target"):
        body["target_date"] = wi["target"]
    if assignee_id:
        body["assignees"] = [assignee_id]
    return body


def _state_id(name, states):
    """A manifest state name -> id. `Verifying` also matches the project's own name for
    it ("In Verification", "Validating"), as `schema.STATE_CANDIDATES` lists them."""
    if not name:
        return None
    if states.get(name):
        return states[name]
    if name == "Verifying":
        by_lower = {str(n).strip().lower(): i for n, i in states.items()}
        return next((by_lower[c] for c in STATE_CANDIDATES["verifying"] if c in by_lower),
                    None)
    return None


def _ids(labels):
    """Label ids from a work item's `labels`, which the API returns as ids or objects."""
    return [l.get("id") if isinstance(l, dict) else l for l in labels or []]


def _attach(pc, wi, wid, cyc_ids, mod_ids, row):
    if not wid:
        return
    if wi.get("cycle") and cyc_ids.get(wi["cycle"]):
        _try(pc.attach_cycle_work_items, cyc_ids[wi["cycle"]], [wid], row=row)
    if wi.get("module") and mod_ids.get(wi["module"]):
        _try(pc.attach_module_work_items, mod_ids[wi["module"]], [wid], row=row)


# --- helpers ----------------------------------------------------------------
def _check_refs(pj, row):
    """Record work items whose `cycle`/`module` key isn't defined on the project."""
    cyc = {c["key"] for c in pj.get("cycles") or []}
    mod = {m["key"] for m in pj.get("modules") or []}
    for wi in pj.get("work_items") or []:
        if wi.get("cycle") and wi["cycle"] not in cyc:
            row["errors"].append(f"work_item {wi.get('key')}: unknown cycle '{wi['cycle']}'")
        if wi.get("module") and wi["module"] not in mod:
            row["errors"].append(f"work_item {wi.get('key')}: unknown module '{wi['module']}'")


def _identifier(pj):
    base = re.sub(r"[^A-Za-z0-9]", "", pj.get("identifier") or pj["key"]).upper()
    return (base or "DKP")[:10]


def _plan_new(pj):
    return {"labels": len(pj.get("labels") or []),
            "cycles": len(pj.get("cycles") or []),
            "modules": len(pj.get("modules") or []),
            "work_items": len(pj.get("work_items") or [])}


def _try(fn, *args, row):
    try:
        fn(*args)
        return True
    except PlaneError as exc:
        row.setdefault("errors", []).append(str(exc))
        return False
