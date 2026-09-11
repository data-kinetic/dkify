"""Authenticated ARC worker with durable dispatch, event cursors, and cancellation. [NOLOG]"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import signal
import sqlite3
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from dkify.execution.contract import identity, validate

ALLOWED_CREDENTIALS = {
    "DK_EXECUTION_GITHUB_TOKEN",
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "AI_GATEWAY_API_KEY",
    "LITELLM_BASE_URL",
    "GOOSE_PROVIDER",
    "GOOSE_MODEL",
}


class ExecutionStore:
    def __init__(self, directory: Path):
        self.directory = directory.resolve()
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.directory / "executions.sqlite3"
        with self.connect() as conn:
            conn.executescript("""PRAGMA journal_mode=WAL;
              CREATE TABLE IF NOT EXISTS jobs (key TEXT PRIMARY KEY, digest TEXT NOT NULL,
                request TEXT NOT NULL, state TEXT NOT NULL, result TEXT);
              CREATE TABLE IF NOT EXISTS events (key TEXT NOT NULL, seq INTEGER NOT NULL,
                event TEXT NOT NULL, PRIMARY KEY(key, seq));""")
            # A crash must not replay paid execution. Retain evidence and require a new attempt.
            for key, serialized in conn.execute(
                "SELECT key, request FROM jobs WHERE state IN ('queued','running')"
            ):
                request = json.loads(serialized)
                result = self.failure(
                    request,
                    "interrupted",
                    "Worker restarted; checkout retained for reconciliation",
                )
                conn.execute(
                    "UPDATE jobs SET state='finished',result=? WHERE key=?",
                    (json.dumps(result), key),
                )
        self.processes: dict[str, subprocess.Popen] = {}
        self.lock = threading.Lock()

    def connect(self):
        return sqlite3.connect(self.path, timeout=30)

    @staticmethod
    def key(request: dict):
        return f"{request['internalRunId']}/{request['attempt']}"

    @staticmethod
    def failure(request: dict, outcome: str, message: str):
        return {
            "schema": "dk.execution.result.v1",
            **identity(request),
            "status": "aborted" if outcome == "cancelled" else "failed",
            "outcome": outcome,
            "artifacts": [],
            "tokensIn": None,
            "tokensOut": None,
            "costCents": None,
            "errorMessage": message,
        }

    def dispatch(self, request: dict, credentials: dict) -> bool:
        validate(request)
        if request.get("class") not in ("internal", "system"):
            raise ValueError("ARC only accepts authorized internal/system executions")
        if (
            not isinstance(credentials, dict)
            or set(credentials) - ALLOWED_CREDENTIALS
            or any(not isinstance(v, str) for v in credentials.values())
        ):
            raise ValueError("Invalid scoped execution credentials")
        payload = json.dumps(request, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(payload.encode()).hexdigest()
        key = self.key(request)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT digest FROM jobs WHERE key=?", (key,)
            ).fetchone()
            if existing:
                if existing[0] != digest:
                    raise ValueError("Dispatch identity already binds another request")
                return False
            conn.execute(
                "INSERT INTO jobs VALUES (?,?,?,'queued',NULL)", (key, digest, payload)
            )
        # Credentials exist only in this process, never in persisted request/events.
        threading.Thread(
            target=self.run, args=(request, credentials), daemon=True
        ).start()
        return True

    def status(self, key: str, after: int):
        with self.connect() as conn:
            row = conn.execute(
                "SELECT request,state,result FROM jobs WHERE key=?", (key,)
            ).fetchone()
            if row is None:
                return None
            events = [
                json.loads(r[0])
                for r in conn.execute(
                    "SELECT event FROM events WHERE key=? AND seq>? ORDER BY seq LIMIT 1000",
                    (key, after),
                )
            ]
            more = (
                bool(events)
                and conn.execute(
                    "SELECT 1 FROM events WHERE key=? AND seq>? LIMIT 1",
                    (key, events[-1]["seq"]),
                ).fetchone()
            )
            return {
                **identity(json.loads(row[0])),
                "state": row[1],
                "events": events,
                "result": json.loads(row[2]) if row[2] and not more else None,
            }

    def cancel(self, key: str):
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT request,state FROM jobs WHERE key=?", (key,)
            ).fetchone()
            if not row:
                return None
            if row[1] != "finished":
                result = self.failure(
                    json.loads(row[0]),
                    "cancelled",
                    "Execution cancelled; checkout retained",
                )
                conn.execute(
                    "UPDATE jobs SET state='finished',result=? WHERE key=?",
                    (json.dumps(result), key),
                )
        with self.lock:
            process = self.processes.get(key)
            if process and process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
        return self.status(key, 0)

    def run(self, request: dict, credentials: dict):
        key = self.key(request)
        directory = self.directory / hashlib.sha256(key.encode()).hexdigest()
        directory.mkdir(mode=0o700, exist_ok=True)
        request_path = directory / "request.json"
        request_path.write_text(json.dumps(request))
        root = directory / "checkout"
        env = {**os.environ, **credentials}
        result = self.failure(
            request, "failed", "Execution failed; inspect retained worker evidence"
        )
        with self.connect() as conn:
            claimed = conn.execute(
                "UPDATE jobs SET state='running' WHERE key=? AND state='queued'", (key,)
            ).rowcount
        if not claimed:
            return
        try:
            for action in ("prepare", "run"):
                with self.lock:
                    if self.status(key, 0)["state"] == "finished":
                        return
                    process = subprocess.Popen(
                        [
                            sys.executable,
                            "-m",
                            "dkify.execution",
                            action,
                            "--request",
                            str(request_path),
                            "--root",
                            str(root),
                        ],
                        env=env,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL,
                        text=True,
                        start_new_session=True,
                    )
                    self.processes[key] = process
                for line in process.stdout:
                    if len(line) > 1_048_576:
                        raise ValueError("Oversized execution response")
                    data = json.loads(line)
                    if identity(data) != identity(request):
                        raise ValueError("Execution identity mismatch")
                    if data.get("schema") == "dk.execution.event.v1":
                        with self.connect() as conn:
                            conn.execute(
                                "INSERT INTO events VALUES (?,?,?)",
                                (key, data["seq"], json.dumps(data)),
                            )
                    elif data.get("schema") == "dk.execution.result.v1":
                        result = data
                    else:
                        raise ValueError("Invalid execution response")
                rc = process.wait()
                if rc != 0:
                    if result["outcome"] == "done":
                        result = self.failure(
                            request, "failed", "Process exit contradicted completion"
                        )
                    break
            result["workspaceRef"] = str(root)
        except (OSError, ValueError, KeyError, sqlite3.Error):
            result = self.failure(
                request, "failed", "Execution failed; checkout retained"
            )
        finally:
            with self.lock:
                process = self.processes.pop(key, None)
                if process and process.poll() is None:
                    try:
                        os.killpg(process.pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
            with self.connect() as conn:
                conn.execute(
                    "UPDATE jobs SET state='finished',result=? WHERE key=? AND state='running'",
                    (json.dumps(result), key),
                )


def make_server(directory: Path, token: str, host="127.0.0.1", port=8088):
    if len(token) < 32:
        raise ValueError("ARC_EXECUTION_TOKEN must contain at least 32 characters")
    store = ExecutionStore(directory)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass  # No authorization headers or request bodies in access logs.

        def respond(self, status, value):
            raw = json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def handle_request(self):
            supplied = self.headers.get("Authorization", "")
            if not hmac.compare_digest(supplied, "Bearer " + token):
                return self.respond(401, {"error": "Unauthorized"})
            url = urlparse(self.path)
            parts = url.path.strip("/").split("/")
            if len(parts) != 3 or parts[0] != "executions" or not parts[2].isdigit():
                return self.respond(404, {"error": "Not found"})
            key = "/".join(parts[1:])
            try:
                if self.command == "POST":
                    length = int(self.headers.get("Content-Length", "0"))
                    if length < 1 or length > 1_048_576:
                        return self.respond(413, {"error": "Invalid request size"})
                    data = json.loads(self.rfile.read(length))
                    request = validate(data["request"])
                    if store.key(request) != key:
                        raise ValueError("Route identity mismatch")
                    created = store.dispatch(request, data.get("credentials", {}))
                    return self.respond(202 if created else 200, identity(request))
                if self.command == "DELETE":
                    result = store.cancel(key)
                else:
                    after = int(parse_qs(url.query).get("after", ["0"])[0])
                    if after < 0:
                        raise ValueError("Invalid event cursor")
                    result = store.status(key, after)
                return self.respond(
                    200 if result else 404, result or {"error": "Not found"}
                )
            except (ValueError, KeyError, TypeError):
                return self.respond(
                    409, {"error": "Invalid or conflicting execution request"}
                )

        do_GET = handle_request
        do_POST = handle_request
        do_DELETE = handle_request

    return ThreadingHTTPServer((host, port), Handler)
