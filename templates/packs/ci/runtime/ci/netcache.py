"""netcache.py — tiny on-disk GET cache for the live acquirers (T003/T040).

The live run stalled re-fetching the same SEC filings and rate-limiting concurrent runs. This
caches a GET body by sha256(url)+day under CI_CACHE_DIR, so a profile build doesn't re-pull the
universe and re-runs within a day are network-free. Opt-in: no CI_CACHE_DIR → passthrough.

  from .netcache import get   # get(url, fetch_fn) — fetch_fn() does the real network call
"""
from __future__ import annotations
import datetime
import hashlib
import os
import pathlib


def _dir():
    d = os.environ.get("CI_CACHE_DIR")
    return pathlib.Path(d) if d else None


def _path(url, day):
    h = hashlib.sha256((day + "|" + url).encode()).hexdigest()[:40]
    return _dir() / f"{h}.cache"


def get(url, fetch_fn, day=None):
    """Return the cached body for url (today's bucket) or call fetch_fn() and cache it.
    day is injectable for determinism/testing (Date.now() is avoided)."""
    d = _dir()
    if d is None:
        return fetch_fn()
    day = day or datetime.date.today().isoformat()
    d.mkdir(parents=True, exist_ok=True)
    p = _path(url, day)
    if p.exists():
        return p.read_text(encoding="utf-8", errors="replace")
    body = fetch_fn()
    if body:
        try:
            p.write_text(body, encoding="utf-8")
        except Exception:
            pass
    return body
