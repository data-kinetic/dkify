"""Runtime work-item-type + custom-property + state reader.

Because work items are typed and carry custom properties whose names/allowed values
are runtime-defined (discovery docs 01/02), this runs FIRST on any push: it resolves
state ids for todo/doing/verifying (and `completed_ids`, every state in the completed
group, which the Done guard refuses), the `dk:verifying` label id for a project with no
Verifying state, the work-item type schema, and custom-property option ids, caching them
into the link table's schema_cache. Writes resolve marker/property
names through this cache; an unknown property/option is a terminal bad_request, never
silently dropped.
"""

from __future__ import annotations

from .errors import ConfigError, NotFoundError

# canonical local status -> common Plane state-name candidates (case-insensitive)
STATE_CANDIDATES = {
    "todo": ["backlog", "todo", "to do", "unstarted", "open"],
    "doing": ["in progress", "started", "doing", "in-progress"],
    # A ticked task or a closed stage lands here (R4, FR-013). Only the validator
    # (DKOSPLAT-57) moves work to Done.
    "verifying": ["verifying", "in verification", "validating"],
    # Not a write target: the name fallback `completed_state_ids` uses to find the states
    # the Done guard refuses when the project's states carry no group.
    "done": ["done", "completed", "complete", "closed"],
}

# Not a write target either: the name fallback `cancelled_state_ids` uses. A cancelled
# item was taken out of the flow by a person, and push leaves it there.
CANCELLED_NAMES = ["cancelled", "canceled"]

# The fallback when the project has no Verifying state: the item keeps its state and
# carries this label instead (FR-013), mirroring `dk:review`.
VERIFYING_LABEL = "dk:verifying"


def fetch_schema(client):
    """Return a schema_cache dict; raise ConfigError (fail-closed) on a gap that
    would make writes unsafe."""
    states = client.list_states()
    state_map, completed = _map_states(states)

    # Work-item types and custom properties are optional features — not every
    # project/plan tier exposes them (the endpoints 404 when unavailable). Treat a
    # 404 as "feature absent" rather than failing the whole schema read.
    types = _optional(client.list_work_item_types, default=[])
    type_id = types[0]["id"] if types else None
    type_schema = _optional(
        lambda: client.get_work_item_type(type_id), default=None) if type_id else None

    props = _optional(client.list_custom_properties, default=[])
    prop_map = _map_properties(props)

    labels = _optional(client.list_labels, default=[])
    verifying_label = next((l.get("id") for l in labels
                            if str(l.get("name", "")).strip().lower() == VERIFYING_LABEL),
                           None)

    return {
        "states": state_map,
        "states_available": [s.get("name") for s in states],
        "completed_ids": completed,
        "cancelled_ids": list(cancelled_state_ids(states)),
        "verifying_label_id": verifying_label,
        "work_item_type_id": type_id,
        "work_item_type_name": (type_schema or {}).get("name") if type_schema else None,
        "custom_properties_available": bool(props),
        "properties": prop_map,
    }


def _optional(fn, *, default):
    """Run a read that may hit an unavailable (404) optional endpoint."""
    try:
        return fn()
    except NotFoundError:
        return default


def require_writable(schema_cache):
    """Fail closed if the resolved schema cannot support a faithful sync.

    Only `todo` and `doing` are required. Done is the validator's (DKOSPLAT-57), and a
    project with no Verifying state gets the `dk:verifying` label instead — but one of
    the two must exist, or a ticked task would have nowhere to go and would silently
    stay in Todo.
    """
    states = schema_cache.get("states") or {}
    missing = [k for k in ("todo", "doing") if not states.get(k)]
    if missing:
        raise ConfigError(
            "cannot map task status to Plane states: missing "
            f"{missing}. Available states: {schema_cache.get('states_available')}. "
            "Create the states in Plane, then re-run `plane-cli schema`."
        )
    if not states.get("verifying") and not schema_cache.get("verifying_label_id"):
        raise ConfigError(
            "cannot map a ticked task: the project has no Verifying state and no "
            f"'{VERIFYING_LABEL}' label. Available states: "
            f"{schema_cache.get('states_available')}. Create either in Plane, then "
            "re-run `plane-cli schema`."
        )


def _map_states(states):
    """Resolve the canonical states. Returns `(resolved, completed_ids)`, the second a
    list of the ids `completed_state_ids` finds."""
    by_name = {str(s.get("name", "")).strip().lower(): s.get("id") for s in states}
    resolved = {}
    for canon, candidates in STATE_CANDIDATES.items():
        for cand in candidates:
            if cand in by_name:
                resolved[canon] = by_name[cand]
                break
    return resolved, list(completed_state_ids(states))


def completed_state_ids(states):
    """Map the id of every state in Plane's `completed` group to its name.

    Resolved by `group` (R3, FR-014). A project where no state carries a group (an older
    Community build, A-001) falls back to the `done` name candidates. With groups
    present the name is ignored: a "Closed" state in the cancelled group is not Done.
    """
    return _group_state_ids(states, "completed", STATE_CANDIDATES["done"])


def cancelled_state_ids(states):
    """Map the id of every state in Plane's `cancelled` group to its name.

    Resolved like `completed_state_ids`: by group, else by the `CANCELLED_NAMES`.
    """
    return _group_state_ids(states, "cancelled", CANCELLED_NAMES)


def _group_state_ids(states, group, fallback_names):
    if any(s.get("group") for s in states):
        return {s.get("id"): s.get("name") for s in states
                if str(s.get("group")).strip().lower() == group}
    return {s.get("id"): s.get("name") for s in states
            if str(s.get("name", "")).strip().lower() in fallback_names}


def _map_properties(props):
    out = {}
    for p in props:
        name = p.get("display_name") or p.get("name")
        if not name:
            continue
        options = {}
        for opt in p.get("options", []) or []:
            label = opt.get("name") or opt.get("display_name")
            if label:
                options[str(label).strip().lower()] = opt.get("id")
        out[str(name).strip().lower()] = {
            "id": p.get("id"),
            "type": p.get("property_type") or p.get("type"),
            "options": options,
        }
    return out
