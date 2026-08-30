"""HttpClient — status-before-parse, error mapping, UA header, dry-run guard.

Mocks urllib so there is no network.
"""

import io
import json
import urllib.error

import pytest

from plane.config import Config
from plane.auth import Authenticator
from plane.http import HttpClient, USER_AGENT
from plane.ratelimit import RateLimiter
from plane.retry import RetryPolicy
from plane.errors import (
    BadRequestError, AuthError, NotFoundError, RateLimitError, ServerError,
    DryRunViolation,
)


class FakeResp:
    def __init__(self, status, body=b"", headers=None):
        self.status = status
        self._body = body
        self.headers = headers or {}

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _client(monkeypatch, *, resp=None, error=None, dry_run=False, captured=None):
    cfg = Config(base_url="https://api.plane.so/", workspace_slug="w",
                 project_id="p", dry_run=dry_run)
    cfg._api_key = "plane_api_x"
    cfg.auth_mode = "api_key"
    http = HttpClient(cfg, Authenticator(cfg), RateLimiter(), RetryPolicy(
        max_attempts=1, sleep=lambda s: None, now=lambda: 0.0))

    def fake_urlopen(req, timeout=None):
        if captured is not None:
            captured["req"] = req
        if error is not None:
            raise error
        return resp

    monkeypatch.setattr("plane.http.urllib.request.urlopen", fake_urlopen)
    return http


def test_get_parses_json_and_sends_ua(monkeypatch):
    cap = {}
    http = _client(monkeypatch, resp=FakeResp(200, json.dumps({"id": "1"}).encode()),
                   captured=cap)
    assert http.get("api/v1/x/") == {"id": "1"}
    assert cap["req"].headers["User-agent"] == USER_AGENT          # UA always sent
    assert cap["req"].headers["X-api-key"] == "plane_api_x"


def test_204_returns_none(monkeypatch):
    http = _client(monkeypatch, resp=FakeResp(204, b""))
    assert http.delete("api/v1/x/1/") is None


def _http_error(code, body=b""):
    return urllib.error.HTTPError("u", code, "msg", {}, io.BytesIO(body))


@pytest.mark.parametrize("code,exc", [
    (400, BadRequestError), (401, AuthError), (403, AuthError),
    (404, NotFoundError), (429, RateLimitError), (503, ServerError),
])
def test_status_maps_to_error(monkeypatch, code, exc):
    http = _client(monkeypatch, error=_http_error(code))
    with pytest.raises(exc):
        http.get("api/v1/x/")


def test_dry_run_blocks_non_get(monkeypatch):
    http = _client(monkeypatch, resp=FakeResp(201, b"{}"), dry_run=True)
    with pytest.raises(DryRunViolation):
        http.post("api/v1/x/", {"a": 1})


def test_fields_and_expand_in_url(monkeypatch):
    cap = {}
    http = _client(monkeypatch, resp=FakeResp(200, b"{}"), captured=cap)
    http.get("api/v1/x/", fields=["id", "name"], expand=["state"])
    url = cap["req"].full_url
    assert "fields=id%2Cname" in url and "expand=state" in url
