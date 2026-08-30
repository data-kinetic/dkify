"""HubSpot transport — a thin, deterministic wrapper around the HubSpot Agent CLI.

**Transport only.** This module knows how to talk to HubSpot and nothing about what the
records mean; property→column mapping lives with the pack that owns the schema (see
`cf/hs_schema.py`). That split matches this package's charter and mirrors
`connectors/customer_intelligence.py`.

Why the CLI and not the MCP server: MCP is an agent↔tool protocol and is not callable from
a Python runtime, offers no cursor or watermark control, and cannot run unattended. The
CLI exposes the raw REST payloads with `--after`/`--limit` pagination and
`hs_lastmodifieddate>=` filtering, which is what a reproducible sync needs. The MCP server
remains the right tool for interactive lookups.

Auth resolution, in order:

1. A **service key** from ``HUBSPOT_SERVICE_KEY`` (name configurable via
   ``service_key_env``) if it is set and passes a probe. Service keys unlock
   ``associations batch-read`` and ``pipelines``, both of which reject user-level OAuth,
   and they are the only way to run unattended.
2. Otherwise the CLI's own OAuth login.

The key is read from its own variable and **injected** into the subprocess as
``HUBSPOT_ACCESS_TOKEN``, because that is the only name the CLI reads. Keeping the good key
under a separate name is deliberate: the CLI *prefers* ``HUBSPOT_ACCESS_TOKEN`` over an
OAuth session, so a stale value there turns a working install into a wall of 401s — which is
exactly what a revoked legacy key in `.env.local` did. Any pre-existing
``HUBSPOT_ACCESS_TOKEN`` is therefore always scrubbed and only ever replaced with a value
this connector chose.

`auth_mode` records which path won, so a silently-expired key cannot halve the connector's
capability unnoticed.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Iterator, Sequence

log = logging.getLogger(__name__)

# Keys in a `--format json` envelope that are not record data.
_ENVELOPE_KEYS = {"ok", "data", "meta", "error"}
_DEFAULT_PAGE = 100          # the search API's maximum
_DEFAULT_TIMEOUT = 60.0
_DEFAULT_RETRIES = 3
# Conservative against HubSpot's ~110 requests / 10s OAuth ceiling.
_DEFAULT_RATE = {"requests": 100, "window_secs": 10}
# Ids per batch-read call — bounded so one failure costs a slice, not the pass.
_ASSOC_BATCH_IDS = 100


class HubSpotError(RuntimeError):
    """A categorised transport failure.

    `category` is one of: cli_missing, auth, scope, not_found, rate_limit, transport,
    timeout, portal_mismatch. Callers branch on the category, never on message text.
    """

    def __init__(self, message: str, category: str = "transport",
                 status: int | None = None):
        super().__init__(message)
        self.category = category
        self.status = status


@dataclass
class Page:
    """One page of records plus the cursor needed to continue.

    Pages, not a flat record iterator: the caller must be able to commit rows *and* the
    cursor in a single transaction, which is what makes a sync resumable mid-pagination.
    """
    records: list[dict]
    next: str | None = None
    total: int | None = None
    #: True when pagination stopped with pages still outstanding — a page cap was reached, or
    #: the reply carried a cursor we did not follow. The records here are a *prefix* of the
    #: result set, not the result set, and a caller that treats them as complete will advance
    #: a watermark past records it never saw (FR-027).
    truncated: bool = False


@dataclass
class _Bucket:
    """Token bucket, shared by every call on a client."""
    capacity: int
    window: float
    _times: list[float] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def acquire(self) -> None:
        while True:
            with self._lock:
                now = time.monotonic()
                self._times = [t for t in self._times if now - t < self.window]
                if len(self._times) < self.capacity:
                    self._times.append(now)
                    return
                wait = self.window - (now - self._times[0])
            time.sleep(max(wait, 0.01))


class CliClient:
    """HubSpot access via the Agent CLI binary."""

    def __init__(self, cfg: dict | None = None):
        cfg = cfg or {}
        cli_cfg = cfg.get("cli") or {}
        self._cfg = cfg
        self._bin = self._resolve_bin(cli_cfg.get("bin"))
        self._page_size = int(cli_cfg.get("page_size") or _DEFAULT_PAGE)
        self._timeout = float(cli_cfg.get("timeout_secs") or _DEFAULT_TIMEOUT)
        self._retries = int(cli_cfg.get("retries") or _DEFAULT_RETRIES)
        rate = {**_DEFAULT_RATE, **(cli_cfg.get("rate_limit") or {})}
        self._bucket = _Bucket(int(rate["requests"]), float(rate["window_secs"]))
        self._expected_portal = str(cfg.get("portal_id") or "") or None
        # Where the service key lives. Its own variable, not HUBSPOT_ACCESS_TOKEN — see
        # the module docstring on why a stale value in that name is actively harmful.
        self._key_env = cfg.get("service_key_env") or "HUBSPOT_SERVICE_KEY"
        # `service_key` is injected by `load_config`, which resolves it through the pack
        # context so `.env.local` is honoured. Falling back to the raw process environment
        # keeps the client usable standalone (tests, a REPL, an already-exported shell).
        self._service_key = ((cfg.get("service_key")
                              or os.environ.get(self._key_env) or "").strip() or None)

        self.auth_mode: str | None = None      # 'service key' | 'OAuth'
        self._identity: dict | None = None
        self._preflight_lock = threading.Lock()

    # ── binary + environment ────────────────────────────────────────────────

    @staticmethod
    def _resolve_bin(configured: str | None) -> str:
        for cand in (configured, "~/.hubspot/bin/hubspot"):
            if not cand:
                continue
            path = os.path.expanduser(cand)
            if os.path.isfile(path) and os.access(path, os.X_OK):
                return path
        found = shutil.which("hubspot")
        if found:
            return found
        raise HubSpotError(
            "HubSpot Agent CLI not found. Install it, or set sources.hubspot.cli.bin.",
            category="cli_missing")

    def _env(self, *, with_token: bool) -> dict[str, str]:
        """Build the subprocess environment.

        `HUBSPOT_ACCESS_TOKEN` is *always* removed first, then re-set only from the service
        key we chose. Whatever the ambient environment holds under that name is never
        trusted — the CLI prefers it over an OAuth session, so an inherited stale value
        silently breaks every call.
        """
        env = dict(os.environ)
        env.pop("HUBSPOT_ACCESS_TOKEN", None)
        if with_token and self._service_key:
            env["HUBSPOT_ACCESS_TOKEN"] = self._service_key
        return env

    # ── raw invocation ──────────────────────────────────────────────────────

    def _run(self, args: Sequence[str], *, with_token: bool | None = None,
             parse: str = "json") -> Any:
        """Invoke the CLI once and return parsed stdout.

        `parse`: 'json' (envelope), 'jsonl' (one object per line), or 'text'.
        """
        if with_token is None:
            with_token = self.auth_mode == "service key"
        argv = [self._bin, *args]
        last: HubSpotError | None = None

        for attempt in range(1, self._retries + 1):
            self._bucket.acquire()
            try:
                proc = subprocess.run(
                    argv, capture_output=True, text=True, shell=False,
                    timeout=self._timeout, env=self._env(with_token=with_token))
            except subprocess.TimeoutExpired:
                last = HubSpotError(
                    f"hubspot {' '.join(args[:3])} timed out after {self._timeout}s",
                    category="timeout")
            except OSError as e:
                last = HubSpotError(f"could not execute {self._bin}: {e}",
                                    category="cli_missing")
            else:
                # The CLI documents data on stdout, diagnostics on stderr. Never merge
                # them — one upgrade notice on stdout would corrupt JSON parsing.
                if proc.stderr:
                    log.debug("hubspot stderr: %s", proc.stderr.strip()[:2000])
                try:
                    return self._parse(proc, parse)
                except HubSpotError as e:
                    last = e
                    if e.category not in ("rate_limit", "transport", "timeout"):
                        raise

            if attempt < self._retries:
                delay = 0.5 * (2 ** (attempt - 1))
                log.warning("hubspot call failed (%s), retry %d/%d in %.1fs",
                            last.category if last else "?", attempt, self._retries, delay)
                time.sleep(delay)

        raise last or HubSpotError("hubspot call failed", category="transport")

    def _parse(self, proc: subprocess.CompletedProcess, parse: str) -> Any:
        out = proc.stdout or ""
        if parse == "text":
            if proc.returncode != 0:
                raise self._error_from(out, proc)
            return out
        if parse == "jsonl":
            rows = []
            for line in out.splitlines():
                line = line.strip()
                if not line or not line.startswith("{"):
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError as e:
                    # A bare json.loads here raises JSONDecodeError, which is not a
                    # HubSpotError and so escapes the retry loop entirely — a torn last
                    # line from a killed subprocess became an uncatchable crash instead of
                    # a retry. Re-raise in the transport's own envelope.
                    raise HubSpotError(
                        f"HubSpot: malformed JSONL line ({e.msg}): {line[:120]!r}",
                        category="transport") from None
                if obj.get("ok") is False:
                    raise self._error_from(out, proc, obj)
                rows.append(obj)
            # A non-zero exit means the stream was cut off. Returning the rows that did
            # parse presents a truncated page as a complete one, and the caller advances
            # its cursor past records it never saw.
            if proc.returncode != 0:
                raise self._error_from(out, proc)
            return rows
        # 'json'
        try:
            payload = json.loads(out)
        except json.JSONDecodeError:
            raise self._error_from(out, proc) from None
        if payload.get("ok") is False:
            raise self._error_from(out, proc, payload)
        return payload

    def _error_from(self, out: str, proc, payload: dict | None = None) -> HubSpotError:
        err = (payload or {}).get("error") or {}
        status = err.get("status")
        msg = err.get("message") or (proc.stderr or out or "").strip()[:500] or "unknown"
        low = msg.lower()
        if status in (401, 403) or "credentials" in low or "expired" in low or "revoked" in low:
            category = "scope" if "scope" in low else "auth"
        elif status == 429 or "rate limit" in low:
            category = "rate_limit"
        elif status == 404:
            category = "not_found"
        else:
            category = "transport"
        return HubSpotError(f"HubSpot: {msg}", category=category, status=status)

    # ── preflight ───────────────────────────────────────────────────────────

    def whoami(self) -> dict:
        """Identity + granted scopes. Plain text — `whoami` has no --format flag."""
        text = self._run(["whoami"], parse="text")
        portal = re.search(r"^Portal:\s+(\d+)", text, re.M)
        user = re.search(r"^User:\s+(.+)$", text, re.M)
        scopes = re.search(r"^Scopes:\s+(.+)$", text, re.M)
        return {
            "user": user.group(1).strip() if user else None,
            "portal_id": portal.group(1) if portal else None,
            "scopes": [s.strip() for s in scopes.group(1).split(",")] if scopes else [],
        }

    def preflight(self, entities: Sequence[str] = ()) -> dict:
        """Resolve auth mode, guard the portal, and check scopes. Memoized per client."""
        with self._preflight_lock:
            if self._identity is not None:
                return self._identity

            probe_entity = entities[0] if entities else "invoices"
            if self._service_key:
                try:
                    self._run(["objects", "count", "--type", probe_entity,
                               "--format", "json"], with_token=True)
                    self.auth_mode = "service key"
                except HubSpotError as e:
                    log.warning("%s is set but rejected (%s); falling back to OAuth. "
                                "Bulk associations and pipeline metadata stay unavailable "
                                "until it is replaced.", self._key_env, e.category)
            if self.auth_mode is None:
                self.auth_mode = "OAuth"

            ident = self.whoami()
            ident["auth_mode"] = self.auth_mode

            if self._expected_portal and ident.get("portal_id") \
                    and ident["portal_id"] != self._expected_portal:
                raise HubSpotError(
                    f"portal mismatch: CLI is authenticated to {ident['portal_id']} but "
                    f"config expects {self._expected_portal}. Refusing to sync.",
                    category="portal_mismatch")

            scopes = set(ident.get("scopes") or [])
            if scopes:
                missing = [e for e in entities if f"crm.objects.{e}.read" not in scopes]
                if missing:
                    raise HubSpotError(
                        f"missing read scope for: {', '.join(missing)}. "
                        f"Re-authenticate and approve them.", category="scope")
            elif entities:
                # A service key reports no scopes from `whoami`, so the declarative check
                # above is unavailable. Probe each entity instead — one cheap call each —
                # rather than discovering a missing entity halfway through a sync.
                denied = []
                for e in entities:
                    try:
                        self.count(e)
                    except HubSpotError as err:
                        if err.category in ("auth", "scope", "not_found"):
                            denied.append(f"{e} ({err.category})")
                        else:
                            raise
                if denied:
                    raise HubSpotError(
                        f"credential cannot read: {', '.join(denied)}. Grant "
                        f"crm.objects.<entity>.read on the service key.",
                        category="scope")

            self._identity = ident
            log.info("HubSpot preflight OK — portal %s via %s",
                     ident.get("portal_id"), self.auth_mode)
            return ident

    @property
    def supports_batch(self) -> bool:
        """Bulk association reads and pipeline metadata require a service key."""
        return self.auth_mode == "service key"

    # ── reads ───────────────────────────────────────────────────────────────

    def count(self, object_type: str, filters: Sequence[str] = ()) -> int:
        args = ["objects", "count", "--type", object_type, "--format", "json"]
        for f in filters:
            args += ["--filter", f]
        data = (self._run(args).get("data") or [{}])
        return int(data[0].get("total", 0)) if data else 0

    def list(self, object_type: str, properties: Sequence[str],
             after: str | None = None, limit: int | None = None) -> Page:
        """Full-pull path. Uncapped and id-ordered, unlike search."""
        args = ["objects", "list", "--type", object_type,
                "--limit", str(limit or self._page_size), "--format", "json"]
        if properties:
            args += ["--properties", ",".join(properties)]
        if after:
            args += ["--after", after]
        return self._page(self._run(args))

    def search(self, object_type: str, properties: Sequence[str],
               filters: Sequence[str] = (), after: str | None = None,
               limit: int | None = None) -> Page:
        """Incremental path. Subject to HubSpot's 10k search ceiling — keep filters tight."""
        args = ["objects", "search", "--type", object_type,
                "--limit", str(limit or self._page_size), "--format", "json"]
        if properties:
            args += ["--properties", ",".join(properties)]
        for f in filters:
            args += ["--filter", f]
        if after:
            args += ["--after", after]
        return self._page(self._run(args))

    @staticmethod
    def _page(payload: dict) -> Page:
        meta = payload.get("meta") or {}
        nxt = meta.get("next")
        return Page(records=payload.get("data") or [],
                    next=str(nxt) if nxt not in (None, "") else None,
                    total=meta.get("total"))

    def iter_pages(self, mode: str, object_type: str, properties: Sequence[str],
                   filters: Sequence[str] = (), after: str | None = None,
                   max_pages: int | None = None) -> Iterator[Page]:
        """Yield pages until exhausted. `mode` is 'full' (list) or 'incremental' (search)."""
        fetch = self.list if mode == "full" else \
            (lambda ot, props, after=None: self.search(ot, props, filters, after))
        cursor, n = after, 0
        while True:
            page = fetch(object_type, properties, after=cursor)
            n += 1
            cursor = page.next
            if cursor and max_pages and n >= max_pages:
                # Stopping with a cursor still outstanding. Marked on the page itself so a
                # caller cannot mistake a prefix for the whole set — an unmarked truncation
                # is indistinguishable from a source that simply had less to say, and the
                # caller would advance its watermark past everything it did not fetch.
                page.truncated = True
                yield page
                return
            yield page
            if not cursor:
                return

    def associations(self, from_type: str, from_id: str, to_type: str) -> list[dict]:
        """Associated records for one parent. Works under OAuth."""
        try:
            return self._run(["associations", "list",
                              "--from", f"{from_type}:{from_id}",
                              "--to", to_type, "--format", "jsonl"], parse="jsonl")
        except HubSpotError as e:
            if e.category == "not_found":
                return []
            raise

    def associations_batch(self, from_type: str, from_ids: Sequence[str],
                           to_type: str) -> dict[str, list[dict]]:
        """Bulk association read. **Requires a service key** — 403s under OAuth.

        Returns `{parent_id: [edge, …]}` where each edge matches the per-record
        `associations()` shape, so callers can treat both paths identically.

        The wire format is one **edge** per line, not one parent per line:

            {"from":"314917422774","id":"19684841993","labels":[],"associationTypes":[…]}

        `from` is the parent and `id` is the associated record — so the grouping happens
        here. Parents with no associations simply do not appear.
        """
        if not self.supports_batch:
            raise HubSpotError(
                f"associations batch-read requires a service key ({self._key_env}); "
                f"user-level OAuth is rejected by this endpoint.", category="auth")
        if not from_ids:
            return {}

        out: dict[str, list[dict]] = {}
        # The endpoint accepts many ids per call, but keep batches bounded so one failure
        # costs a slice rather than the whole pass.
        for i in range(0, len(from_ids), _ASSOC_BATCH_IDS):
            chunk = list(from_ids[i:i + _ASSOC_BATCH_IDS])
            argv = [self._bin, "associations", "batch-read",
                    "--from-type", from_type, "--to-type", to_type, "--format", "jsonl"]
            self._bucket.acquire()
            try:
                proc = subprocess.run(argv, input="\n".join(chunk), capture_output=True,
                                      text=True, shell=False, timeout=self._timeout,
                                      env=self._env(with_token=True))
            except subprocess.TimeoutExpired:
                raise HubSpotError("associations batch-read timed out",
                                   category="timeout") from None
            for row in self._parse(proc, "jsonl"):
                parent = str(row.get("from") or "")
                to_id = row.get("id")
                if not parent or to_id is None:
                    continue
                out.setdefault(parent, []).append(row)
        return out


def client(cfg: dict | None = None) -> CliClient:
    """Build a transport for the given `sources.hubspot` config block."""
    transport = (cfg or {}).get("transport", "cli")
    if transport not in ("cli", "auto"):
        raise HubSpotError(f"unsupported HubSpot transport: {transport!r}",
                           category="transport")
    return CliClient(cfg)


def load_config(ctx) -> dict:
    """Resolve a pack's `sources.hubspot` block, following `inherit_from`.

    Keeps one canonical definition of portal id, stage labels and partner accounts. A pack
    that only needs to *use* HubSpot declares `hubspot: {inherit_from: gtm}` and any local
    overrides deep-merge over the inherited block.
    """
    cfg = ctx.config() or {}
    local = dict(((cfg.get("sources") or {}).get("hubspot")) or cfg.get("hubspot") or {})
    parent_slug = local.pop("inherit_from", None)
    if not parent_slug:
        return _with_service_key(ctx, local)
    try:
        from ..config import PackContext
        parent_cfg = PackContext(parent_slug).config() or {}
    except Exception as e:
        raise HubSpotError(
            f"could not resolve hubspot config inherit_from={parent_slug!r}: {e}",
            category="transport") from e
    inherited = ((parent_cfg.get("sources") or {}).get("hubspot")) or {}
    return _with_service_key(ctx, _deep_merge(dict(inherited), local))


def _with_service_key(ctx, cfg: dict) -> dict:
    """Resolve the service key through the pack context and attach it to the config.

    `ctx.env()` checks the process environment *then* `.env.local`; a bare
    `os.environ` lookup would miss the key entirely unless the caller happened to have
    sourced the env file, which would make `cf hs-sync` silently fall back to OAuth
    depending on how it was launched.
    """
    if cfg.get("service_key"):
        return cfg
    name = cfg.get("service_key_env") or "HUBSPOT_SERVICE_KEY"
    try:
        value = ctx.env(name)
    except Exception:                     # a ctx without env(); process env still applies
        value = None
    if value:
        cfg = {**cfg, "service_key": value.strip()}
    return cfg


def _deep_merge(base: dict, over: dict) -> dict:
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            base[k] = _deep_merge(dict(base[k]), v)
        else:
            base[k] = v
    return base
