"""Field-level diff: local task/feature/stage vs remote Plane object -> patch payload.

Maps the canonical local status to a Plane state id via the schema_cache: a ticked task
or a closed stage is `verifying`, never `done` (FR-013). A project with no Verifying state
keeps the item's state and gets the `dk:verifying` label instead. Maps markers to custom
properties. Returns (payload, reason) where an empty payload means no drift. Property/option names that the schema_cache can't resolve are surfaced as a
reason rather than silently dropped (the reconciler turns that into a bad_request).
"""

from __future__ import annotations


def work_item_create_payload(task, schema_cache, parent_epic_id=None):
    """Build the create body for a work item from a tasks.md row."""
    payload = {"name": _title(task)}
    state_id = _state_id_for(task, schema_cache)
    if state_id:
        payload["state"] = state_id
    label_id = _verifying_label_for(task, schema_cache)
    if label_id:
        payload["labels"] = [label_id]
    if parent_epic_id:
        payload["parent"] = parent_epic_id      # GATED: confirm parent vs relation
    props = _property_values(task, schema_cache)
    if props:
        payload["custom_properties"] = props     # GATED: confirm payload shape
    return payload


# Why a status patch was not planned for an item. Surfaced in the push report and the
# reconcile `--merged` result, so the operator sees it rather than a silent no-op.
DONE_LEFT_ALONE = "already Done (validator-owned); state left alone"
CANCELLED_LEFT_ALONE = "already Cancelled; state left alone"


def work_item_diff(task, remote, schema_cache, completed=(), cancelled=()):
    """Return (patch_payload, reason, skip) for an existing work item.

    `skip` is `DONE_LEFT_ALONE` when the item is already in a completed-group state; its
    status is then left alone (see `status_patch`), but a local rename still lands.
    """
    patch = {}
    reasons = []

    desired_title = _title(task)
    if remote.get("name") and remote.get("name") != desired_title:
        # name: local-wins by default
        patch["name"] = desired_title
        reasons.append("name")

    status, status_reasons, skip = status_patch(
        "verifying" if task.done else "todo", remote, schema_cache, completed=completed,
        cancelled=cancelled)
    patch.update(status)
    reasons.extend(status_reasons)

    return patch, ",".join(reasons), skip


def stage_diff(canon, remote, schema_cache, completed=(), cancelled=()):
    """Return (patch_payload, reason, skip) for a stage work item.

    Only status drifts: the name is written on create and a linked item keeps its own
    (a hand-seeded DKOSPLAT-61 is not renamed).
    """
    patch, reasons, skip = status_patch(canon, remote, schema_cache, completed=completed,
                                        cancelled=cancelled)
    return patch, ",".join(reasons), skip


def status_patch(canon, remote, schema_cache, *, completed=(), cancelled=(),
                 drop_labels=()):
    """The one place a remote item's status is reconciled: `(patch, reasons, skip)`.

    canon       : the canonical status to land in (`todo`, `doing`, `verifying`)
    remote      : the item as Plane returned it (`state` an id or `{id}`; `labels` ids
                  or `{id}`s)
    completed   : ids of the project's completed-group states (the Done guard's set)
    cancelled   : ids of the project's cancelled-group states
    drop_labels : label ids to remove while at it (`reconcile --merged` drops
                  `dk:in-flight`)

    An item already in a completed-group state belongs to the validator (DKOSPLAT-57):
    it returns no patch and `skip = DONE_LEFT_ALONE`. The Done guard only refuses writes
    TO Done; without this, the next push would move a validated item back to Verifying.
    Labels are left alone too, deliberately: every label dkify manages (`dk:verifying`,
    `dk:in-flight`) describes work in flight, and adding or dropping one on a closed item
    would either misstate it or be a write the validator did not ask for. An item the
    validator closed gets no status write from dkify at all.

    An item in a cancelled-group state is left alone the same way (`skip =
    CANCELLED_LEFT_ALONE`): a person took it out of the flow, and a push must not put it
    back. Writing TO a cancelled state is not guarded, unlike Done: dkify's own status
    mapping never resolves to one, and a hand-written manifest may cancel on purpose.

    Otherwise the patch carries the state `canon` resolves to, when it differs, and the
    whole label set when it changes: Plane replaces the label set on PATCH, so the
    labels the item already carries are kept, `drop_labels` removed, and `dk:verifying`
    added when the project has no Verifying state (FR-013).
    """
    remote_state = _id(remote.get("state"))
    if remote_state and remote_state in completed:
        return {}, [], DONE_LEFT_ALONE
    if remote_state and remote_state in cancelled:
        return {}, [], CANCELLED_LEFT_ALONE

    patch = {}
    reasons = []
    desired_state, label_id = resolve_status(canon, schema_cache)
    if desired_state and desired_state != remote_state:
        patch["state"] = desired_state
        reasons.append("state")

    labels = [_id(l) for l in remote.get("labels") or []]
    kept = [l for l in labels if l not in drop_labels]
    if label_id and label_id not in kept:
        kept.append(label_id)
    if kept != labels:
        patch["labels"] = kept
        reasons.append("labels")
    return patch, reasons, None


def _id(value):
    return value.get("id") if isinstance(value, dict) else value


def _title(task):
    return f"{task.tid}: {task.description}".strip().rstrip(":")


def _state_id_for(task, schema_cache):
    """The state a task maps to. Ticked is `verifying`; with no Verifying state it is
    `None`, and `_verifying_label_for` carries it instead."""
    return resolve_status("verifying" if task.done else "todo", schema_cache)[0]


def _verifying_label_for(task, schema_cache):
    """The `dk:verifying` label id when a ticked task has no Verifying state to land in."""
    return resolve_status("verifying" if task.done else "todo", schema_cache)[1]


def stage_status(closed, any_task_ticked):
    """The canonical status of a stage work item (data-model: stage item `state`).

    A closed stage is `verifying`, never `done`; a stage with a ticked task is `doing`.
    """
    if closed:
        return "verifying"
    return "doing" if any_task_ticked else "todo"


def shared_stage_status(canons):
    """The status of one item several stages were linked to (e.g. S2, S3 and S7 all
    tracked by DKOSPLAT-77).

    `verifying` only once every stage sharing it is; `todo` only while none has
    started; anything in between is `doing`. So the item never claims more than its
    least-finished stage, yet shows work in progress as soon as any stage has some. It
    is one status for the item, not one per stage, so a push never flip-flops it.
    """
    canons = set(canons)
    if canons == {"verifying"}:
        return "verifying"
    if canons <= {"todo"}:
        return "todo"
    return "doing"


def resolve_status(canon, schema_cache):
    """Map a canonical status to `(state_id, verifying_label_id)`.

    `verifying` with no Verifying state resolves to no state and the `dk:verifying`
    label (FR-013); every other combination carries no label.
    """
    cache = schema_cache or {}
    state_id = (cache.get("states") or {}).get(canon)
    if canon == "verifying" and not state_id:
        return None, cache.get("verifying_label_id")
    return state_id, None


def _property_values(task, schema_cache):
    """Map task markers to custom-property values resolvable from the schema cache."""
    props = (schema_cache or {}).get("properties") or {}
    out = {}
    if task.model_alias and "model" in props:
        out[props["model"]["id"]] = task.model_alias
    return out
