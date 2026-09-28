"""Build a reconcile Plan (a pure list of Actions) from local + remote + map.

No I/O writes here — the planner is pure so `--dry-run` can print exactly what `push`
would do. The reconciler executes the Plan.
"""

from __future__ import annotations

from ..errors import ConfigError, DoneStateRefused
from ..local.artifacts import StageView
from . import diff
from .actions import Action, Conflict

STAGE_ITEMS = ("create", "link-only")


def build_plan(feature, remote_index, maptable, *, stage_view=None, stage_items="create"):
    """Return (actions, conflicts, report).

    feature      : local.artifacts.Feature
    remote_index : dict plane_id -> remote work-item dict (already pulled)
    maptable     : local.maptable.MapTable
    stage_view   : local.artifacts.StageView; None means the feature's own
                   stage-status.md headings (no task ranges, closure from the mark)
    stage_items  : "create" plans a work item for every unlinked stage; "link-only"
                   creates none and reports the unlinked ones as `unmapped` (FR-016)

    Actions come out in execution order: epic, stages, tasks. An item whose parent is
    created by this same plan carries `parent_ref`, and the reconciler fills in the
    parent's id once it exists, so one push parents everything (FR-011).
    """
    if stage_items not in STAGE_ITEMS:
        raise ConfigError(
            f"stage_items must be one of {', '.join(STAGE_ITEMS)}; got {stage_items!r}")
    if stage_view is None:
        stage_view = StageView(stages=list(feature.stages),
                               reason="stage view not loaded; stage-status.md headings only")
    actions = []
    conflicts = []
    unmapped = []
    schema_cache = maptable.schema_cache

    # 1. Epic for the feature
    epic_ref = feature.epic_ref()
    epic_id = _plane_id(maptable, epic_ref)
    if epic_id is None:
        actions.append(Action(
            op="create_epic", local_ref=epic_ref, plane_type="epic",
            payload={"name": feature.slug}, reason="feature has no epic",
        ))

    # 2. One work item per stage, parented to the epic
    done = {t.tid: t.done for t in feature.tasks}
    task_stage = {}                     # tid -> stage ref, only when the view has ranges
    for stage in stage_view.stages:
        ref = feature.stage_ref(stage.sid)
        if stage_view.task_parents_mapped:
            for tid in stage.task_ids:
                task_stage.setdefault(tid, ref)
        canon = diff.stage_status(_stage_closed(stage, stage_view),
                                  any(done.get(tid) for tid in stage.task_ids))
        plane_id = _plane_id(maptable, ref)
        if plane_id is None:
            if stage_items == "link-only":
                unmapped.append(ref)
                continue
            payload = {"name": f"{feature.slug} · Stage {stage.sid} — {stage.title}"}
            payload.update(_status_payload(canon, schema_cache))
            _plan_create(actions, ref, payload, epic_ref, epic_id, "new stage")
            continue
        _plan_patch(actions, conflicts, maptable, remote_index, ref, plane_id,
                    diff.stage_diff(canon, remote_index.get(plane_id) or {}, schema_cache),
                    epic_ref, epic_id)

    # 3. Work items for tasks, parented to their stage's item (else the epic)
    for task in feature.tasks:
        ref = feature.task_ref(task.tid)
        parent_ref = task_stage.get(task.tid)
        if parent_ref in unmapped:
            parent_ref = None           # link-only and not linked: no stage item to hang on
        parent_ref = parent_ref or epic_ref
        parent_id = _plane_id(maptable, parent_ref)
        plane_id = _plane_id(maptable, ref)
        if plane_id is None:
            _plan_create(actions, ref,
                         diff.work_item_create_payload(task, schema_cache),
                         parent_ref, parent_id, "new task")
            continue
        _plan_patch(actions, conflicts, maptable, remote_index, ref, plane_id,
                    diff.work_item_diff(task, remote_index.get(plane_id) or {}, schema_cache),
                    parent_ref, parent_id)

    # 4. remote-only items (mapped ids we know vs everything pulled) -> report
    known = {l.get("plane_id") for l in maptable.links()}
    remote_only = [rid for rid in remote_index if rid not in known]

    report = {
        "epic_exists": epic_id is not None,
        "task_count": len(feature.tasks),
        "stage_count": len(stage_view.stages),
        "stage_items": stage_items,
        "stage_source": stage_view.stage_source,
        "closure_source": stage_view.closure_source,
        "task_parents_mapped": stage_view.task_parents_mapped,
        "stage_view_reason": stage_view.reason,
        "unmapped": unmapped,
        "remote_only": remote_only,
    }
    return actions, conflicts, report


def _plane_id(maptable, ref):
    link = maptable.get(ref)
    return (link or {}).get("plane_id") or None


def _stage_closed(stage, view):
    """Closed means Verifying: a `verified` closure, or the ✅ when that is all there is.

    A ✅ the evidence calls `claimed` stays open -- the mark is not the proof.
    """
    if view.closure_source == "evidence":
        return stage.closure == "verified"
    return stage.closed


def _status_payload(canon, schema_cache):
    state_id, label_id = diff.resolve_status(canon, schema_cache)
    out = {}
    if state_id:
        out["state"] = state_id
    if label_id:
        out["labels"] = [label_id]
    return out


def _plan_create(actions, ref, payload, parent_ref, parent_id, reason):
    if parent_id:
        payload["parent"] = parent_id           # GATED: confirm parent vs relation
    actions.append(Action(
        op="create_work_item", local_ref=ref, plane_type="work_item", payload=payload,
        parent_ref=None if parent_id else parent_ref, reason=reason))


def _plan_patch(actions, conflicts, maptable, remote_index, ref, plane_id, drift,
                parent_ref, parent_id):
    """Patch a linked item's drift, including its parent once Plane reports one."""
    remote = remote_index.get(plane_id)
    if remote is None:
        conflicts.append(Conflict(
            local_ref=ref, plane_id=plane_id,
            detail="mapped work item missing remotely (deleted in Plane?)"))
        return
    patch, reason = drift
    reasons = [reason] if reason else []
    deferred_parent = None
    if "parent" in remote:
        if parent_id is None:
            deferred_parent = parent_ref        # the parent is created by this plan
            reasons.append("parent")
        elif _id(remote["parent"]) != parent_id:
            patch["parent"] = parent_id
            reasons.append("parent")
    if not reasons:
        return
    reason = ",".join(reasons)
    link = maptable.get(ref)
    # remote-drift detection: etag changed since we last synced
    if _remote_changed(link, remote):
        conflicts.append(Conflict(
            local_ref=ref, plane_id=plane_id,
            detail=f"both changed (remote updated_at moved); fields={reason}"))
    actions.append(Action(
        op="patch_work_item", local_ref=ref, plane_type="work_item",
        plane_id=plane_id, payload=patch, parent_ref=deferred_parent, reason=reason))


def _id(value):
    return value.get("id") if isinstance(value, dict) else value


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
