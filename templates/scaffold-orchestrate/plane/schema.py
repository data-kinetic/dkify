"""Runtime work-item-type + custom-property + state reader.

Because work items are typed and carry custom properties whose names/allowed values
are runtime-defined (discovery docs 01/02), this runs FIRST on any push: it resolves
state ids for todo/doing/done, the work-item type schema, and custom-property option
ids, caching them into the link table's schema_cache. Writes resolve marker/property
names through this cache; an unknown property/option is a terminal bad_request, never
silently dropped.
"""

from __future__ import annotations

from .errors import ConfigError, NotFoundError

# canonical local status -> common Plane state-name candidates (case-insensitive)
STATE_CANDIDATES = {
    "todo": ["backlog", "todo", "to do", "unstarted", "open"],
    "doing": ["in progress", "started", "doing", "in-progress"],
    "done": ["done", "completed", "complete", "closed"],
}


def fetch_schema(client):
    """Return a schema_cache dict; raise ConfigError (fail-closed) on a gap that
    would make writes unsafe."""
    states = client.list_states()
    state_map = _map_states(states)

    # Work-item types and custom properties are optional features — not every
    # project/plan tier exposes them (the endpoints 404 when unavailable). Treat a
    # 404 as "feature absent" rather than failing the whole schema read.
    types = _optional(client.list_work_item_types, default=[])
    type_id = types[0]["id"] if types else None
    type_schema = _optional(
        lambda: client.get_work_item_type(type_id), default=None) if type_id else None

    props = _optional(client.list_custom_properties, default=[])
    prop_map = _map_properties(props)

    return {
        "states": state_map,
        "states_available": [s.get("name") for s in states],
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
    """Fail closed if the resolved schema cannot support a faithful sync."""
    states = schema_cache.get("states") or {}
    missing = [k for k in ("todo", "doing", "done") if not states.get(k)]
    if missing:
        raise ConfigError(
            "cannot map task status to Plane states: missing "
            f"{missing}. Available states: {schema_cache.get('states_available')}. "
            "Create the states in Plane or rely on the dk:review label fallback."
        )


def _map_states(states):
    by_name = {str(s.get("name", "")).strip().lower(): s.get("id") for s in states}
    resolved = {}
    for canon, candidates in STATE_CANDIDATES.items():
        for cand in candidates:
            if cand in by_name:
                resolved[canon] = by_name[cand]
                break
    return resolved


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
