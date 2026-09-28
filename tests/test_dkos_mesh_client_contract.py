"""The pinned DK-OS mesh client contract: what dkify's HttpBackend actually sends. [NOLOG]

DK-OS (`apps/api/test/mesh/dkify-client.contract.test.ts`) pins
`fixtures/contracts/dkos-mesh-client/v1.json` instead of a rewriting adapter. This test
drives the REAL `HttpBackend` against a loopback server, records every request, and
fails when the recording differs from the committed fixture — so the client's wire cannot
drift without the fixture (and therefore DK-OS) seeing it.

Regenerate after an intended wire change:

    DKIFY_REGENERATE_CONTRACT_FIXTURES=1 .dk/.venv/bin/pytest tests/test_dkos_mesh_client_contract.py

The bearer token never reaches the fixture: it is recorded as `Bearer <REDACTED>`.
"""
from __future__ import annotations

import json
import os
import re
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest

from dkify.mesh.backends import MeshConflict, MeshForbidden, MeshUnsupported
from dkify.mesh.backends.http import HttpBackend
from dkify.mesh.records import MeshDecision, MeshHandoff, MeshProject, MeshStatus

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/contracts/dkos-mesh-client/v1.json"
REGENERATE = "DKIFY_REGENERATE_CONTRACT_FIXTURES"
TOKEN = "contract-bearer-not-a-secret"
SLUG = "acme"
HANDOFF = "3f2b8c1e-7a4d-4e5f-9b6a-0c1d2e3f4a5b"
UUID_KEY = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
SHA_KEY = r"sha256:[0-9a-f]{64}"

#: Recorded headers, in canonical case. Anything else the client sends fails the test —
#: a new header is a wire change too. Transport headers urllib adds itself are ignored.
RECORDED = ("Accept", "Authorization", "Content-Type", "Idempotency-Key", "If-Match", "User-Agent", "X-DKOS-Org")
TRANSPORT = {"host", "accept-encoding", "connection", "content-length"}

AT = "2026-09-27T12:00:00.000Z"
PROJECT = {"name": "dkify", "tag": "dk", "repositoryId": None, "repoRemote": "git@github.com:data-kinetic/dkify.git",
           "repoPath": "/work/dkify", "agents": ["claude"], "enrolledAt": AT, "lastSeenAt": AT}
STATUS = {"project": "dkify", "tag": "dk", "branch": "main", "activeSpec": "372-dkos", "stage": "implement",
          "activity": "implement", "blockingOn": [], "blockedByUs": ["carbon"], "notes": "moving to /v1",
          "updatedAt": AT, "updatedBy": "user_1", "revision": 1}
HANDOFF_OPEN = {"id": HANDOFF, "tag": "dk", "fromProject": "dkify", "toProject": "dk-os", "topic": "pin the client",
                "body": "fixture v1 is ready", "state": "open", "openedAt": AT, "openedBy": "user_1",
                "closedAt": None, "closedBy": None, "closeReason": None, "responses": [], "revision": 1,
                "sourceId": None}
RESPONDED = {**HANDOFF_OPEN, "responses": [{"at": AT, "author": "user_2", "message": "pinned", "sourceId": None}],
             "revision": 2}
CLOSED = {**RESPONDED, "state": "closed", "closedAt": AT, "closedBy": "user_1", "closeReason": "done", "revision": 3}
DECISION = {"slug": "2026-09-27-dk-os-supersedes-carbon", "title": "DK-OS supersedes Carbon",
            "decidedOn": "2026-09-27", "tag": "dk", "projects": ["dkify", "dk-os"], "status": "accepted",
            "body": "owner ruling", "supersededBy": None, "createdAt": AT, "createdBy": "user_1"}
DIGEST = {"tag": "dk", "projects": 2, "staleProjects": [], "openHandoffs": 1, "expiredHandoffs": 0,
          "handoffsToMe": 1, "recentDecisions": [{"slug": DECISION["slug"], "title": DECISION["title"]}],
          "generatedAt": AT}


class _Recorder(BaseHTTPRequestHandler):
    replies: dict = {}
    seen: list = []

    def log_message(self, *args):
        pass

    def _serve(self):
        split = urlsplit(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        self.__class__.seen.append({"method": self.command, "path": split.path, "query": split.query,
                                    "headers": self.headers, "body": raw})
        status, body = self.__class__.replies[(self.command, split.path)]
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_GET = do_PUT = do_POST = do_DELETE = _serve


def _normalize(request: dict) -> dict:
    headers = request["headers"]
    names = {name.lower() for name in headers.keys()}
    unexpected = names - TRANSPORT - {name.lower() for name in RECORDED}
    assert not unexpected, f"unrecorded request header(s): {sorted(unexpected)}"
    recorded = {}
    for name in RECORDED:
        value = headers.get(name)
        if value is None:
            continue
        if name == "Authorization":
            assert value == f"Bearer {TOKEN}"
            value = "Bearer <REDACTED>"
        elif name == "Idempotency-Key":
            value = "<uuid>" if re.fullmatch(UUID_KEY, value) else "<sha256>" if re.fullmatch(SHA_KEY, value) else value
            assert value in ("<uuid>", "<sha256>"), "Idempotency-Key outside DK-OS's accepted forms"
        elif name == "User-Agent":
            assert re.fullmatch(r"dkify/\S+", value)
            value = "dkify/<version>"
        recorded[name] = value
    return {"method": request["method"], "path": request["path"],
            "query": dict(parse_qsl(request["query"], keep_blank_values=True)),
            "headers": recorded,
            "body": json.loads(request["body"]) if request["body"] else None}


def _script(backend: HttpBackend, sync_backend: HttpBackend):
    """(name, call, replies, run) — `run` returns how the client handled the response."""
    project = MeshProject(name="dkify", tag="dk", repo_remote=PROJECT["repoRemote"], repo_path="/work/dkify",
                          agents=("claude",))
    status = MeshStatus(project="dkify", tag="dk", branch="main", active_spec="372-dkos", stage="implement",
                        blocked_by_us=("carbon",), notes="moving to /v1")
    decision = MeshDecision(slug=DECISION["slug"], title=DECISION["title"], decided_on=date(2026, 9, 27), tag="dk",
                            projects=("dkify", "dk-os"), body="owner ruling")
    handoff = MeshHandoff(id="", frm="dkify", to="dk-os", topic="pin the client", tag="dk", body="fixture v1 is ready")
    p = "/v1/mesh/"

    def raises(error, call):
        try:
            call()
        except error as exc:
            return {"raises": type(exc).__name__, "kind": exc.kind,
                    **({"currentRevision": exc.current_revision} if isinstance(exc, MeshConflict) else {})}
        raise AssertionError(f"expected {error.__name__}")

    return [
        ("health", "backend.health()", {("GET", p + "projects"): (200, [PROJECT])},
         lambda: {"returns": backend.health()}),
        ("list projects", "backend.list_projects('dk')", {("GET", p + "projects"): (200, [PROJECT])},
         lambda: {"returns": [x.name for x in backend.list_projects("dk")]}),
        ("enroll project", "backend.enroll(project)", {("PUT", p + "projects/dkify"): (200, PROJECT)},
         lambda: {"returns": backend.enroll(project).name}),
        ("status never published", "backend.get_status('dkify', 'dk')",
         {("GET", p + "projects/dkify/status"): (404, {"error": "not_found"})},
         lambda: {"returns": backend.get_status("dkify", "dk")}),
        ("publish status", "backend.put_status(status)", {("PUT", p + "projects/dkify/status"): (200, STATUS)},
         lambda: {"returns": {"revision": backend.put_status(status).revision}}),
        ("publish status, stale revision", "backend.put_status(status, if_match=1)",
         {("PUT", p + "projects/dkify/status"): (409, {"error": "conflict", "reason": "stale_revision",
                                                        "currentRevision": 2})},
         lambda: raises(MeshConflict, lambda: backend.put_status(status, if_match=1))),
        ("read status", "backend.get_status('dkify', 'dk')",
         {("GET", p + "projects/dkify/status"): (200, {**STATUS, "revision": 2})},
         lambda: {"returns": {"revision": backend.get_status("dkify", "dk").revision}}),
        ("open handoff", "backend.open_handoff(handoff)", {("POST", p + "handoffs"): (201, HANDOFF_OPEN)},
         lambda: {"returns": {"id": backend.open_handoff(handoff).id}}),
        ("list open handoffs to a project", "backend.list_handoffs('dk', state='open', project='dk-os', role='to')",
         {("GET", p + "handoffs"): (200, [HANDOFF_OPEN])},
         lambda: {"returns": [h.id for h in backend.list_handoffs("dk", state="open", project="dk-os", role="to")]}),
        ("read handoff", "backend.get_handoff(id)", {("GET", p + f"handoffs/{HANDOFF}"): (200, HANDOFF_OPEN)},
         lambda: {"returns": {"state": backend.get_handoff(HANDOFF).state}}),
        ("respond to handoff", "backend.respond(id, author, 'pinned')",
         {("POST", p + f"handoffs/{HANDOFF}/responses"): (200, RESPONDED)},
         lambda: {"returns": {"responses": len(backend.respond(HANDOFF, "user_2", "pinned").responses)}}),
        ("close handoff", "backend.close_handoff(id, closer, 'done', if_match=2)",
         {("POST", p + f"handoffs/{HANDOFF}/close"): (200, CLOSED)},
         lambda: {"returns": {"state": backend.close_handoff(HANDOFF, "user_1", "done", if_match=2).state}}),
        ("record decision", "backend.create_decision(decision)",
         {("POST", p + "decisions"): (201, {"decision": DECISION, "created": True})},
         lambda: {"returns": {"created": backend.create_decision(decision)[1]}}),
        ("record decision again", "backend.create_decision(decision)",
         {("POST", p + "decisions"): (200, {"decision": DECISION, "created": False})},
         lambda: {"returns": {"created": backend.create_decision(decision)[1]}}),
        ("list decisions since", "backend.list_decisions('dk', since=date(2026, 9, 1))",
         {("GET", p + "decisions"): (200, [DECISION])},
         lambda: {"returns": [d.slug for d in backend.list_decisions("dk", since=date(2026, 9, 1))]}),
        ("digest", "backend.digest('dk', project='dkify')", {("GET", p + "digest"): (200, DIGEST)},
         lambda: {"returns": {"openHandoffs": backend.digest("dk", project="dkify").open_handoffs}}),
        ("credential rejected", "backend.list_projects('dk')",
         {("GET", p + "projects"): (401, {"error": "unauthorized"})},
         lambda: raises(MeshForbidden, lambda: sync_backend.list_projects("dk"))),
        ("scope or membership refused", "backend.list_projects('dk')",
         {("GET", p + "projects"): (403, {"error": "forbidden", "scope": "dkos:mesh:read"})},
         lambda: raises(MeshForbidden, lambda: sync_backend.list_projects("dk"))),
        ("write while DK-OS is down is queued", "backend.put_status(status)",
         {("PUT", p + "projects/dkify/status"): (503, {"error": "isolation_not_enforced"})},
         lambda: {"returns": {"queued": sync_backend.put_status(status) is status and sync_backend.pending()}}),
        ("queued write drains with its first key", "backend.sync()",
         {("PUT", p + "projects/dkify/status"): (200, STATUS)},
         lambda: {"returns": {"pushed": sync_backend.sync().pushed, "pending": sync_backend.pending()}}),
    ]


UNSUPPORTED = [
    ("DELETE /v1/mesh/projects/:name", lambda b: b.remove_project("dkify", "dk")),
    ("POST /v1/mesh/import", lambda b: b.import_record("project", {"tag": "dk", "sourceId": "dkify"})),
    ("GET /v1/mesh/projects/:name (import readback)", lambda b: b.read_import("project", {"sourceId": "dkify"}, "dk")),
    ("GET /v1/mesh/decisions/:id (import readback)", lambda b: b.read_import("decision", {"sourceId": "x"}, "dk")),
    ("GET|POST /v1/mesh/decisions/:id/reconciliation",
     lambda b: b._request("GET", "decisions/00000000-0000-4000-8000-000000000001/reconciliation")),
]


def _record(tmp_path) -> dict:
    _Recorder.replies, _Recorder.seen = {}, []
    server = HTTPServer(("127.0.0.1", 0), _Recorder)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def make(name):
        return HttpBackend(api_base=base, org_slug=SLUG, org_id="org_contract", token=TOKEN,
                           cache_dir=tmp_path / name / "cache", queue_dir=tmp_path / name / "queue")

    backend, sync_backend = make("main"), make("offline")
    interactions = []
    try:
        for name, call, replies, run in _script(backend, sync_backend):
            _Recorder.replies, before = replies, len(_Recorder.seen)
            handled = run()
            requests = [_normalize(r) for r in _Recorder.seen[before:]]
            assert requests, name
            interactions.append({
                "name": name, "call": call,
                "exchanges": [{"request": req, "response": {"status": replies[(req["method"], req["path"])][0],
                                                           "body": replies[(req["method"], req["path"])][1]}}
                              for req in requests],
                "handled": handled,
            })
        queued, drained = interactions[-2]["exchanges"][0], interactions[-1]["exchanges"][0]
        raw = [r["headers"].get("Idempotency-Key") for r in _Recorder.seen[-2:]]
        assert raw[0] == raw[1], "a drained write must replay the key it was first sent with"
        assert queued["request"]["body"] == drained["request"]["body"]
        unsupported = []
        for route, call in UNSUPPORTED:
            before = len(_Recorder.seen)
            with pytest.raises(MeshUnsupported, match="not available on this control plane"):
                call(backend)
            assert len(_Recorder.seen) == before, f"{route} reached the wire"
            unsupported.append(route)
    finally:
        server.shutdown()
        server.server_close()
    return {
        "schema": "dk.dkos-mesh-client.v1",
        "client": {"name": "dkify", "implementation": "dkify.mesh.backends.http.HttpBackend"},
        "wire": {
            "base": "{api_base}/v1/mesh",
            "orgHeader": "X-DKOS-Org",
            "org": SLUG,
            "contract": "data-kinetic/dk-os apps/api/openapi.json (#372)",
        },
        "redaction": {
            "Authorization": "Bearer <REDACTED> — the bearer token is never recorded [NOLOG]",
            "Idempotency-Key": "<uuid> or <sha256> — the form sent; the value is random per write",
            "User-Agent": "dkify/<version> — the client sends `dkify/` + its release",
        },
        "interactions": interactions,
        "notSent": unsupported,
    }


def test_the_client_wire_matches_the_pinned_fixture(tmp_path):
    recorded = _record(tmp_path)
    text = json.dumps(recorded, indent=2, sort_keys=False) + "\n"
    assert TOKEN not in text
    if os.environ.get(REGENERATE):
        FIXTURE.parent.mkdir(parents=True, exist_ok=True)
        FIXTURE.write_text(text)
    assert FIXTURE.is_file(), f"missing {FIXTURE}; regenerate with {REGENERATE}=1"
    pinned = json.loads(FIXTURE.read_text())
    assert recorded == pinned, (
        "dkify's DK-OS mesh wire drifted from fixtures/contracts/dkos-mesh-client/v1.json. If the "
        f"change is intended, regenerate with {REGENERATE}=1, bump the fixture version when "
        "DK-OS must change too, and tell DK-OS.")


def test_every_pinned_request_is_a_route_dk_os_defines_and_names_the_org_by_header():
    from dkify.mesh.backends.http import DKOS_ROUTES

    pinned = json.loads(FIXTURE.read_text())
    for interaction in pinned["interactions"]:
        for exchange in interaction["exchanges"]:
            request = exchange["request"]
            rest = request["path"].removeprefix("/v1/mesh/")
            assert rest != request["path"] and "/orgs/" not in request["path"]
            assert any(request["method"] == m and re.fullmatch(p, rest) for m, p in DKOS_ROUTES)
            assert request["headers"]["X-DKOS-Org"] == pinned["wire"]["org"]
            assert request["headers"]["Authorization"] == "Bearer <REDACTED>"
