"""Authenticated ARC worker with durable dispatch, event cursors, and cancellation. [NOLOG]"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
import fcntl
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from dkify.execution.contract import identity, validate
from dkify.execution.resources import (
    Limits,
    storage_available,
    usage,
    child_environment,
    stop_process,
)

ALLOWED_CREDENTIALS = {
    "DK_EXECUTION_GITHUB_TOKEN",
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "AI_GATEWAY_API_KEY",
    "LITELLM_BASE_URL",
    "GOOSE_PROVIDER",
    "GOOSE_MODEL",
}


class CapacityUnavailable(RuntimeError):
    pass


class ServiceUnavailable(RuntimeError):
    pass


class StorageUnavailable(RuntimeError):
    pass


class ExecutionStore:
    def __init__(self, directory: Path, *, limits=None):
        self.ownership_fd = None
        self.limits = limits or Limits()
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
                "SELECT key, request FROM jobs WHERE state IN ('queued','running','cancelling')"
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
        self.closed = False

    def connect(self):
        return sqlite3.connect(self.path, timeout=30)

    @staticmethod
    def key(request: dict):
        return f"{request['internalRunId']}/{request['attempt']}"

    @staticmethod
    def failure(request: dict, outcome: str, message: str):
        return {
            "schema": (
                "dk.execution.result.v2"
                if request["schema"] == "dk.execution.v2"
                else "dk.execution.result.v1"
            ),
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
            if self.closed:
                raise ServiceUnavailable("ARC service is stopping; no job created")
            existing = conn.execute(
                "SELECT digest FROM jobs WHERE key=?", (key,)
            ).fetchone()
            if existing:
                if existing[0] != digest:
                    raise ValueError("Dispatch identity already binds another request")
                return False
            active = conn.execute(
                "SELECT COUNT(*) FROM jobs WHERE state IN ('queued','running','cancelling')"
            ).fetchone()[0]
            if active >= self.limits.max_concurrent:
                raise CapacityUnavailable("ARC capacity is occupied; no job created")
            try:
                available = storage_available(self.directory, self.limits)
            except OSError:
                available = False
            if not available:
                raise StorageUnavailable(
                    "ARC storage reserve unavailable; no job created"
                )
            conn.execute(
                "INSERT INTO jobs VALUES (?,?,?,'queued',NULL)", (key, digest, payload)
            )
        # Credentials exist only in this process, never in persisted request/events.
        try:
            threading.Thread(
                target=self.run, args=(request, credentials), daemon=True
            ).start()
        except RuntimeError:
            with self.connect() as conn:
                conn.execute(
                    "UPDATE jobs SET state='finished',result=? WHERE key=? AND state='queued'",
                    (
                        json.dumps(
                            self.failure(
                                request, "failed", "Worker thread could not start"
                            )
                        ),
                        key,
                    ),
                )
            raise
        return True

    def close(self):
        """Fence new work and stop children before releasing directory ownership."""
        with self.lock:
            self.closed = True
            for process in tuple(self.processes.values()):
                stop_process(process)
            with self.connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                for key, serialized in conn.execute(
                    "SELECT key,request FROM jobs WHERE state IN ('queued','running','cancelling')"
                ).fetchall():
                    result = self.failure(
                        json.loads(serialized),
                        "interrupted",
                        "Worker stopped; checkout retained for reconciliation",
                    )
                    conn.execute(
                        "UPDATE jobs SET state='finished',result=? WHERE key=?",
                        (json.dumps(result), key),
                    )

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
        with self.lock:
            with self.connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT request,state FROM jobs WHERE key=?", (key,)
                ).fetchone()
                if not row:
                    return None
                if row[1] == "finished":
                    return self.status(key, 0)
                conn.execute("UPDATE jobs SET state='cancelling' WHERE key=?", (key,))
            stop_process(self.processes.get(key))
            with self.connect() as conn:
                result = self.failure(
                    json.loads(row[0]),
                    "cancelled",
                    "Execution cancelled; checkout retained",
                )
                conn.execute(
                    "UPDATE jobs SET state='finished',result=? WHERE key=?",
                    (json.dumps(result), key),
                )
        return self.status(key, 0)

    def run(self, request: dict, credentials: dict):
        key = self.key(request)
        directory = self.directory / hashlib.sha256(key.encode()).hexdigest()
        request_path = directory / "request.json"
        root = directory / "checkout"
        result = self.failure(
            request, "failed", "Execution failed; inspect retained worker evidence"
        )
        with self.connect() as conn:
            claimed = conn.execute(
                "UPDATE jobs SET state='running' WHERE key=? AND state='queued'", (key,)
            ).rowcount
        if not claimed:
            return
        stopped = threading.Event()
        exceeded = threading.Event()
        started = time.monotonic()

        def monitor():
            while not stopped.wait(1):
                try:
                    breached = (
                        time.monotonic() - started >= self.limits.max_runtime_seconds
                        or usage(directory)[0] >= self.limits.max_job_bytes
                        or not storage_available(self.directory, self.limits)
                    )
                except OSError:
                    breached = True
                if breached:
                    exceeded.set()
                    with self.lock:
                        stop_process(self.processes.get(key))
                    return

        watcher = threading.Thread(target=monitor, daemon=True)
        try:
            directory.mkdir(mode=0o700, exist_ok=True)
            request_path.write_text(json.dumps(request))
            env = child_environment(directory, credentials)
            env["DK_EXECUTION_OWNER_PID"] = str(os.getpid())
            if self.ownership_fd is not None:
                env["DK_EXECUTION_OWNERSHIP_FD"] = str(self.ownership_fd)
            watcher.start()
            for action in ("prepare", "run"):
                with self.lock:
                    if self.status(key, 0)["state"] != "running":
                        return
                    if exceeded.is_set():
                        raise ValueError("Resource budget exceeded")
                    process = subprocess.Popen(
                        [
                            sys.executable,
                            "-P",
                            "-m",
                            "dkify.execution.process_guard",
                            "dkify.execution.limited",
                            str(self.limits.max_file_bytes),
                            action,
                            "--request",
                            str(request_path),
                            "--root",
                            str(root),
                        ],
                        env=env,
                        cwd=directory,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL,
                        text=True,
                        start_new_session=True,
                        pass_fds=(() if self.ownership_fd is None else (self.ownership_fd,)),
                    )
                    self.processes[key] = process
                for line in iter(lambda: process.stdout.readline(1_048_577), ""):
                    if len(line) > 1_048_576:
                        raise ValueError("Oversized execution response")
                    data = json.loads(line)
                    if identity(data) != identity(request):
                        raise ValueError("Execution identity mismatch")
                    if data.get("schema") in (
                        "dk.execution.event.v1",
                        "dk.execution.event.v2",
                    ):
                        with self.connect() as conn:
                            conn.execute(
                                "INSERT INTO events VALUES (?,?,?)",
                                (key, data["seq"], json.dumps(data)),
                            )
                    elif data.get("schema") in (
                        "dk.execution.result.v1",
                        "dk.execution.result.v2",
                    ):
                        result = data
                    else:
                        raise ValueError("Invalid execution response")
                rc = process.wait()
                # A completed phase can leave descendants holding resources.
                # Stop its whole group before beginning the next phase.
                stop_process(process)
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
            stopped.set()
            with self.lock:
                stop_process(self.processes.pop(key, None))
            if watcher.ident:
                watcher.join(timeout=8)
            if exceeded.is_set():
                result = self.failure(
                    request,
                    "failed",
                    "ARC runtime or storage limit exceeded; checkout retained",
                )
            with self.connect() as conn:
                conn.execute(
                    "UPDATE jobs SET state='finished',result=? WHERE key=? AND state='running'",
                    (json.dumps(result), key),
                )


def make_server(
    directory: Path, token: str, host="127.0.0.1", port=8088, *, limits=None
):
    from dkify.execution.process_guard import check_support
    check_support()
    if len(token) < 32:
        raise ValueError("ARC_EXECUTION_TOKEN must contain at least 32 characters")
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    ownership = (directory / ".server.lock").open("a")
    try:
        fcntl.flock(ownership, fcntl.LOCK_EX | fcntl.LOCK_NB)
        store = ExecutionStore(directory, limits=limits)
        store.ownership_fd = ownership.fileno()
    except BaseException:
        ownership.close()
        raise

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
            except ServiceUnavailable:
                return self.respond(
                    503, {"error": "ARC service is stopping; no job created"}
                )
            except CapacityUnavailable:
                return self.respond(
                    429, {"error": "ARC capacity is occupied; no job created"}
                )
            except StorageUnavailable:
                return self.respond(
                    507, {"error": "ARC storage reserve unavailable; no job created"}
                )
            except (ValueError, KeyError, TypeError):
                return self.respond(
                    409, {"error": "Invalid or conflicting execution request"}
                )

        do_GET = handle_request
        do_POST = handle_request
        do_DELETE = handle_request

    class Server(ThreadingHTTPServer):
        def server_close(self):
            store.close()
            super().server_close()
            ownership.close()

    try:
        return Server((host, port), Handler)
    except BaseException:
        ownership.close()
        raise


def run_until_terminated(server):
    """Serve until SIGTERM or SIGINT, then close the store and release ownership.

    Neither handler may raise. Python runs a signal handler at the next bytecode
    boundary in the main thread, which can be inside a weakref callback or a
    `__del__` (for instance `threading._dangling` dropping a finished handler
    thread). An exception raised there is reported as "ignored" and discarded,
    so a handler that raised `KeyboardInterrupt` lost the signal and the server
    never stopped (#485). Setting an event cannot be swallowed; a waiter thread
    turns it into `shutdown()`, which must not be called from the serving thread.
    """
    import signal

    stop = threading.Event()
    stopped = False

    def waiter():
        stop.wait()
        if not stopped:
            server.shutdown()

    def request_stop(*_):
        stop.set()

    def restore(signum, previous):
        # None means a handler installed outside Python, which signal.signal
        # cannot reinstate; leave ours rather than raise TypeError.
        if previous is not None:
            signal.signal(signum, previous)

    watcher = threading.Thread(target=waiter, name="arc-sigterm", daemon=True)
    watcher.start()
    previous_term = signal.signal(signal.SIGTERM, request_stop)
    # An inherited SIG_IGN (nohup, `serve &` from a script, some supervisors)
    # means SIGINT must not stop us; a handler from outside Python is not ours
    # to replace either. Only take SIGINT when Python itself would handle it.
    previous_int = signal.getsignal(signal.SIGINT)
    owns_sigint = previous_int not in (signal.SIG_IGN, None)
    if owns_sigint:
        try:
            signal.signal(signal.SIGINT, request_stop)
        except BaseException:
            restore(signal.SIGTERM, previous_term)
            raise
    try:
        server.serve_forever()
    finally:
        # serve_forever has returned, so the waiter must not call shutdown():
        # release it so an in-process caller does not leak the thread.
        stopped = True
        stop.set()
        watcher.join(timeout=5)
        try:
            server.server_close()
        finally:
            if owns_sigint:
                restore(signal.SIGINT, previous_int)
            restore(signal.SIGTERM, previous_term)
