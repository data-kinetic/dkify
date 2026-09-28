"""Build a reconcile Plan (a pure list of Actions) from local + remote + map.

No I/O writes here — the planner is pure so `--dry-run` can print exactly what `push`
would do. The reconciler executes the Plan.
"""

from __future__ import annotations

from ..errors import DoneStateRefused
from . import diff
from .actions import Action, Conflict


def build_plan(feature, remote_index, maptable):
    """Return (actions, conflicts, report).

    feature      : local.artifacts.Feature
    remote_index : dict plane_id -> remote work-item dict (already pulled)
    maptable     : local.maptable.MapTable
    """
    actions = []
    conflicts = []
    schema_cache = maptable.schema_cache

    # 1. Epic for the feature
    epic_ref = feature.epic_ref()
    epic_link = maptable.get(epic_ref)
    epic_id = epic_link.get("plane_id") if epic_link else None
    if epic_id is None:
        actions.append(Action(
            op="create_epic", local_ref=epic_ref, plane_type="epic",
            payload={"name": feature.slug}, reason="feature has no epic",
        ))

    # 2. Work items for tasks
    for task in feature.tasks:
        ref = feature.task_ref(task.tid)
        link = maptable.get(ref)
        if link is None or not link.get("plane_id"):
            actions.append(Action(
                op="create_work_item", local_ref=ref, plane_type="work_item",
                payload=diff.work_item_create_payload(task, schema_cache, epic_id),
                reason="new task",
            ))
            continue
        plane_id = link["plane_id"]
        remote = remote_index.get(plane_id)
        if remote is None:
            conflicts.append(Conflict(
                local_ref=ref, plane_id=plane_id,
                detail="mapped work item missing remotely (deleted in Plane?)"))
            continue
        patch, reason = diff.work_item_diff(task, remote, schema_cache)
        if patch:
            # remote-drift detection: etag changed since we last synced
            if _remote_changed(link, remote):
                conflicts.append(Conflict(
                    local_ref=ref, plane_id=plane_id,
                    detail=f"both changed (remote updated_at moved); fields={reason}"))
            actions.append(Action(
                op="patch_work_item", local_ref=ref, plane_type="work_item",
                plane_id=plane_id, payload=patch, reason=reason))

    # 3. remote-only items (mapped ids we know vs everything pulled) -> report
    known = {l.get("plane_id") for l in maptable.links()}
    remote_only = [rid for rid in remote_index if rid not in known]

    report = {
        "epic_exists": epic_id is not None,
        "task_count": len(feature.tasks),
        "remote_only": remote_only,
    }
    return actions, conflicts, report


def validate_plan(actions, completed):
    """Refuse a plan that would set any item to a completed-group state (FR-014).

    completed : {state id: name}, as `PlaneClient.completed_states()` resolves it.

    The client's Done guard refuses each such write, but a dry run issues none, so
    without this a map whose cache asks for Done would print a clean plan and fail only
    on the real push. Every offending action is named, not just the first.
    """
    offending = [a for a in actions if (a.payload or {}).get("state") in completed]
    if not offending:
        return
    items = ", ".join(
        f'{a.local_ref} -> "{completed[a.payload["state"]]}"' for a in offending)
    raise DoneStateRefused(
        f"plan sets {len(offending)} item(s) to a state in Plane's completed group "
        f"({items}): only the validator (DKOSPLAT-57) moves work to Done. "
        "dkify writes Verifying; fix the map's state mapping and re-run.")


def _remote_changed(link, remote):
    etag = link.get("etag")
    return bool(etag) and remote.get("updated_at") and remote["updated_at"] != etag
