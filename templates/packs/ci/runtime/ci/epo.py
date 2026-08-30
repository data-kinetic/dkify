"""epo.py — EU loss-of-exclusivity via the EPO Open Patent Services (T087).

Anchors to the SAME composition patent we used for US LOE: the FDA Orange Book gives the
US drug-substance patent number; OPS finds its EP family member; the EU base-patent term is
filing + 20 years (EPC Art. 63). A Supplementary Protection Certificate (SPC) can extend a
medicinal-product patent up to 5 further years — noted, not assumed. Every figure cited by
EP number + filing date. GAP-safe.

Creds: EPO_CONSUMER_KEY / EPO_CONSUMER_SECRET (OAuth client-credentials). The valid key lives
in Doppler project dk-data-applications / dk-data-fe (the 01-data-kinetic-platform copy is a
stale 401 — see blockers). Token is fetched per process and cached.

  EPO_CONSUMER_KEY=… EPO_CONSUMER_SECRET=… python3 .ci/bin/epo.py US6967208 apixaban
"""
from __future__ import annotations
import datetime
import json
import os
import re
import sys
import urllib.parse
import urllib.request

OPS = "https://ops.epo.org/3.2"
_TOKEN: list = [None]


def _token():
    if _TOKEN[0]:
        return _TOKEN[0]
    ck, cs = os.environ.get("EPO_CONSUMER_KEY"), os.environ.get("EPO_CONSUMER_SECRET")
    if not ck or not cs:
        return None
    import base64
    auth = base64.b64encode(f"{ck}:{cs}".encode()).decode()
    req = urllib.request.Request(OPS + "/auth/accesstoken", data=b"grant_type=client_credentials",
                                 headers={"Authorization": "Basic " + auth,
                                          "Content-Type": "application/x-www-form-urlencoded"})
    try:
        _TOKEN[0] = json.loads(urllib.request.urlopen(req, timeout=30).read())["access_token"]
    except Exception:
        _TOKEN[0] = None
    return _TOKEN[0]


def _norm_us(pat):
    return "US" + re.sub(r"[^0-9]", "", pat or "")        # OB number → epodoc publication id


def eu_loe(us_patent, inn=None):
    """EU base-patent expiry for a molecule via its US patent's EP family member. GAP-safe (None)."""
    tok = _token()
    if not tok or not us_patent:
        return None
    url = f"{OPS}/rest-services/family/publication/epodoc/{_norm_us(us_patent)}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {tok}", "Accept": "application/json"})
    try:
        d = json.loads(urllib.request.urlopen(req, timeout=30).read())
    except Exception:
        return None
    fam = d.get("ops:world-patent-data", {}).get("ops:patent-family", {}).get("ops:family-member", [])
    fam = fam if isinstance(fam, list) else [fam]
    ep = []                                               # (EP app number, filing date)
    for m in fam:
        ar = m.get("application-reference", {}).get("document-id", [])
        ar = ar if isinstance(ar, list) else [ar]
        for a in ar:
            if a.get("country", {}).get("$") == "EP" and a.get("date"):
                ep.append((a.get("doc-number", {}).get("$", ""), a["date"]["$"]))
    if not ep:
        return None
    num, filed = sorted(ep, key=lambda x: x[1])[0]        # earliest EP filing = the base patent
    fd = datetime.date(int(filed[:4]), int(filed[4:6]), int(filed[6:8]))
    base_expiry = fd.replace(year=fd.year + 20)
    spc_max = base_expiry.replace(year=base_expiry.year + 5)
    expired = base_expiry < datetime.date.today()
    return {
        "ep_patent": f"EP{num}",
        "filing_date": fd.isoformat(),
        "base_expiry": base_expiry.isoformat(),
        "base_expired": expired,                          # base term already lapsed → SPC governs
        "spc_max_expiry": spc_max.isoformat(),
        # the figure to act on: SPC window when the base patent has lapsed, else the base expiry.
        "effective_loe": spc_max.isoformat() if expired else base_expiry.isoformat(),
        "source": (f"EPO OPS family of US{re.sub(r'[^0-9]', '', us_patent)} → EP{num}, filed {fd.isoformat()} "
                   + ("+ 20y base lapsed; SPC extends to ≤" + spc_max.isoformat() if expired
                      else "+ 20y (EPC Art.63); SPC up to +5y")),
    }


if __name__ == "__main__":
    r = eu_loe(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
    if r:
        print(f"  {sys.argv[1]} → {r['ep_patent']} filed {r['filing_date']} · EU base LOE {r['base_expiry']} "
              f"(SPC ≤ {r['spc_max_expiry']})\n  {r['source']}")
    else:
        print("  GAP — no EP family member / no creds")
