"""The hosted mesh — `/v1/mesh/*` on DK-OS, the org selected by `X-DKOS-Org` (#372).

DK-OS superseded Carbon (`/orgs/:orgId/mesh/*`). The resource layout, bodies, revisions and
idempotency keys are unchanged; the base path is `/v1/mesh` and the org is the header, a
slug, never the Clerk org id. `fixtures/contracts/dkos-mesh-client/v1.json` pins the exact
requests this client sends, for DK-OS to test against.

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
import re
import hashlib
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import date, UTC, datetime
from pathlib import Path

from dkify import dkos
from dkify.mesh.backends.base import (
    MeshConflict,
    MeshForbidden,
    MeshNotFound,
    MeshReadOnly,
    MeshUnavailable,
    MeshUnsupported,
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
#: Where `sync` sets aside queued operations DK-OS cannot accept. Delete it to discard them.
UNSUPPORTED_REL = "unsupported"

#: Carbon's edge (and Clerk's) 401s Python's default `Python-urllib/…`
#: User-Agent as a banned client signature. curl with the same bearer gets 200.
USER_AGENT = dkos.USER_AGENT

#: Every `(method, path)` DK-OS defines under `/v1/mesh` (openapi.json). A call outside
#: it is refused here rather than sent: an unknown route is a 404, and a 404 reads as
#: "no such record" — or, for a write, queues forever.
DKOS_ROUTES = (
    ("GET", r"projects"),
    ("PUT", r"projects/[^/]+"),
    ("GET", r"projects/[^/]+/status"),
    ("PUT", r"projects/[^/]+/status"),
    ("POST", r"handoffs"),
    ("GET", r"handoffs"),
    ("GET", r"handoffs/[^/]+"),
    ("POST", r"handoffs/[^/]+/responses"),
    ("POST", r"handoffs/[^/]+/close"),
    ("POST", r"decisions"),
    ("GET", r"decisions"),
    ("GET", r"digest"),
)


class HttpBackend:
    kind = "http"

    def __init__(
        self,
        *,
        api_base: str,
        org_slug: str,
        token: str,
        org_id: str = "",
        writable: bool = True,
        cache_dir: Path | None = None,
        queue_dir: Path | None = None,
        offline: str = "queue",
        profile: str = "default",
    ):
        self.api_base = api_base.rstrip("/")
        if not dkos.valid_slug(org_slug):
            raise ValueError("the hosted mesh needs a DK-OS org slug — dkify mesh init --mode on-http")
        self.org_slug = org_slug
        self.org_id = org_id
        self.token = token
        self.writable = writable
        self.offline = offline
        self.profile = profile
        parsed = urllib.parse.urlsplit(self.api_base)
        if (parsed.username or parsed.password or parsed.query or parsed.fragment or
                parsed.scheme not in ("http", "https") or not parsed.hostname or
                (parsed.scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"))):
            raise ValueError("mesh API requires HTTPS or loopback HTTP with no URL credentials")
        # The slug is deliberately NOT in the binding. The binding names the queue and cache
        # namespace, and writes queued before #372 must still drain: same endpoint, same
        # credential org, now addressed by the slug that org resolves to.
        self.binding = {"api_base": self.api_base, "org_id": org_id, "profile": profile}
        namespace = hashlib.sha256(json.dumps(self.binding, sort_keys=True).encode()).hexdigest()[:24]
        home = Path.home()
        self.cache_dir = (Path(cache_dir) if cache_dir else home / CACHE_REL) / namespace
        self.queue_dir = (Path(queue_dir) if queue_dir else home / QUEUE_REL) / namespace
        self.legacy_queue_dir = Path(queue_dir) if queue_dir else home / QUEUE_REL / (org_id or "default")

    # ---------- transport ----------

    @staticmethod
    def _require_route(method: str, path: str) -> None:
        path = path.strip("/")
        if not any(method == m and re.fullmatch(p, path) for m, p in DKOS_ROUTES):
            raise MeshUnsupported(f"{method} /v1/mesh/{path.split('/', 1)[0]}…: not available on this "
                                  "control plane — DK-OS does not expose it", kind="unsupported")

    def _url(self, path: str, params: dict | None = None) -> str:
        url = dkos.url(self.api_base, f"mesh/{path.lstrip('/')}")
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
        if method != "GET" and not self.writable:
            raise MeshReadOnly("mesh is configured read-only")
        self._require_route(method, path)
        request = urllib.request.Request(self._url(path, params), method=method)
        request.add_header("User-Agent", USER_AGENT)
        request.add_unredirected_header("Authorization", f"Bearer {self.token}")
        request.add_header(dkos.ORG_HEADER, self.org_slug)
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
            # Echo only a constrained correlation ID, never the untrusted response body.
            request_id = exc.headers.get("X-Request-ID") if exc.headers else None
            if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", request_id):
                request_id = None
            diagnostic = {"status": exc.code, "request_id": request_id}
            if exc.code in (409, 412, 422):
                current = None
                try:
                    current = json.loads(exc.read(64_000)).get("currentRevision")
                except (ValueError, AttributeError, OSError):
                    pass
                raise MeshConflict(f"{method} {path}: HTTP {exc.code} — mutation conflicts with current evidence",
                                   current, kind="conflict", **diagnostic) from exc
            if exc.code == 401:
                raise MeshForbidden(f"{method} {path}: 401 — credential rejected; use dkify auth login",
                                    kind="authentication", **diagnostic) from exc
            if exc.code == 403:
                raise MeshForbidden(f"{method} {path}: 403 — authorization refused for this operation",
                                    kind="authorization", **diagnostic) from exc
            if exc.code == 404:
                raise MeshNotFound(f"{method} {path}: not found", kind="not_found", **diagnostic) from exc
            raise MeshUnavailable(f"{method} {path}: HTTP {exc.code}",
                                  kind="server_error" if exc.code >= 500 else "http_error", **diagnostic) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise MeshUnavailable(f"{self.api_base}: network request failed", kind="network") from exc
        except ValueError as exc:
            raise MeshUnavailable(f"{self.api_base}: response was not usable JSON", kind="invalid_response") from exc

    # ---------- cache and queue ----------

    def _cache_write(self, key: str, payload) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        from dkify.telemetry.outbox import _atomic_write
        _atomic_write(self.cache_dir / f"{self._cache_key(key)}.json", json.dumps(payload))

    def _cache_read(self, key: str):
        path = self.cache_dir / f"{self._cache_key(key)}.json"
        try:
            return json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            return None

    @staticmethod
    def _cache_key(key: str) -> str:
        return hashlib.sha256(key.encode()).hexdigest()

    @staticmethod
    def _query_key(path: str, params: dict) -> str:
        return path + ":" + json.dumps(params, sort_keys=True)

    def _enqueue(self, op: str, *, idempotency_key: str | None = None, **kwargs) -> str:
        """Persist the FIRST attempt's key and its destination before sending. [NOLOG]"""
        from dkify.telemetry.outbox import _atomic_write
        key = idempotency_key or str(uuid.uuid4())
        uuid.UUID(key)
        payload = {"op": op, "idempotency_key": key, "args": kwargs, "binding": self.binding}
        path = self.queue_dir / f"{key}.json"
        if path.exists() and json.loads(path.read_text()) != payload:
            raise MeshConflict("queued mesh mutation cannot change content")
        _atomic_write(path, json.dumps(payload, sort_keys=True))
        return key

    def _mutation(self, method: str, path: str, *, body: dict,
                  if_match: int | None = None, key: str | None = None):
        if not self.writable:
            raise MeshReadOnly("mesh is configured read-only")
        key = key or str(uuid.uuid4())
        if self.offline == "queue":
            self._enqueue("request", idempotency_key=key, method=method, path=path,
                          body=body, if_match=if_match)
        try:
            result = self._request(method, path, body=body, if_match=if_match,
                                   idempotency_key=key)
            if not isinstance(result, dict):
                raise MeshUnavailable("mesh write did not return a record")
        except MeshUnavailable:
            if self.offline != "queue":
                raise
            return None
        (self.queue_dir / f"{key}.json").unlink(missing_ok=True)
        return result

    def _list(self, path: str, params: dict) -> list[dict]:
        """Read every bounded page; never silently present a truncated migration."""
        result, offset, seen = [], 0, set()
        while True:
            page = self._request("GET", path, params={**params, "offset": offset, "limit": 500}) or []
            if isinstance(page, dict):
                rows = page.get("items")
                if not isinstance(rows, list):
                    raise MeshUnavailable("invalid mesh pagination response")
            else:
                rows = page
            if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                raise MeshUnavailable("invalid mesh list response")
            fingerprint = json.dumps(rows, sort_keys=True)
            if rows and fingerprint in seen:
                raise MeshUnavailable("mesh pagination made no progress")
            seen.add(fingerprint)
            result.extend(rows)
            if len(rows) < 500:
                return result
            offset += len(rows)

    def pending(self) -> int:
        return len(list(self.queue_dir.glob("*.json"))) + len(list(self.legacy_queue_dir.glob("*.json")))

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
            **({"repositoryId": project.repository_id} if project.repository_id else {}),
            "repoRemote": project.repo_remote,
            "repoPath": project.repo_path,
            "agents": list(project.agents),
        }
        data = self._mutation("PUT", f"projects/{urllib.parse.quote(project.name, safe='')}", body=body)
        if data is None:
            return project
        return MeshProject.from_dict({**(data or {}), "name": project.name, "tag": project.tag})

    def list_projects(self, tag: str = DEFAULT_TAG) -> list[MeshProject]:
        try:
            data = self._list("projects", {"tag": tag})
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
            "activity": status.activity,
            "stage": status.activity,
            "blockingOn": list(status.blocking_on),
            "blockedByUs": list(status.blocked_by_us),
            "notes": status.notes,
        }
        data = self._mutation("PUT", f"projects/{urllib.parse.quote(status.project, safe='')}/status",
                              body=body, if_match=if_match)
        if data is None:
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
        data = self._mutation("POST", "handoffs", body=body)
        if data is None:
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
        state = state.lower() if state else None
        role = role.lower() if role else None
        if state not in (None, "open", "closed") or role not in (None, "from", "to") or (role and not project):
            raise ValueError("Handoff state must be open or closed; role must be from or to with a project")
        params = {"tag": tag, "state": state, "project": project, "role": role}

        def checked(rows):
            if not isinstance(rows, list):
                raise MeshUnavailable("Handoff listing is not a collection", kind="invalid_response")
            result = []
            for row in rows:
                if not isinstance(row, dict):
                    raise MeshUnavailable("Handoff listing contains an invalid record", kind="invalid_response")
                # Missing state is tolerated by unfiltered old-client reads only.
                returned = str(row.get("state", "")).lower()
                handoff = MeshHandoff.from_dict(row)
                if ((state and returned != state) or row.get("tag", tag) != tag
                        or (project and role == "from" and handoff.frm != project)
                        or (project and role == "to" and handoff.to != project)
                        or (project and not role and project not in (handoff.frm, handoff.to))):
                    raise MeshUnavailable("Handoff response does not honor the requested filters", kind="filter_mismatch")
                result.append(handoff)
            return result

        key = self._query_key("handoffs", params)
        try:
            data = self._list("handoffs", params)
            result = checked(data)
            self._cache_write(key, data)
        except MeshUnavailable:
            data = self._cache_read(key)
            if data is None:
                raise
            result = checked(data)
        return result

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
        if not decision.title.strip():
            raise ValueError("Decision title must not be blank")
        body = {
            "tag": decision.tag,
            "title": decision.title,
            "slug": decision.slug,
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
        params = {"tag": tag, "since": since.isoformat() if since else None}
        key = self._query_key("decisions", params)
        try:
            data = self._list("decisions", params)
            self._cache_write(key, data)
        except MeshUnavailable:
            data = self._cache_read(key)
            if data is None:
                raise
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
            self._cache_write(self._query_key("digest", params), data)
            stale_read = None
        except MeshUnavailable as exc:
            data = self._cache_read(self._query_key("digest", params))
            if data is None:
                raise
            # Said out loud. A session brief that silently serves a week-old cache is
            # worse than one that says it could not reach the mesh.
            stale_read = f"served from cache — {exc}"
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
            source="cache" if stale_read else "api",
            generated_at=datetime.fromisoformat(data["generatedAt"].replace("Z", "+00:00")) if data.get("generatedAt") else None,
        )

    def import_record(self, kind: str, record: dict) -> dict:
        """Import historical identity/lifecycle with an explicit durable receipt."""
        from dkify.run_sync import content_hash
        from dkify.mesh.migration import valid_import_receipt
        if not self.writable:
            raise MeshReadOnly("mesh is configured read-only")
        self._require_route("POST", "import")  # before the queue: never persist what cannot land
        body = {"schema": "dk.mesh.import.v1", "kind": kind, "record": record,
                "contentHash": content_hash(record)}
        identity = json.dumps([self.binding, kind, record["tag"], record["sourceId"]], sort_keys=True)
        key = str(uuid.uuid5(uuid.NAMESPACE_URL, identity))
        self._enqueue("import", idempotency_key=key, body=body)
        try:
            receipt = self._request("POST", "import", body=body, idempotency_key=key)
            if not valid_import_receipt(receipt, body):
                raise MeshUnavailable("mesh import has no matching durable receipt")
        except MeshUnavailable:
            return {"state": "queued", "sourceId": record["sourceId"], "idempotency_key": key}
        (self.queue_dir / f"{key}.json").unlink(missing_ok=True)
        return {**receipt, "state": "replayed" if receipt["replayed"] else "delivered"}

    def read_import(self, kind: str, receipt: dict, tag: str) -> dict:
        identity = receipt["id"] if kind == "handoff" else receipt["sourceId"]
        if kind in ("project", "status"):
            path = "projects/" + urllib.parse.quote(identity, safe="")
            if kind == "status":
                path += "/status"
        else:
            path = ("handoffs/" if kind == "handoff" else "decisions/") + urllib.parse.quote(identity, safe="")
        data = self._request("GET", path, params={"tag": tag})
        if not isinstance(data, dict) or not isinstance(data.get("importedRecord"), dict):
            raise MeshUnavailable("mesh import readback is missing original evidence")
        return data["importedRecord"]

    # ---------- sync ----------

    def _set_aside(self, path: Path) -> Path:
        """Move a queued entry under UNSUPPORTED_REL without overwriting different evidence:
        an identical copy already there is the same entry; different bytes get `<key>.<n>`."""
        directory = self.queue_dir / UNSUPPORTED_REL
        directory.mkdir(parents=True, exist_ok=True)
        data, target, n = path.read_bytes(), directory / path.name, 1
        while target.exists():
            if target.read_bytes() == data:
                path.unlink()
                return target
            target = directory / f"{path.stem}.{n}{path.suffix}"
            n += 1
        path.replace(target)
        return target

    def sync(self) -> SyncReport:
        """Replay only entries bound to this exact destination; retain every failure."""
        import fcntl
        from dkify.mesh.migration import valid_import_receipt
        if not self.queue_dir.is_dir() and not self.legacy_queue_dir.is_dir():
            return SyncReport(message="nothing queued")
        self.queue_dir.mkdir(parents=True, exist_ok=True)
        if not self.writable:
            raise MeshReadOnly("mesh is configured read-only")
        drained, failed, set_aside = 0, 0, 0
        stuck: list[str] = []
        conflicts = [f"legacy-unbound:{path.name}" for path in self.legacy_queue_dir.glob("*.json")]
        with (self.queue_dir / "sync.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            for path in sorted(self.queue_dir.glob("*.json")):
                try:
                    item = json.loads(path.read_text())
                    if item.get("binding") != self.binding:
                        raise ValueError("destination differs or legacy entry is unbound")
                    op, args, key = item["op"], item["args"], item["idempotency_key"]
                    if op == "request":
                        result = self._request(args["method"], args["path"], body=args["body"],
                                               if_match=args.get("if_match"), idempotency_key=key)
                        if not isinstance(result, dict):
                            raise MeshUnavailable("mesh write returned no record")
                    elif op == "import":
                        result = self._request("POST", "import", body=args["body"], idempotency_key=key)
                        if not valid_import_receipt(result, args["body"]):
                            raise MeshUnavailable("mesh import has no matching durable receipt")
                    else:
                        raise ValueError("unsupported queued operation")
                except MeshUnsupported:
                    # Queued for Carbon (an `import` from `mesh migrate`); DK-OS has no such
                    # route, so it can never drain. Kept as evidence under UNSUPPORTED_REL,
                    # out of the pending count, and reported by the sync that moved it (#372).
                    # A move that fails leaves it pending, says why, and the drain goes on.
                    try:
                        self._set_aside(path)
                    except OSError as exc:
                        failed += 1
                        stuck.append(f"{path.name} ({exc.strerror or type(exc).__name__})")
                        continue
                    set_aside += 1
                    continue
                except (ValueError, KeyError, TypeError, OSError, MeshConflict, MeshForbidden):
                    conflicts.append(path.name)
                    continue
                except MeshUnavailable:
                    failed += 1
                    continue
                path.unlink()
                drained += 1
        message = f"{drained} queued write(s) sent, {failed + len(conflicts)} still pending"
        if set_aside:
            message += (f"; {set_aside} queued operation(s) DK-OS does not expose (mesh import) "
                        f"moved to {self.queue_dir / UNSUPPORTED_REL} — kept, never sent")
        if stuck:
            message += (f"; {len(stuck)} queued operation(s) DK-OS does not expose could not be set "
                        f"aside and stay pending: {', '.join(stuck)}")
        return SyncReport(pushed=drained > 0, conflicts=conflicts, message=message)
