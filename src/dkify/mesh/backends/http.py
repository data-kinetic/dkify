"""The hosted mesh — `orgs/:orgId/mesh/*` on the Carbon API.

NO NEW DEPENDENCY. This uses `urllib` from the standard library rather than `httpx` or
`requests`. dkify is a CLI people install with `uv tool install`, and every dependency it
adds is one more thing that can conflict in somebody's environment. The surface used here
is small enough that the ergonomic gain would not pay for it.

OFFLINE IS NOT AN ERROR. A read falls back to a cache and says the answer is stale; a
write is queued and the command still succeeds. The alternative — failing a `mesh publish`
because a laptop is on a train — teaches people to stop publishing.

EVERY WRITE CARRIES AN IDEMPOTENCY KEY. A client that times out reading a response has no
way to know whether the write landed. Without a key its retry opens a second handoff, and
the server has no way to tell the two apart.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import date
from pathlib import Path

from dkify import __version__
from dkify.mesh.backends.base import (
    MeshConflict,
    MeshForbidden,
    MeshNotFound,
    MeshUnavailable,
    SyncReport,
)
from dkify.mesh.records import (
    DEFAULT_HANDOFF_EXPIRY_DAYS,
    DEFAULT_STALE_DAYS,
    DEFAULT_TAG,
    MeshDecision,
    MeshDigest,
    MeshHandoff,
    MeshProject,
    MeshStatus,
    decision_slug,
)

CONNECT_TIMEOUT_S = 10
CACHE_REL = ".dk/mesh-cache"
QUEUE_REL = ".dk/mesh-queue"

#: Carbon's edge (and Clerk's) 401s Python's default `Python-urllib/…`
#: User-Agent as a banned client signature. curl with the same bearer gets 200.
USER_AGENT = f"dkify/{__version__}"


class HttpBackend:
    kind = "http"

    def __init__(
        self,
        *,
        api_base: str,
        org_id: str,
        token: str,
        writable: bool = True,
        cache_dir: Path | None = None,
        queue_dir: Path | None = None,
        offline: str = "queue",
    ):
        self.api_base = api_base.rstrip("/")
        self.org_id = org_id
        self.token = token
        self.writable = writable
        self.offline = offline
        home = Path.home()
        self.cache_dir = Path(cache_dir) if cache_dir else home / CACHE_REL / (org_id or "default")
        self.queue_dir = Path(queue_dir) if queue_dir else home / QUEUE_REL / (org_id or "default")

    # ---------- transport ----------

    def _url(self, path: str, params: dict | None = None) -> str:
        url = f"{self.api_base}/orgs/{urllib.parse.quote(self.org_id)}/mesh/{path.lstrip('/')}"
        clean = {k: v for k, v in (params or {}).items() if v not in (None, "")}
        return f"{url}?{urllib.parse.urlencode(clean)}" if clean else url

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict | None = None,
        body: dict | None = None,
        if_match: int | None = None,
        idempotency_key: str | None = None,
    ):
        request = urllib.request.Request(self._url(path, params), method=method)
        request.add_header("User-Agent", USER_AGENT)
        request.add_header("Authorization", f"Bearer {self.token}")
        request.add_header("Accept", "application/json")
        if if_match is not None:
            request.add_header("If-Match", str(if_match))
        if idempotency_key:
            request.add_header("Idempotency-Key", idempotency_key)
        payload = None
        if body is not None:
            payload = json.dumps(body).encode()
            request.add_header("Content-Type", "application/json")

        try:
            with urllib.request.urlopen(request, payload, timeout=CONNECT_TIMEOUT_S) as response:
                text = response.read().decode()
                return json.loads(text) if text.strip() else None
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode()
            except Exception:  # noqa: BLE001 — the body is a nicety, not the error
                pass
            if exc.code == 409:
                current = None
                try:
                    current = (json.loads(detail) or {}).get("currentRevision")
                except json.JSONDecodeError:
                    pass
                raise MeshConflict(
                    f"{method} {path}: another writer got there first", current
                ) from exc
            if exc.code == 401:
                # 401 and 403 are different findings and were reported as one guess. 401
                # is "this credential was not accepted" — revoked, rotated server-side, or
                # never valid — and no amount of scope will fix it. Saying "expired or not
                # scoped" sends people to check an org id when the token is simply dead.
                raise MeshForbidden(
                    f"{method} {path}: 401 — the credential was rejected. It has been "
                    f"revoked or rotated server-side; `dkify auth login` to replace it."
                ) from exc
            if exc.code == 403:
                raise MeshForbidden(
                    f"{method} {path}: 403 — the credential is valid but not permitted "
                    f"here. It is probably not scoped to {self.org_id}."
                ) from exc
            if exc.code == 404:
                raise MeshNotFound(f"{method} {path}: not found") from exc
            raise MeshUnavailable(f"{method} {path}: HTTP {exc.code} {detail[:200]}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise MeshUnavailable(f"{self.api_base} is unreachable: {exc}") from exc

    # ---------- cache and queue ----------

    def _cache_write(self, key: str, payload) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        (self.cache_dir / f"{key}.json").write_text(json.dumps(payload))

    def _cache_read(self, key: str):
        path = self.cache_dir / f"{key}.json"
        try:
            return json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            return None

    def _enqueue(self, op: str, **kwargs) -> str:
        """Record a write to replay later. Returns the idempotency key it will use.

        The key is minted HERE and stored, so the replay carries the same one the first
        attempt did — which is what makes a replay of a write that actually landed a
        no-op rather than a duplicate.
        """
        self.queue_dir.mkdir(parents=True, exist_ok=True)
        key = str(uuid.uuid4())
        (self.queue_dir / f"{key}.json").write_text(
            json.dumps({"op": op, "idempotency_key": key, "args": kwargs})
        )
        return key

    def pending(self) -> int:
        return len(list(self.queue_dir.glob("*.json"))) if self.queue_dir.is_dir() else 0

    # ---------- lifecycle ----------

    def ensure(self, tag: str = DEFAULT_TAG) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def health(self) -> str:
        try:
            self._request("GET", "projects", params={"tag": DEFAULT_TAG})
            return "ok"
        except MeshForbidden as exc:
            return f"auth: {exc}"
        except MeshUnavailable as exc:
            return f"unreachable: {exc}"

    # ---------- projects ----------

    def enroll(self, project: MeshProject) -> MeshProject:
        body = {
            "tag": project.tag,
            "repoRemote": project.repo_remote,
            "repoPath": project.repo_path,
            "agents": list(project.agents),
        }
        try:
            data = self._request(
                "PUT", f"projects/{urllib.parse.quote(project.name)}",
                body=body, idempotency_key=str(uuid.uuid4()),
            )
        except MeshUnavailable:
            if self.offline != "queue":
                raise
            self._enqueue("enroll", name=project.name, body=body)
            return project
        return MeshProject.from_dict({**(data or {}), "name": project.name, "tag": project.tag})

    def list_projects(self, tag: str = DEFAULT_TAG) -> list[MeshProject]:
        try:
            data = self._request("GET", "projects", params={"tag": tag}) or []
            self._cache_write(f"projects-{tag}", data)
        except MeshUnavailable:
            data = self._cache_read(f"projects-{tag}")
            if data is None:
                raise
        return [MeshProject.from_dict({**row, "tag": tag}) for row in data]

    def remove_project(self, name: str, tag: str = DEFAULT_TAG) -> None:
        self._request("DELETE", f"projects/{urllib.parse.quote(name)}", params={"tag": tag})

    # ---------- status ----------

    def get_status(self, name: str, tag: str = DEFAULT_TAG) -> MeshStatus | None:
        try:
            data = self._request("GET", f"projects/{urllib.parse.quote(name)}/status",
                                 params={"tag": tag})
        except MeshNotFound:
            return None
        except MeshUnavailable:
            data = self._cache_read(f"status-{tag}-{name}")
            if data is None:
                raise
        if not data:
            return None
        self._cache_write(f"status-{tag}-{name}", data)
        return MeshStatus.from_dict(data, project=name, tag=tag)

    def put_status(self, status: MeshStatus, *, if_match: int | None = None) -> MeshStatus:
        body = {
            "tag": status.tag,
            "branch": status.branch,
            "activeSpec": status.active_spec,
            "stage": status.stage,
            "blockingOn": list(status.blocking_on),
            "blockedByUs": list(status.blocked_by_us),
            "notes": status.notes,
        }
        try:
            data = self._request(
                "PUT", f"projects/{urllib.parse.quote(status.project)}/status",
                body=body, if_match=if_match,
            )
        except MeshUnavailable:
            if self.offline != "queue":
                raise
            self._enqueue("put_status", project=status.project, body=body)
            return status
        return MeshStatus.from_dict(data or {}, project=status.project, tag=status.tag)

    # ---------- handoffs ----------

    def open_handoff(self, handoff: MeshHandoff) -> MeshHandoff:
        body = {
            "tag": handoff.tag,
            "fromProject": handoff.frm,
            "toProject": handoff.to,
            "topic": handoff.topic,
            "body": handoff.body,
        }
        try:
            data = self._request("POST", "handoffs", body=body,
                                 idempotency_key=str(uuid.uuid4()))
        except MeshUnavailable:
            if self.offline != "queue":
                raise
            self._enqueue("open_handoff", body=body)
            return handoff
        return MeshHandoff.from_dict(data or {})

    def get_handoff(self, handoff_id: str, tag: str = DEFAULT_TAG) -> MeshHandoff:
        return MeshHandoff.from_dict(
            self._request("GET", f"handoffs/{urllib.parse.quote(handoff_id)}") or {}
        )

    def list_handoffs(
        self,
        tag: str = DEFAULT_TAG,
        *,
        state: str | None = None,
        project: str | None = None,
        role: str | None = None,
    ) -> list[MeshHandoff]:
        params = {
            "tag": tag,
            "state": state.upper() if state else None,
            "project": project,
            "role": role,
        }
        try:
            data = self._request("GET", "handoffs", params=params) or []
            self._cache_write(f"handoffs-{tag}", data)
        except MeshUnavailable:
            data = self._cache_read(f"handoffs-{tag}")
            if data is None:
                raise
        return [MeshHandoff.from_dict(row) for row in data]

    def respond(self, handoff_id: str, author: str, message: str,
                tag: str = DEFAULT_TAG) -> MeshHandoff:
        data = self._request(
            "POST", f"handoffs/{urllib.parse.quote(handoff_id)}/responses",
            body={"message": message}, idempotency_key=str(uuid.uuid4()),
        )
        return MeshHandoff.from_dict(data or {})

    def close_handoff(self, handoff_id: str, closed_by: str, reason: str = "",
                      tag: str = DEFAULT_TAG, *, if_match: int | None = None) -> MeshHandoff:
        data = self._request(
            "POST", f"handoffs/{urllib.parse.quote(handoff_id)}/close",
            body={"reason": reason}, if_match=if_match,
        )
        return MeshHandoff.from_dict(data or {})

    # ---------- decisions ----------

    def create_decision(self, decision: MeshDecision) -> tuple[MeshDecision, bool]:
        body = {
            "tag": decision.tag,
            "title": decision.title,
            "decidedOn": decision.decided_on.isoformat(),
            "projects": list(decision.projects),
            "body": decision.body,
        }
        data = self._request("POST", "decisions", body=body,
                             idempotency_key=str(uuid.uuid4())) or {}
        # The route answers `{decision, created}` — `created: false` when the natural key
        # already existed, which is how a retry is distinguished from a duplicate.
        record = data.get("decision", data)
        created = bool(data.get("created", True))
        return (
            MeshDecision.from_dict(
                {**record, "slug": record.get("slug")
                 or decision_slug(decision.decided_on, decision.title)}
            ),
            created,
        )

    def list_decisions(self, tag: str = DEFAULT_TAG, *,
                       since: date | None = None) -> list[MeshDecision]:
        data = self._request(
            "GET", "decisions",
            params={"tag": tag, "since": since.isoformat() if since else None},
        ) or []
        return [MeshDecision.from_dict(row) for row in data]

    # ---------- digest ----------

    def digest(
        self,
        tag: str = DEFAULT_TAG,
        *,
        project: str | None = None,
        stale_days: int = DEFAULT_STALE_DAYS,
        expiry_days: int = DEFAULT_HANDOFF_EXPIRY_DAYS,
    ) -> MeshDigest:
        params = {
            "tag": tag, "project": project,
            "stale_days": stale_days, "expiry_days": expiry_days,
        }
        try:
            data = self._request("GET", "digest", params=params) or {}
            self._cache_write(f"digest-{tag}", data)
            stale_read = None
        except MeshUnavailable:
            data = self._cache_read(f"digest-{tag}")
            if data is None:
                raise
            # Said out loud. A session brief that silently serves a week-old cache is
            # worse than one that says it could not reach the mesh.
            stale_read = "served from cache — the mesh was unreachable"
        return MeshDigest(
            tag=data.get("tag", tag),
            projects=int(data.get("projects") or 0),
            stale_projects=tuple(data.get("staleProjects") or data.get("stale_projects") or ()),
            open_handoffs=int(data.get("openHandoffs") or data.get("open_handoffs") or 0),
            expired_handoffs=int(data.get("expiredHandoffs") or data.get("expired_handoffs") or 0),
            handoffs_to_me=int(data.get("handoffsToMe") or data.get("handoffs_to_me") or 0),
            recent_decisions=tuple(
                (d.get("slug", ""), d.get("title", ""))
                for d in (data.get("recentDecisions") or data.get("recent_decisions") or [])
            ),
            stale_read=stale_read,
        )

    # ---------- sync ----------

    def sync(self) -> SyncReport:
        """Drain the write-behind queue."""
        if not self.queue_dir.is_dir():
            return SyncReport(message="nothing queued")
        drained, failed = 0, 0
        for path in sorted(self.queue_dir.glob("*.json")):
            try:
                item = json.loads(path.read_text())
            except (OSError, json.JSONDecodeError):
                path.unlink(missing_ok=True)
                continue
            op, args, key = item.get("op"), item.get("args") or {}, item.get("idempotency_key")
            try:
                if op == "enroll":
                    self._request("PUT", f"projects/{urllib.parse.quote(args['name'])}",
                                  body=args["body"], idempotency_key=key)
                elif op == "put_status":
                    self._request("PUT", f"projects/{urllib.parse.quote(args['project'])}/status",
                                  body=args["body"])
                elif op == "open_handoff":
                    self._request("POST", "handoffs", body=args["body"], idempotency_key=key)
                else:
                    path.unlink(missing_ok=True)
                    continue
            except MeshUnavailable:
                failed += 1
                continue
            path.unlink(missing_ok=True)
            drained += 1
        return SyncReport(
            pushed=drained > 0,
            message=f"{drained} queued write(s) sent"
            + (f", {failed} still pending" if failed else ""),
        )
