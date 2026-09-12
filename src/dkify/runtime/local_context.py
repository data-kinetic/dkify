"""Explicit fleet-wrapper identity for a local child process. [NOLOG]

The environment carries only a lookup key. Identity comes from the wrapper's
acknowledged registration in this checkout's SQLite store, never arbitrary JSON.
"""
from contextlib import contextmanager
import os
from uuid import uuid4

from dkify import auth
from dkify.fleet_session import FleetSessionError, _remember, _uuid
from dkify.pipeline import gitops
from dkify.store.db import open_store
from dkify.telemetry import consent

ENV_KEY = "DK_FLEET_EXECUTION_CONTEXT"


@contextmanager
def child_environment(session):
    key = "execution:" + str(uuid4())
    value = {
        "schema": "dk.local-execution-context.v1",
        "repository_id": _uuid(session.repository_id),
        "workspace_id": _uuid(session.workspace_id),
        "agent_session_id": _uuid(session.session_id),
        "agent": session.agent, "profile": session.profile,
        "org_id": session.org_id, "api_base": session.api_base,
        "root": str(session.root.resolve()),
    }
    _remember(session.root, key, value)
    try:
        yield {**os.environ, ENV_KEY: key}
    finally:
        with open_store(session.root) as connection:
            connection.execute("DELETE FROM fleet_client_state WHERE id=?", (key,))


def read_context(root, agent):
    key = os.environ.get(ENV_KEY)
    if key is None:
        return None
    if not key.startswith("execution:"):
        raise FleetSessionError("Invalid managed execution context")
    _uuid(key.removeprefix("execution:"))
    value = _remember(root, key)
    if (not isinstance(value, dict) or value.get("schema") != "dk.local-execution-context.v1"
            or value.get("root") != str(root.resolve()) or value.get("agent") != agent):
        raise FleetSessionError("Managed execution context does not match this checkout and agent")
    identities = {name: _uuid(value.get(name)) for name in ("repository_id", "workspace_id", "agent_session_id")}
    block = consent.telemetry_config(root)
    if block.get("enabled"):
        if block.get("org_id") != value["org_id"] or str(block.get("profile") or "default") != value["profile"]:
            raise FleetSessionError("Managed execution and telemetry profile/organization do not match")
        events = block.get("events") or {}
        if events.get("enabled") and auth.normalize_api_base(events.get("endpoint", "")) != value["api_base"]:
            raise FleetSessionError("Managed execution and Carbon telemetry origin do not match")
    return {**identities, "source_revision": gitops.head_sha(root)}


def reserve_attempt(root, repository_id, feature, task_id):
    """Reserve a checkout-local ordinal; unique run IDs identify attempts across clones.

    A reserved number may be skipped if dispatch fails. Never renumber historical
    evidence, and serialize sibling reservations before either invocation writes a run.
    """
    import json
    from dkify.run_sync import content_hash
    key = "attempt:" + content_hash([repository_id, feature, task_id])
    with open_store(root) as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("CREATE TABLE IF NOT EXISTS fleet_client_state (id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        previous = connection.execute("SELECT payload FROM fleet_client_state WHERE id=?", (key,)).fetchone()
        maximum = json.loads(previous[0]) if previous else 0
        for row in connection.execute("SELECT payload FROM runs WHERE feature=? AND task_id=? AND kind='task'", (feature, task_id)):
            record = json.loads(row[0])
            number = record.get("attempt", 1)
            if record.get("repository_id") == repository_id and type(number) is int and number > maximum:
                maximum = number
        number = maximum + 1
        connection.execute("INSERT OR REPLACE INTO fleet_client_state VALUES(?,?)", (key, json.dumps(number)))
        return number
