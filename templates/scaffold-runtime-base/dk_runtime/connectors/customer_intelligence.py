"""Customer-intelligence connector — HTTP API → on-disk artifact precedence (read-only).

Grounds a model in a named target universe (a cited "World Model" of opportunities → buyers) without each
pack reimplementing transport. Given a `sources.customer_intelligence` config block, `fetch` returns the
raw `{companies, targets, buyers, source}` with `source` recording which backend answered (honest
provenance). The DOMAIN mapping (company→account, target→unit, driver derivation) stays in the pack as an
adapter — e.g. `gtm/ci.py`.

Config block (under `config.yaml: sources.customer_intelligence`):
    enabled: true
    api: { enabled: true, base_url: http://localhost:8000 }   # /companies, /targets, /buyers
    repo: /abs/path/to/intelligence-repo                       # for the on-disk fallback
    artifacts_dir: .ci/run/analysis                            # {companies,targets,buyers}.json
    limit: 1000
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request


def _http_json(base: str, path: str, params: dict | None = None, timeout: float = 4.0):
    url = base.rstrip("/") + path
    if params:
        url += "?" + "&".join(f"{k}={urllib.request.quote(str(v))}" for k, v in params.items())
    with urllib.request.urlopen(url, timeout=timeout) as r:  # noqa: S310 (localhost, read-only)
        return json.loads(r.read().decode())


def _repo_dir(cfg: dict) -> str:
    return os.path.expanduser(cfg.get("repo", "") or "")


def _artifact_path(cfg: dict, name: str) -> str:
    return os.path.join(_repo_dir(cfg), cfg.get("artifacts_dir", ".ci/run/analysis"), name)


def read_artifact(cfg: dict, name: str, default):
    try:
        with open(_artifact_path(cfg, name)) as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return default


def fetch(cfg: dict) -> dict:
    """Raw {companies, targets, buyers, source} from the CI backend: HTTP API first, then on-disk
    artifacts. `cfg` is the `sources.customer_intelligence` block."""
    base = (cfg.get("api", {}) or {}).get("base_url", "http://localhost:8000")
    limit = int(cfg.get("limit", 1000))
    companies = targets = None
    source = None
    if (cfg.get("api", {}) or {}).get("enabled", True):
        try:
            companies = _http_json(base, "/companies", {"limit": limit})
            targets = _http_json(base, "/targets", {"limit": limit})
            source = f"api {base}"
        except (urllib.error.URLError, OSError, ValueError, json.JSONDecodeError):
            companies = targets = None
    if companies is None or targets is None:
        companies = read_artifact(cfg, "companies.json", [])
        targets = read_artifact(cfg, "targets.json", [])
        source = f"artifacts {_artifact_path(cfg, '')}"
    buyers = read_artifact(cfg, "buyers.json", {})
    return {"companies": companies or [], "targets": targets or [],
            "buyers": buyers or {}, "source": source}
