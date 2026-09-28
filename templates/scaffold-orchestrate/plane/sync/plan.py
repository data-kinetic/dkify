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
TASK_ITEMS = ("create", "none")


def build_plan(feature, remote_index, maptable, *, stage_view=None, stage_items="create",
               task_items="create", completed=None, cancelled=None):
    """Return (actions, conflicts, report).

    feature      : local.artifacts.Feature
    remote_index : dict plane_id -> remote work-item dict (already pulled)
    maptable     : local.maptable.MapTable
    stage_view   : local.artifacts.StageView; None means the feature's own
                   stage-status.md headings (no task ranges, closure from the mark)
    stage_items  : "create" plans a work item for every unlinked stage; "link-only"
                   creates none and reports the unlinked ones as `unmapped` (FR-016).
                   Under "link-only" an unlinked epic is not created either: stage
                   items are parented to the epic, so creating one would move every
                   hand-seeded stage item under a duplicate. `report.unmapped_remedy`
                   names the `plane-cli link` to run for each unmapped ref
    task_items   : "create" gives every task its own work item under its stage;
                   "none" plans no task items at all -- tasks stay in tasks.md, and a
                   stage item carries their progress through its status (a ticked task
                   makes its stage `doing`)
    completed    : ids of the project's completed-group states, as the Done guard
                   resolves them (`PlaneClient.completed_states()`); the schema cache's
                   `completed_ids` are added. An item already in one is the validator's:
                   no status patch is planned for it, and `report.done_left_alone` says so
    cancelled    : the same for the cancelled-group states (`client.cancelled_states()`
                   plus the cache's `cancelled_ids`), reported in
                   `report.cancelled_left_alone`

    Several stages may be linked to one item. It gets one patch, with the status
    `diff.shared_stage_status` derives from all of them, and is never renamed.

    Actions come out in execution order: epic, stages, tasks. An item whose parent is
    created by this same plan carries `parent_ref`, and the reconciler fills in the
    parent's id once it exists, so one push parents everything (FR-011).
    """
    if stage_items not in STAGE_ITEMS:
        raise ConfigError(
            f"stage_items must be one of {', '.join(STAGE_ITEMS)}; got {stage_items!r}")
    if task_items not in TASK_ITEMS:
        raise ConfigError(
            f"task_items must be one of {', '.join(TASK_ITEMS)}; got {task_items!r}")
    if stage_view is None:
        stage_view = StageView(stages=list(feature.stages),
                               reason="stage view not loaded; stage-status.md headings only")
    actions = []
    conflicts = []
    unmapped = []
    left_alone = []
    schema_cache = maptable.schema_cache
    completed = set(completed or ()) | set(schema_cache.get("completed_ids") or ())
    cancelled = set(cancelled or ()) | set(schema_cache.get("cancelled_ids") or ())

    # 1. Epic for the feature
    epic_ref = feature.epic_ref()
    epic_id = _plane_id(maptable, epic_ref)
    if epic_id is None and stage_items == "link-only":
        unmapped.append(epic_ref)
        epic_ref = None                 # no epic to parent anything to
    elif epic_id is None:
        actions.append(Action(
            op="create_epic", local_ref=feature.epic_ref(), plane_type="epic",
            payload={"name": feature.slug}, reason="feature has no epic",
        ))

    # 2. One work item per stage, parented to the epic. Linked stages are grouped by
    #    item first, so an item several stages share is planned once.
    done = {t.tid: t.done for t in feature.tasks}
    task_stage = {}                     # tid -> stage ref, only when the view has ranges
    canon_of = {}
    sharing = {}                        # plane_id -> the stage refs linked to it
    for stage in stage_view.stages:
        ref = feature.stage_ref(stage.sid)
        if stage_view.task_parents_mapped:
            for tid in stage.task_ids:
                task_stage.setdefault(tid, ref)
        canon_of[ref] = diff.stage_status(_stage_closed(stage, stage_view),
                                          any(done.get(tid) for tid in stage.task_ids))
        plane_id = _plane_id(maptable, ref)
        if plane_id is not None:
            sharing.setdefault(plane_id, []).append(ref)

    for stage in stage_view.stages:
        ref = feature.stage_ref(stage.sid)
        plane_id = _plane_id(maptable, ref)
        if plane_id is None:
            if stage_items == "link-only":
                unmapped.append(ref)
                continue
            payload = {"name": f"{feature.slug} · Stage {stage.sid} — {stage.title}"}
            payload.update(_status_payload(canon_of[ref], schema_cache))
            _plan_create(actions, ref, payload, epic_ref, epic_id, "new stage")
            continue
        refs = sharing[plane_id]
        if ref != refs[0]:
            continue                    # planned with the first stage that shares it
        canon = diff.shared_stage_status(canon_of[r] for r in refs)
        _plan_patch(actions, conflicts, left_alone, maptable, remote_index, ref, plane_id,
                    diff.stage_diff(canon, remote_index.get(plane_id) or {}, schema_cache,
                                    completed, cancelled),
                    epic_ref, epic_id)

    # 3. Work items for tasks, parented to their stage's item (else the epic)
    for task in feature.tasks if task_items == "create" else ():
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
        _plan_patch(actions, conflicts, left_alone, maptable, remote_index, ref, plane_id,
                    diff.work_item_diff(task, remote_index.get(plane_id) or {}, schema_cache,
                                        completed, cancelled),
                    parent_ref, parent_id)

    # 4. what link-only left unplanned, and the command that plans it
    remedy = [f"{ref} has no Plane item and stage_items is link-only, so push creates "
              f"none: run `plane-cli link {ref} <PROJECT>-<seq>`" for ref in unmapped]

    # 5. remote-only items (mapped ids we know vs everything pulled) -> report
    known = {l.get("plane_id") for l in maptable.links()}
    remote_only = [rid for rid in remote_index if rid not in known]

    report = {
        "epic_exists": epic_id is not None,
        "task_count": len(feature.tasks),
        "stage_count": len(stage_view.stages),
        "stage_items": stage_items,
        "task_items": task_items,
        "stage_source": stage_view.stage_source,
        "closure_source": stage_view.closure_source,
        "task_parents_mapped": stage_view.task_parents_mapped,
        "stage_view_reason": stage_view.reason,
        "unmapped": unmapped,
        "unmapped_remedy": remedy,
        "shared_stage_items": {pid: refs for pid, refs in sharing.items() if len(refs) > 1},
        "done_left_alone": [e for e in left_alone
                            if e["reason"] == diff.DONE_LEFT_ALONE],
        "cancelled_left_alone": [e for e in left_alone
                                 if e["reason"] == diff.CANCELLED_LEFT_ALONE],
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


def _plan_patch(actions, conflicts, left_alone, maptable, remote_index, ref, plane_id,
                drift, parent_ref, parent_id):
    """Patch a linked item's drift, including its parent once Plane reports one.

    A drift that says the item is already Done (`skip`) lands in `left_alone`: its
    status is the validator's, so only a rename or a re-parent may still be planned.
    """
    remote = remote_index.get(plane_id)
    if remote is None:
        conflicts.append(Conflict(
            local_ref=ref, plane_id=plane_id,
            detail="mapped work item missing remotely (deleted in Plane?)"))
        return
    patch, reason, skip = drift
    if skip:
        left_alone.append({"local_ref": ref, "plane_id": plane_id, "reason": skip})
    reasons = [reason] if reason else []
    deferred_parent = None
    if "parent" in remote and (parent_id or parent_ref):  # neither: no parent to set
        if parent_id is None:
            deferred_parent = parent_ref        # the parent is created by this plan
            reasons.append("parent")
        elif diff._id(remote["parent"]) != parent_id:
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
