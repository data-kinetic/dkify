"""Distinct checkout identities and managed process heartbeats. [NOLOG]"""
from __future__ import annotations

from contextlib import nullcontext
import json
import os
from pathlib import Path
import re
import sys
import threading
from urllib.parse import urlencode
from uuid import UUID, uuid4

from dkify import auth
from dkify.run_sync import content_hash
from dkify.store.db import open_store
from dkify.dkos import bound_request as _request_v1
from dkify.task_sync import _request

#: DK-OS names two of Carbon's fleet routes differently; the heartbeat path is the same.
_DKOS_FLEET_PATHS = {"workspaces/register": "workspaces", "agent-sessions/register": "agent-sessions"}


class FleetSessionError(RuntimeError):
    pass


def _uuid(value):
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise FleetSessionError("Fleet identity must be a UUID") from None


def _remember(root, identity, value=None):
    with open_store(root) as connection:
        connection.execute("CREATE TABLE IF NOT EXISTS fleet_client_state (id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        if value is not None:
            connection.execute("INSERT OR REPLACE INTO fleet_client_state VALUES(?,?)", (identity, json.dumps(value)))
        row = connection.execute("SELECT payload FROM fleet_client_state WHERE id=?", (identity,)).fetchone()
        return json.loads(row[0]) if row else None


def _workspace_key(root, binding):
    identity = "workspace:" + content_hash([str(Path(root).resolve()), *binding])
    # INSERT OR IGNORE prevents two local processes from assigning different identities.
    with open_store(root) as connection:
        connection.execute("CREATE TABLE IF NOT EXISTS fleet_client_state (id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        connection.execute("INSERT OR IGNORE INTO fleet_client_state VALUES(?,?)", (identity, json.dumps(str(uuid4()))))
        return json.loads(connection.execute("SELECT payload FROM fleet_client_state WHERE id=?", (identity,)).fetchone()[0])


def _policy(body):
    policy = body.get("heartbeat") or {}
    interval, stale = policy.get("intervalSeconds"), policy.get("staleAfterSeconds")
    if type(interval) is not int or type(stale) is not int or not 1 <= interval < stale <= 86400:
        raise FleetSessionError("Fleet receipt has no valid heartbeat policy")
    return interval, stale


class ManagedSession:
    def __init__(self, root, *, repository_id, agent, org_id, api_base=auth.DEFAULT_API_BASE,
                 profile="default", run_id=None, tags=("dk",), workspace_key=None, session_key=None,
                 workspace_id=None, session_id=None, on_error=None, org_slug=None):
        self.root, self.profile, self.org_id = Path(root), profile, org_id
        # A checkout enrolled with DK-OS (#372) carries its org slug and talks `/v1/fleet`
        # with `X-DKOS-Org`; receipts then name the org by that slug. Without one, this is
        # the Carbon org path, unchanged — a dispatched Carbon run still arrives that way.
        self.org_slug = org_slug
        self.receipt_org = org_slug or org_id
        self.api_base = auth.normalize_api_base(api_base)
        self.repository_id, self.agent, self.run_id = _uuid(repository_id), agent, run_id
        if not isinstance(agent, str) or not 1 <= len(agent.strip()) <= 100:
            raise FleetSessionError("Agent name must contain 1–100 characters")
        self.tags = list(dict.fromkeys(tags))
        if not 1 <= len(self.tags) <= 100 or any(not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,99}", tag) for tag in self.tags):
            raise FleetSessionError("Fleet tags are invalid")
        if bool(workspace_id) != bool(session_id):
            raise FleetSessionError("Existing workspace and session identities must be supplied together")
        self.workspace_id = _uuid(workspace_id) if workspace_id else None
        self.session_id = _uuid(session_id) if session_id else None
        self.workspace_key = workspace_key
        self.session_key = _uuid(session_key) if session_key else str(uuid4())
        self.interval_seconds, self.stale_after_seconds = 30, 120
        self.on_error = on_error or (lambda message: sys.stderr.write(f"fleet: {message}\n"))
        self._stop, self._lock = threading.Event(), threading.Lock()
        self._thread = None
        self._finished = False
        self._installation_lease = None

    def _call(self, path, body):
        if self.org_slug:
            status, response = _request_v1(self.profile, self.org_id, self.api_base, self.org_slug, "POST",
                                           "fleet/" + _DKOS_FLEET_PATHS.get(path, path), body=body)
        else:
            status, response = _request(self.profile, self.org_id, self.api_base, "POST", "fleet/" + path, body=body)
        if status not in (200, 201) or not isinstance(response, dict):
            raise FleetSessionError(f"Fleet request was not acknowledged (HTTP {status}); state remains unconfirmed")
        return response

    def register(self):
        binding = [self.profile, self.org_id, self.api_base, self.repository_id]
        self.workspace_key = _uuid(self.workspace_key) if self.workspace_key else _workspace_key(self.root, binding)
        record_id = "session:" + content_hash([*binding, self.session_key])
        from dkify.release_baseline import installed_identity
        installed = installed_identity()
        installed["dirty"] = bool(installed.get("dirty"))
        intended = {"installed": installed, "workspace_key": self.workspace_key, "session_key": self.session_key,
                    "agent": self.agent, "run_id": self.run_id, "tags": self.tags}
        previous = _remember(self.root, record_id)
        if previous and previous.get("request") != intended:
            raise FleetSessionError("Session key already identifies another local execution")
        _remember(self.root, record_id, {"request": intended, "state": "pending"})
        workspace = self._call("workspaces/register", {"workspace_key": self.workspace_key,
                                                      "repository_id": self.repository_id, "tags": self.tags})
        row = workspace.get("workspace") or {}
        if (workspace.get("schema") != "dk.workspace.receipt.v1" or row.get("orgId") != self.receipt_org
                or row.get("workspaceKey") != self.workspace_key or row.get("repositoryId") != self.repository_id):
            raise FleetSessionError("Workspace receipt does not match the requested checkout")
        self.workspace_id = _uuid(row.get("id"))
        self.interval_seconds, self.stale_after_seconds = _policy(workspace)
        payload = {"session_key": self.session_key, "workspace_id": self.workspace_id, "agent": self.agent, "installed": installed}
        if self.run_id:
            payload["run_id"] = self.run_id
        session = self._call("agent-sessions/register", payload)
        row = session.get("session") or {}
        if (session.get("schema") != "dk.session.receipt.v1" or row.get("orgId") != self.receipt_org
                or row.get("workspaceId") != self.workspace_id or row.get("sessionKey") != self.session_key
                or row.get("agent") != self.agent or row.get("runId") != self.run_id or row.get("state") != "running"):
            raise FleetSessionError("Session receipt does not match a running requested process")
        self.session_id = _uuid(row.get("id"))
        self.interval_seconds, self.stale_after_seconds = _policy(session)
        _remember(self.root, record_id, {"request": intended, "state": "registered",
                                       "workspace_id": self.workspace_id, "session_id": self.session_id})
        return self

    def heartbeat(self, state="running"):
        if state not in ("running", "completed", "failed", "cancelled"):
            raise FleetSessionError("Invalid heartbeat state")
        if not self.session_id:
            raise FleetSessionError("Register the session before sending a heartbeat")
        response = self._call(f"agent-sessions/{self.session_id}/heartbeat", {"state": state})
        row = response.get("session") or {}
        if (response.get("schema") != "dk.heartbeat.receipt.v1" or row.get("id") != self.session_id
                or row.get("orgId") != self.receipt_org or row.get("workspaceId") != self.workspace_id or row.get("state") != state
                or response.get("liveness") != ("active" if state == "running" else "terminal")):
            raise FleetSessionError("Heartbeat receipt does not match the requested session state")
        identity = "heartbeat:" + content_hash([self.profile, self.org_id, self.api_base, self.session_id])
        _remember(self.root, identity, {"state": state, "receipt": response})
        return response

    def _safe_heartbeat(self, state):
        with self._lock:
            try:
                self.heartbeat(state)
            except Exception:
                self.on_error("Heartbeat was not acknowledged; remote liveness may become stale")

    def _loop(self):
        while not self._stop.wait(self.interval_seconds):
            self._safe_heartbeat("running")

    def __enter__(self):
        from dkify.updater import installation_lock
        self._installation_lease = installation_lock(shared=True)
        self._installation_lease.__enter__()
        try:
            return self._start()
        except BaseException:
            self._installation_lease.__exit__(*sys.exc_info())
            self._installation_lease = None
            raise

    def _start(self):
        if not self.session_id:
            self.register()
        self._safe_heartbeat("running")
        self._thread = threading.Thread(target=self._loop, name="dkify-fleet-heartbeat", daemon=True)
        self._thread.start()
        return self

    def finish(self, state="completed"):
        if state not in ("completed", "failed", "cancelled"):
            raise FleetSessionError("A finished session requires a terminal state")
        if self._finished:
            return
        self._finished = True
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=11)
        self._safe_heartbeat(state)
        if self._installation_lease is not None:
            self._installation_lease.__exit__(None, None, None)
            self._installation_lease = None

    def __exit__(self, typ, value, traceback):
        self.finish("cancelled" if typ and issubclass(typ, KeyboardInterrupt) else "failed" if typ else "completed")


def managed_session(root, **kwargs):
    return ManagedSession(root, **kwargs)


def session_for_request(root, request, on_error=None):
    """Heartbeat existing dispatched identities; a standalone worker stays offline-capable."""
    if not request.get("workspaceId") or not request.get("agentSessionId"):
        return nullcontext(None)
    profile = os.environ.get("DK_PROFILE", "default")
    try:
        credential = auth.active_credential(profile)
    except Exception:
        credential = None
    if credential is None or credential.org_id != request.get("orgId"):
        if on_error:
            on_error("No matching fleet credential; session liveness remains unconfirmed")
        return nullcontext(None)
    return managed_session(root, repository_id=request["repositoryId"], agent=request["agent"],
                           run_id=request["runId"], org_id=request["orgId"], api_base=credential.api_base,
                           profile=profile, workspace_id=request["workspaceId"], session_id=request["agentSessionId"],
                           on_error=on_error)


def snapshot(*, org_id, profile="default", api_base=auth.DEFAULT_API_BASE, tag=None, limit=50, offset=0):
    if not 1 <= limit <= 100 or offset < 0:
        raise FleetSessionError("Fleet page bounds are invalid")
    query = {"limit": limit, "offset": offset}
    if tag:
        query["tag"] = tag
    status, body = _request(profile, org_id, auth.normalize_api_base(api_base), "GET", "fleet?" + urlencode(query))
    if status != 200 or not isinstance(body, dict) or body.get("schema") != "dk.fleet.v1":
        raise FleetSessionError(f"Fleet snapshot was not available (HTTP {status})")
    return body
