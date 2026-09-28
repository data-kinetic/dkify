"""A loopback DK-OS for `POST /v1/run-sync`, with the replay semantics of DK-OS T028. [NOLOG]

Used by `tests/test_operational_sync.py` and the recorded contract
(`tests/test_dkos_run_sync_contract.py`). It answers only what dkify's run sync sends:

- `GET /v1/session` confirms the slug in `X-DKOS-Org` (403 for an org it does not know).
- `POST /v1/run-sync` stores a `dk.run.sync.v2` envelope keyed by (principal,
  `mutation_id`). An identical re-send by the same principal returns the FIRST receipt
  with `replayed: true` and stores nothing; the same `mutation_id` with other bytes is
  409 `{"error": "conflict", "reason": "idempotency_key_reused"}`. A different principal
  re-sending it is a new write (DK-OS main c907dac, PR #30).
- A stored mutation that carries a `feature` section upserts that feature by slug when
  its `content_hash` differs from the one held, so `features[slug]` is the state DK-OS
  shows: it follows the last write stored, and a replay or a refusal changes nothing
  (FR-038). A state that returns to an earlier value converges only if it arrives as a
  new mutation.

It also checks what DK-OS checks: the bearer (401), the `dkos:runs:write` scope (403,
naming the scope), the org, a `dkify/` User-Agent on both routes, the Idempotency-Key
against the body, and `content_hash` against the RFC 8785 digest of `run` (400).

`outages` makes the next POSTs answer 503 without storing; `lost` makes them store and
then answer 503 — a receipt lost on the way back; `garbled` answers the next POSTs 200
with a receipt for some other mutation; `refused` answers the next POSTs 400 without
storing, as a DK-OS that disagrees with this client would. `scopes` is the bearer's
scope list.
"""
from __future__ import annotations

import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import rfc8785

TOKEN = "run-sync-bearer-not-a-secret"
SLUG = "acme"
CLERK_ORG = "org_contract"
WORKSPACE = "00000000-0000-4000-8000-00000000000a"


class DkosRunSync:
    def __init__(self, *, slug=SLUG, clerk_org=CLERK_ORG, token=TOKEN):
        self.slug, self.clerk_org, self.token = slug, clerk_org, token
        self.stored: dict[tuple[str, str], tuple[str, dict]] = {}
        self.seen: list[dict] = []
        self.features: dict[str, dict] = {}
        self.outages = 0
        self.lost = 0
        self.garbled = 0
        self.refused = 0
        self.session_status = 200
        self.scopes = ["dkos:runs:write"]
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _reply(self, status, body):
                stub.seen[-1]["response"] = {"status": status, "body": body}
                payload = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def _record(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                stub.seen.append({"method": self.command, "path": self.path, "headers": self.headers, "body": raw})
                return raw

            def do_GET(self):  # noqa: N802
                self._record()
                self._reply(*stub.session(self.path, self.headers))

            def do_POST(self):  # noqa: N802
                raw = self._record()
                self._reply(*stub.run_sync(self.path, self.headers, raw))

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
        self._thread.join(timeout=5)

    # ---- the two routes ----

    def _authorized(self, headers) -> bool:
        return headers.get("Authorization") == f"Bearer {self.token}"

    def session(self, path, headers):
        if path != "/v1/session":
            return 404, {"error": "not_found"}
        if not self._authorized(headers) or self.session_status == 401:
            return 401, {"error": "unauthorized"}
        if not str(headers.get("User-Agent", "")).startswith("dkify/"):
            return 400, {"error": "invalid_request", "detail": "User-Agent", "field": "User-Agent"}
        if self.session_status != 200:
            return self.session_status, {"error": "unavailable", "reason": "maintenance"}
        org = {"id": "00000000-0000-4000-8000-000000000001", "clerk_org_id": self.clerk_org,
               "slug": self.slug, "status": "active"}
        requested = headers.get("X-DKOS-Org")
        if requested and requested != self.slug:
            return 403, {"error": "forbidden"}
        return 200, {"principal": {"subject": "user_1", "kind": "oauth", "audience": "dkify"},
                     "memberships": [{"org": org, "role": "member"}],
                     "selected_org": org if requested else None, "scopes": list(self.scopes)}

    def run_sync(self, path, headers, raw):
        if path != "/v1/run-sync":
            return 404, {"error": "not_found"}
        if not self._authorized(headers):
            return 401, {"error": "unauthorized"}
        if headers.get("X-DKOS-Org") != self.slug:
            return 403, {"error": "forbidden"}
        if "dkos:runs:write" not in self.scopes:
            return 403, {"error": "forbidden", "scope": "dkos:runs:write"}
        if not str(headers.get("User-Agent", "")).startswith("dkify/"):
            return 400, {"error": "invalid_request", "detail": "User-Agent", "field": "User-Agent"}
        try:
            body = json.loads(raw)
        except ValueError:
            return 400, {"error": "invalid_request", "detail": "not JSON", "field": "body"}
        if body.get("schema") != "dk.run.sync.v2":
            return 400, {"error": "invalid_request", "detail": "schema", "field": "schema"}
        if headers.get("Idempotency-Key") != body.get("mutation_id"):
            return 400, {"error": "invalid_request", "detail": "Idempotency-Key", "field": "Idempotency-Key"}
        if body.get("content_hash") != "sha256:" + hashlib.sha256(rfc8785.dumps(body.get("run"))).hexdigest():
            return 400, {"error": "invalid_request", "detail": "content_hash is not the digest of run",
                         "field": "content_hash"}
        if self.refused:
            self.refused -= 1
            return 400, {"error": "invalid_request", "detail": "run.kind is not supported", "field": "run.kind"}
        if self.outages:
            self.outages -= 1
            return 503, {"error": "unavailable", "reason": "maintenance"}
        status, receipt = self.store(body, principal=headers.get("Authorization"))
        if self.lost:
            self.lost -= 1
            return 503, {"error": "unavailable", "reason": "maintenance"}
        if self.garbled and status == 200:
            self.garbled -= 1
            return 200, {**receipt, "mutation_id": "00000000-0000-4000-8000-0000000000ff"}
        return status, receipt

    def store(self, body, *, principal=None):
        """Apply one mutation as DK-OS T028 does. Also seeds the store directly."""
        principal = principal or f"Bearer {self.token}"
        digest = hashlib.sha256(rfc8785.dumps(body)).hexdigest()
        key = (principal, body["mutation_id"])
        if key in self.stored:
            first_digest, first = self.stored[key]
            if first_digest != digest:
                return 409, {"error": "conflict", "reason": "idempotency_key_reused"}
            return 200, {**first, "replayed": True}
        receipt = {"schema": "dk.run.receipt.v1", "mutation_id": body["mutation_id"],
                   "run_id": body["run"]["run_id"], "content_hash": body["content_hash"],
                   "id": WORKSPACE, "stored": True, "replayed": False}
        self.stored[key] = (digest, receipt)
        feature = body.get("feature")
        if feature and self.features.get(feature["slug"], {}).get("content_hash") != feature["content_hash"]:
            self.features[feature["slug"]] = feature
        return 200, receipt

    def feature_hash(self, slug):
        """The content hash of the feature state DK-OS shows for `slug`, or None."""
        return self.features.get(slug, {}).get("content_hash")

    def posts(self):
        return [r for r in self.seen if r["method"] == "POST"]
