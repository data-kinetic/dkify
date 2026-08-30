"""net.py — deny-by-default egress for the .ci harness.  [NETAL][SECRT]

A stage declares a network grant; enforcement happens BEFORE the request
(a post-hoc gate cannot un-send a packet):
  - network=none            → no fetch is possible (raises).
  - network=read-allowlist  → only allow-listed hosts (raises otherwise).
  - network=write-allowlist → egress (HubSpot) via the audited path only.
Fetched payloads are content-hashed + cached → a [WCIT] web fact is reproducible.
"""
from __future__ import annotations
import json
import os
import pathlib
import time
import urllib.parse
import urllib.request

from . import ci_lib as L


class NetworkDenied(Exception):
    pass


DEFAULT_READ_ALLOW = {
    "data.sec.gov", "www.sec.gov", "efts.sec.gov",
    "www.accessdata.fda.gov", "www.fda.gov",
    "api.openalex.org", "eutils.ncbi.nlm.nih.gov",
    "clinicaltrials.gov", "www.ebi.ac.uk", "api.semanticscholar.org",
}


def _host(url: str) -> str:
    return urllib.parse.urlparse(url).hostname or ""


def fetch(url: str, grant: str, allow=None, cache_dir=None, ua=None, params=None) -> dict:
    if grant == "none":
        raise NetworkDenied(f"network=none stage may not fetch ({url})")
    allow = set(allow or DEFAULT_READ_ALLOW)
    if grant == "read-allowlist" and _host(url) not in allow:
        raise NetworkDenied(f"host {_host(url)!r} not in read-allowlist")
    if grant not in ("read-allowlist", "write-allowlist"):
        raise NetworkDenied(f"unknown network grant {grant!r}")

    key = L.content_key(url, params)
    cdir = pathlib.Path(cache_dir or (L.ROOT / "run" / "cache"))
    cdir.mkdir(parents=True, exist_ok=True)
    cpath = cdir / f"{key}.json"
    if cpath.exists():                       # cache hit → reproducible
        return json.loads(cpath.read_text())

    ua = ua or os.environ.get("CI_USER_AGENT")
    if not ua:                               # SEC/EDGAR require a declared UA ([SECRT])
        raise NetworkDenied("CI_USER_AGENT required for egress (declare tool + email)")
    req = urllib.request.Request(
        url, headers={"User-Agent": ua, "Accept-Encoding": "gzip, deflate"})
    with urllib.request.urlopen(req, timeout=30) as r:   # pragma: no cover (network)
        body = r.read().decode("utf-8", "replace")
    rec = {"url": url, "retrieved_at": time.strftime("%Y-%m-%d"),
           "sha256": L.sha256_text(body), "body": body}
    cpath.write_text(json.dumps(rec))
    return rec
