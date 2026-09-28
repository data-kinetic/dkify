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
from ..errors import UnmappedRefused
from . import plan as planner


# `parent` is pulled so a stage or task item that sits under the wrong parent is moved.
REMOTE_FIELDS = ["id", "name", "state", "labels", "parent", "updated_at"]


def pull(client, feature, maptable, *, stage_view=None, stage_items="create",
         task_items="create"):
    """Read-only: fetch remote work items, return (remote_index, drift)."""
    remote_index = {wi.get("id"): wi for wi in client.iter_work_items(
        fields=REMOTE_FIELDS, expand=["state"])}
    actions, conflicts, report = planner.build_plan(
        feature, remote_index, maptable, stage_view=stage_view, stage_items=stage_items,
        task_items=task_items, completed=client.completed_states(),
        cancelled=client.cancelled_states())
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


def sync(client, feature, maptable, *, dry_run, require_schema=True,
         stage_view=None, stage_items="create", task_items="create"):
    """Full reconcile. Returns a report dict. On dry_run, performs zero writes."""
    if require_schema:
        cache = maptable.schema_cache
        if not cache:
            cache = refresh_schema(client, maptable)
        schema_mod.require_writable(cache)

    remote_index = {wi.get("id"): wi for wi in client.iter_work_items(
        fields=REMOTE_FIELDS, expand=["state"])}
    # The completed states come from the same live read the Done guard uses, so an item
    # the validator closed is recognised even when the schema cache predates the state.
    completed = client.completed_states()
    actions, conflicts, report = planner.build_plan(
        feature, remote_index, maptable, stage_view=stage_view, stage_items=stage_items,
        task_items=task_items, completed=completed, cancelled=client.cancelled_states())

    result = {
        "planned": [a.to_dict() for a in actions],
        "conflicts": [c.to_dict() for c in conflicts],
        "report": report,
        "created": [],
        "updated": [],
        "skipped": [],
    }
    # link-only means "never create": a ref nobody linked stops the whole push, dry run
    # included, before any write -- a partial push would leave the view half-updated.
    if report["unmapped"]:
        refs = ", ".join(report["unmapped"])
        raise UnmappedRefused(
            f"stage_items is link-only and {refs} has no linked Plane item; push writes "
            "nothing until it is linked (see report.unmapped_remedy)", result=result)
    if dry_run:
        planner.validate_plan(actions, completed)
        result["skipped"] = [a.local_ref for a in actions]
        return result

    # PUSH — dependency order: epic, then stage items, then tasks, so each parent
    # exists (and is in the map) before the item that names it via `parent_ref`.
    actions.sort(key=_push_rank)
    for action in actions:
        try:
            _execute(client, maptable, action, result)
            maptable.save()           # incremental persist (crash-safe)
        except Exception as exc:       # noqa: BLE001 — record + continue per item
            result.setdefault("errors", []).append({
                "local_ref": action.local_ref, "op": action.op, "error": str(exc),
            })
    return result


def _push_rank(action):
    if action.plane_type == "epic":
        return 0
    return 1 if action.local_ref.startswith("stage:") else 2


def _resolve_parent(maptable, action):
    """Fill `parent` from the map when the plan could only name the parent's ref."""
    if not action.parent_ref or "parent" in action.payload:
        return
    parent_id = ((maptable.get(action.parent_ref) or {}).get("plane_id"))
    if parent_id:
        action.payload["parent"] = parent_id


def _execute(client, maptable, action, result):
    _resolve_parent(maptable, action)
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
        if not action.payload:          # only a parent that failed to be created
            result["skipped"].append(action.local_ref)
            return
        updated = client.patch_work_item(action.plane_id, action.payload)
        # Every ref linked to this item (stages can share one) records the new etag, so
        # none of them reads our own write as a remote change next time.
        refs = {l["local_ref"] for l in maptable.links()
                if l.get("plane_id") == action.plane_id} | {action.local_ref}
        for ref in sorted(refs):
            maptable.upsert(ref, plane_type="work_item", plane_id=action.plane_id,
                            etag=(updated or {}).get("updated_at"))
        result["updated"].append({"local_ref": action.local_ref,
                                  "plane_id": action.plane_id, "fields": action.reason})
    else:
        result["skipped"].append(action.local_ref)
