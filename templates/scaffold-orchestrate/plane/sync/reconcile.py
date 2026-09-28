"""Reconciler — PULL then PLAN then PUSH (idempotent), with REPORT.

  PREFLIGHT  config + map + auth; on push, fetch runtime schema (read-only).
  PULL       read-only fetch of remote work items (tight projection).
  PLAN       pure diff -> actions + conflicts (plan.build_plan).
  PUSH       execute actions create-once-then-PATCH; persist plane_id immediately;
             skipped entirely on --dry-run.
  REPORT     structured result dict for the JSON envelope.
"""

from __future__ import annotations

from .. import schema as schema_mod
from . import plan as planner


def pull(client, feature, maptable):
    """Read-only: fetch remote work items, return (remote_index, drift)."""
    remote_index = {wi.get("id"): wi for wi in client.iter_work_items(
        fields=["id", "name", "state", "labels", "updated_at"], expand=["state"])}
    actions, conflicts, report = planner.build_plan(feature, remote_index, maptable)
    drift = {
        "would_create": [a.to_dict() for a in actions if a.op.startswith("create")],
        "would_update": [a.to_dict() for a in actions if a.op.startswith("patch")],
        "conflicts": [c.to_dict() for c in conflicts],
        "report": report,
    }
    return remote_index, drift


def refresh_schema(client, maptable):
    """Read runtime schema and cache it. Read-only against Plane."""
    cache = schema_mod.fetch_schema(client)
    maptable.set_schema_cache(cache)
    maptable.save()
    return cache


def sync(client, feature, maptable, *, dry_run, require_schema=True):
    """Full reconcile. Returns a report dict. On dry_run, performs zero writes."""
    if require_schema:
        cache = maptable.schema_cache
        if not cache:
            cache = refresh_schema(client, maptable)
        schema_mod.require_writable(cache)

    remote_index = {wi.get("id"): wi for wi in client.iter_work_items(
        fields=["id", "name", "state", "labels", "updated_at"], expand=["state"])}
    actions, conflicts, report = planner.build_plan(feature, remote_index, maptable)

    result = {
        "planned": [a.to_dict() for a in actions],
        "conflicts": [c.to_dict() for c in conflicts],
        "report": report,
        "created": [],
        "updated": [],
        "skipped": [],
    }
    if dry_run:
        planner.validate_plan(actions, client.completed_states())
        result["skipped"] = [a.local_ref for a in actions]
        return result

    # PUSH — dependency order: epics first (so work items can parent to them).
    actions.sort(key=lambda a: 0 if a.plane_type == "epic" else 1)
    for action in actions:
        try:
            _execute(client, maptable, action, result)
            maptable.save()           # incremental persist (crash-safe)
        except Exception as exc:       # noqa: BLE001 — record + continue per item
            result.setdefault("errors", []).append({
                "local_ref": action.local_ref, "op": action.op, "error": str(exc),
            })
    return result


def _execute(client, maptable, action, result):
    if action.op == "create_epic":
        created = client.create_epic(action.payload)
        pid = (created or {}).get("id")
        maptable.upsert(action.local_ref, plane_type="epic", plane_id=pid,
                        etag=(created or {}).get("updated_at"))
        result["created"].append({"local_ref": action.local_ref, "plane_id": pid})
    elif action.op == "create_work_item":
        created = client.create_work_item(action.payload)
        pid = (created or {}).get("id")
        maptable.upsert(action.local_ref, plane_type="work_item", plane_id=pid,
                        etag=(created or {}).get("updated_at"))
        result["created"].append({"local_ref": action.local_ref, "plane_id": pid})
    elif action.op == "patch_work_item":
        updated = client.patch_work_item(action.plane_id, action.payload)
        maptable.upsert(action.local_ref, plane_type="work_item",
                        plane_id=action.plane_id,
                        etag=(updated or {}).get("updated_at"))
        result["updated"].append({"local_ref": action.local_ref,
                                  "plane_id": action.plane_id, "fields": action.reason})
    else:
        result["skipped"].append(action.local_ref)
