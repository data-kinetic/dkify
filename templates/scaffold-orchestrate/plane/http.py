"""HTTP layer: status-before-parse, fields/expand shaping, dry-run guard, error
envelope, header-driven rate limiting + retry. Stdlib urllib only (zero runtime deps
beyond PyYAML).
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from . import __version__
from .errors import (
    AuthError, BadRequestError, NotFoundError, RateLimitError, ServerError,
    DryRunViolation, PlaneError,
)

# Plane sits behind Cloudflare, which blocks the default Python-urllib User-Agent
# with "Error 1010: Access denied" (HTTP 403). A named UA is required.
USER_AGENT = f"dkplane/{__version__} (+dk-orchestrate Plane client)"


class HttpClient:
    def __init__(self, config, authenticator, limiter, retry, *, timeout=30):
        self.config = config
        self.auth = authenticator
        self.limiter = limiter
        self.retry = retry
        self.timeout = timeout

    # -- public verbs ---------------------------------------------------------
    def get(self, path, *, fields=None, expand=None):
        return self._request("GET", path, fields=fields, expand=expand, idempotent=True)

    def post(self, path, body):
        return self._request("POST", path, json_body=body, idempotent=False)

    def patch(self, path, body):
        return self._request("PATCH", path, json_body=body, idempotent=True)

    def delete(self, path):
        return self._request("DELETE", path, idempotent=True)

    # -- core -----------------------------------------------------------------
    def _request(self, method, path, *, fields=None, expand=None, json_body=None,
                 idempotent=True):
        if method != "GET" and self.config.dry_run:
            raise DryRunViolation(
                f"refused {method} {path} under --dry-run (read-only mode)"
            )
        url = self._build_url(path, fields=fields, expand=expand)
        data = json.dumps(json_body).encode() if json_body is not None else None

        def attempt():
            headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
            headers.update(self.auth.headers())
            if data is not None:
                headers["Content-Type"] = "application/json"
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            self.limiter.acquire()
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    self.limiter.observe(dict(resp.headers))
                    return self._parse(resp.status, resp.read(), path)
            except urllib.error.HTTPError as exc:
                self.limiter.observe(dict(exc.headers or {}))
                self._raise_for_status(exc, path)
            except urllib.error.URLError as exc:
                raise ServerError(f"network error: {exc.reason}", http_status=None)

        return self.retry.run(attempt, idempotent=idempotent)

    # -- helpers --------------------------------------------------------------
    def _build_url(self, path, *, fields=None, expand=None):
        base = self.config.api_base() + path.lstrip("/")
        query = {}
        if fields:
            query["fields"] = ",".join(fields) if isinstance(fields, (list, tuple)) else fields
        if expand:
            query["expand"] = ",".join(expand) if isinstance(expand, (list, tuple)) else expand
        if query:
            sep = "&" if "?" in base else "?"
            base = base + sep + urllib.parse.urlencode(query)
        return base

    def _parse(self, status, raw, path):
        if status == 204 or not raw:
            return None
        try:
            return json.loads(raw.decode())
        except (ValueError, UnicodeDecodeError) as exc:
            raise ServerError(f"non-JSON 2xx body from {path}: {exc}", http_status=status)

    def _raise_for_status(self, exc, path):
        status = exc.code
        body = ""
        try:
            body = exc.read().decode()[:500]
        except Exception:  # noqa: BLE001
            pass
        if status in (400,):
            raise BadRequestError(f"400 from {path}: {body}", http_status=400)
        if status in (401, 403):
            self.auth.invalidate()
            raise AuthError(f"{status} from {path}", http_status=status)
        if status == 404:
            raise NotFoundError(f"404 from {path}", http_status=404)
        if status == 429:
            err = RateLimitError(f"429 from {path}", http_status=429)
            reset = (exc.headers or {}).get("X-RateLimit-Reset")
            if reset:
                try:
                    err.reset_epoch = float(reset)
                except (TypeError, ValueError):
                    pass
            raise err
        if 500 <= status < 600:
            raise ServerError(f"{status} from {path}: {body}", http_status=status)
        raise PlaneError(f"unexpected {status} from {path}: {body}", http_status=status)
