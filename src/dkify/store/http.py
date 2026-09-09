"""Localhost JSON API over the sqlite store. Bind 127.0.0.1 only.

`dkify store serve --tailscale` then runs `tailscale serve --bg <port>` (MagicDNS,
not Funnel). Remote payloads are redacted the same way as the ledger.
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from dkify.ledger.store import redact
from dkify.store.runs import error_rows, remaining_rows, scorecard_rows


def _json_bytes(payload: Any) -> bytes:
    return json.dumps(payload, default=str).encode("utf-8")


def make_handler(project_root: Path):
    root = Path(project_root)

    class StoreHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _send(self, code: int, payload: Any) -> None:
            body = _json_bytes(payload)
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path.rstrip("/") or "/"
            if path in ("/", "/health"):
                self._send(200, {"ok": True, "service": "dkify-store"})
                return
            if path == "/v1/remaining":
                rows = remaining_rows(root)
                self._send(200, {"remaining": rows})
                return
            if path == "/v1/errors":
                rows = [
                    {**r, "detail": redact(str(r.get("detail") or ""))}
                    for r in error_rows(root)
                ]
                self._send(200, {"errors": rows})
                return
            if path == "/v1/models/scorecard":
                self._send(200, {"scorecard": scorecard_rows(root)})
                return
            if path == "/v1/mesh/digest":
                from dkify.config import read_config
                from dkify.mesh import mesh_config, project_name
                from dkify.mesh.backends import MeshError, resolve_backend
                from dkify.mesh import mesh_root

                settings = mesh_config(root)
                try:
                    backend = resolve_backend(
                        read_config(root),
                        mesh_root=mesh_root(),
                        project=project_name(root) or "",
                        project_root=root,
                    )
                    digest = backend.digest(settings["tag"], project=project_name(root) or "")
                    self._send(200, {
                        "tag": digest.tag,
                        "projects": digest.projects,
                        "stale_projects": list(digest.stale_projects),
                        "open_handoffs": digest.open_handoffs,
                        "expired_handoffs": digest.expired_handoffs,
                        "handoffs_to_me": digest.handoffs_to_me,
                    })
                except MeshError as exc:
                    self._send(503, {"error": str(exc)})
                return
            if path == "/v1/status":
                from dkify.store.db import current_version, db_path, open_store

                path_db = db_path(root)
                with open_store(root) as con:
                    n_runs = con.execute("SELECT COUNT(*) AS n FROM runs").fetchone()["n"]
                    n_work = con.execute(
                        "SELECT COUNT(*) AS n FROM work_items WHERE tick = 0"
                    ).fetchone()["n"]
                    version = current_version(con)
                self._send(200, {
                    "db": str(path_db),
                    "schema_version": version,
                    "runs": n_runs,
                    "remaining": n_work,
                })
                return
            self._send(404, {"error": "not found"})

    return StoreHandler


def serve_forever(project_root: Path, *, port: int) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(project_root))
    return server
