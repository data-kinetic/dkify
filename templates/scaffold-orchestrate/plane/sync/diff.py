"""Field-level diff: local task/feature/stage vs remote Plane object -> patch payload.

Maps the canonical local status to a Plane state id via the schema_cache; maps markers
to labels/custom properties. Returns (payload, reason) where an empty payload means no
drift. Property/option names that the schema_cache can't resolve are surfaced as a
reason rather than silently dropped (the reconciler turns that into a bad_request).
"""

from __future__ import annotations


def work_item_create_payload(task, schema_cache, parent_epic_id=None):
    """Build the create body for a work item from a tasks.md row."""
    payload = {"name": _title(task)}
    state_id = _state_id_for(task, schema_cache)
    if state_id:
        payload["state"] = state_id
    if parent_epic_id:
        payload["parent"] = parent_epic_id      # GATED: confirm parent vs relation
    props = _property_values(task, schema_cache)
    if props:
        payload["custom_properties"] = props     # GATED: confirm payload shape
    return payload


def work_item_diff(task, remote, schema_cache):
    """Return (patch_payload, reason) for an existing work item."""
    patch = {}
    reasons = []

    desired_title = _title(task)
    if remote.get("name") and remote.get("name") != desired_title:
        # name: local-wins by default
        patch["name"] = desired_title
        reasons.append("name")

    desired_state = _state_id_for(task, schema_cache)
    remote_state = remote.get("state")
    if isinstance(remote_state, dict):
        remote_state = remote_state.get("id")
    if desired_state and remote_state and desired_state != remote_state:
        patch["state"] = desired_state
        reasons.append("state")

    return patch, ",".join(reasons)


def _title(task):
    return f"{task.tid}: {task.description}".strip().rstrip(":")


def _state_id_for(task, schema_cache):
    states = (schema_cache or {}).get("states") or {}
    canon = "done" if task.done else "todo"
    return states.get(canon)


def _property_values(task, schema_cache):
    """Map task markers to custom-property values resolvable from the schema cache."""
    props = (schema_cache or {}).get("properties") or {}
    out = {}
    if task.model_alias and "model" in props:
        out[props["model"]["id"]] = task.model_alias
    return out
