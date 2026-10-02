"""One bounded OpenRouter catalogue client and opt-in-by-credential startup. [NOLOG]"""

import fcntl
import json
import os
import queue
import threading
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from dkify.pipeline.retry_policy import packaged_dkd_module

TIMEOUT = 5.0
URL = "https://openrouter.ai/api/v1/models"


def shared():
    return packaged_dkd_module("openrouter_cache")


def cache_path():
    return shared().cache_path()


def _request(previous, api_key):
    headers = {"Accept": "application/json", "User-Agent": "dkify"}
    if previous and previous.get("etag"):
        headers["If-None-Match"] = previous["etag"]
    request = urllib.request.Request(URL, headers=headers)
    if api_key:
        # urllib redirects copy regular headers, including Authorization. This
        # credential belongs only to the initial trusted endpoint.
        request.add_unredirected_header("Authorization", "Bearer " + api_key)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            if response.getcode() == 304:
                return None, response.headers.get("ETag")
            if response.getcode() != 200:
                raise ValueError("incomplete catalogue response")
            # Explicit cap also prevents an unbounded response consuming memory.
            data = response.read(16 * 1024 * 1024 + 1)
            if len(data) > 16 * 1024 * 1024:
                raise ValueError("catalogue too large")
            return json.loads(data), response.headers.get("ETag")
    except urllib.error.HTTPError as exc:
        if exc.code == 304:
            return None, exc.headers.get("ETag")
        raise


def _bounded_request(previous, timeout, api_key):
    # urllib's socket timeout alone is not an overall deadline (a slow trickle
    # can reset it). The worker never publishes and cannot outlive the caller's
    # process; late results after the deadline are discarded, without retries.
    result = queue.Queue(maxsize=1)

    def work():
        try:
            result.put((True, _request(previous, api_key)))
        except Exception as exc:  # noqa: BLE001 - worker transfers errors to the caller
            result.put((False, exc))

    threading.Thread(target=work, daemon=True).start()
    try:
        ok, value = result.get(timeout=max(0, timeout))
    except queue.Empty:
        raise TimeoutError("catalogue deadline") from None
    if not ok:
        raise value
    return value


def fetch(*, publish=True):
    """Explicit catalogue fetch, independent of automatic refresh gates.

    Drift uses publish=False; sync retains all provider probes before calling
    this client. Failure never alters a valid snapshot. Lock acquisition is
    nonblocking so concurrent invocations cannot add an unbounded wait.
    """
    started = time.monotonic()
    path = cache_path()
    lock = None
    try:
        if publish:
            path.parent.mkdir(parents=True, exist_ok=True)
            lock = (path.parent / ".refresh.lock").open("a")
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        previous = shared().read_snapshot()
        payload, etag = _bounded_request(
            previous,
            TIMEOUT - (time.monotonic() - started),
            os.environ.get("OPENROUTER_API_KEY"),
        )
        if payload is None:
            if previous is None:
                raise ValueError("304 without valid snapshot")
            payload = previous["catalogue"]
            etag = etag or previous.get("etag")
        models = shared().validate_catalogue(payload)
        snapshot = {
            "schema": "dk.openrouter.v1",
            "fetched_at": datetime.now(UTC).isoformat(),
            "etag": etag,
            "catalogue": payload,
        }
        if time.monotonic() - started >= TIMEOUT:
            raise TimeoutError("catalogue deadline")
        if publish:
            from dkify.telemetry.outbox import _atomic_write

            _atomic_write(path, json.dumps(snapshot, allow_nan=False))
        return models
    finally:
        if lock is not None:
            lock.close()


def settings(root=None):
    from dkify.config import load
    from dkify.config.types import ConfigError

    try:
        doc = load(".dk/config.yaml", root, collect=True)
    except ConfigError:
        # The pin/config checks own malformed documents. An optional refresh
        # diagnostic must not turn that input error into a failed doctor check.
        return False, 24
    if any(
        problem.where.key == "refresh" or problem.where.key.startswith("refresh.")
        for problem in doc.problems
    ):
        return False, 24  # doctor/config validate reports the invalid setting
    return doc.get("refresh.enabled", True), doc.get("refresh.ttl_hours", 24)


def snapshot_age():
    snapshot = shared().read_snapshot()
    if snapshot is None:
        return None
    return (
        datetime.now(UTC) - datetime.fromisoformat(snapshot["fetched_at"])
    ).total_seconds() / 3600


def snapshot_note():
    age = snapshot_age()
    return (
        "OpenRouter snapshot: unavailable (packaged defaults)"
        if age is None
        else f"OpenRouter snapshot: {age:.1f}h old"
    )


def diagnostic():
    import typer

    typer.echo(
        "OpenRouter refresh unavailable; retaining the existing snapshot or packaged defaults.",
        err=True,
    )


def maybe(ctx):
    """Automatic refresh; every offline boundary precedes filesystem mutation."""
    argv = ctx.meta.get("pin_argv", ())
    if (
        ctx.resilient_parsing
        or not argv
        or ctx.params.get("no_refresh")
        or os.environ.get("DK_NO_REFRESH", "").lower() in ("1", "true", "yes")
        or not os.environ.get("OPENROUTER_API_KEY")
        or any(
            word in argv
            for word in (
                "--help",
                "--version",
                "-v",
                "--no-refresh",
                "--check",
                "--dry-run",
                "--estimate",
            )
        )
        or ctx.invoked_subcommand
        in ("doctor", "check", "mcp", "namespace", "auth", "upgrades", "models", "harness")
        or any(
            word in argv
            for word in (
                "status",
                "check",
                "validate",
                "hook",
                "hooks",
                "sync-models",
                "drift",
            )
        )
    ):
        return
    try:
        enabled, ttl = settings(Path.cwd())
        if not enabled:
            return
        age = snapshot_age()
        if age is not None and age < ttl:
            return
        fetch()
    except Exception:  # noqa: BLE001 - optional refresh must never stop the command
        diagnostic()


def after_sync(root, *, no_refresh=False):
    """Optional catalogue enrichment after the explicit all-provider probe."""
    if (
        no_refresh
        or os.environ.get("DK_NO_REFRESH", "").lower() in ("1", "true", "yes")
        or not os.environ.get("OPENROUTER_API_KEY")
    ):
        return
    try:
        enabled, _ = settings(root)
        if enabled:
            fetch()
    except Exception:  # noqa: BLE001 - optional refresh must never stop the command
        diagnostic()


def fetch_ids(api_key):
    """ID-only discovery shares transport, but does not consume or publish rates."""
    if not api_key:
        return []
    payload, _ = _bounded_request(None, TIMEOUT, api_key)
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return []
    return sorted(
        {str(row.get("id")) for row in rows if isinstance(row, dict) and row.get("id")}
    )
