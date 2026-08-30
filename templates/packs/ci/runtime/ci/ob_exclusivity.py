"""ob_exclusivity.py — FDA Orange Book EXCLUSIVITY (pediatric / method-of-use / ODE) per drug (D017).

Fills the LOE-basis entries the snapshot GAP'd with "unlock: Orange Book exclusivity.txt bulk pull"
(746 pediatric/method-of-use entries). The monthly Orange Book zip (EOBZIP, free, no key) carries
exclusivity.txt (Appl_No~Product_No~Exclusivity_Code~Exclusivity_Date) + products.txt (→ Ingredient).
We match by ingredient → cited exclusivity records; consumed at the analysis layer
(`stages._inject_ob_exclusivity`) to replace the GAP basis entries with cited dates. Cited-or-GAP.

  CI_LIVE_UNIVERSE=1 doppler run -p dk-data-applications -c dev -- python3 .ci/bin/ob_exclusivity.py
"""
from __future__ import annotations
import io
import json
import zipfile

import requests

from . import ci_lib as L

EOBZIP = "https://www.fda.gov/media/76860/download"
# FDA's CDN throttles non-browser agents to a 10-byte stub → use a browser UA for this host.
_UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko)"}

# Exclusivity-code prefixes → a human label (the OB codes are documented in the OB preface).
_CODE_LABEL = [
    ("ODE", "orphan-drug exclusivity"),
    ("PED", "pediatric exclusivity"),
    ("NPP", "pediatric exclusivity"),
    ("M-", "method-of-use exclusivity"),
    ("I-", "new-indication exclusivity"),
    ("NCE", "new-chemical-entity exclusivity"),
    ("NP", "new-product exclusivity"),
    ("D-", "new-dosage exclusivity"),
    ("GAIN", "antibiotic (GAIN) exclusivity"),
    ("RTO", "orphan exclusivity"),
]


def _label(code: str) -> str:
    for pre, lab in _CODE_LABEL:
        if code.upper().startswith(pre):
            return lab
    return "exclusivity"


def _rows(zf, name):
    """Tilde-delimited Orange Book table → list of dicts (header row first)."""
    raw = zf.read(name).decode("latin-1", "replace").splitlines()
    hdr = [h.strip() for h in raw[0].split("~")]
    out = []
    for line in raw[1:]:
        if not line.strip():
            continue
        cells = line.split("~")
        out.append(dict(zip(hdr, [c.strip() for c in cells])))
    return out


def fetch() -> dict:
    """{ingredient_lower: [ {code, label, date, source} ]} from the live Orange Book exclusivity file."""
    try:
        raw = requests.get(EOBZIP, headers=_UA, timeout=90, allow_redirects=True).content
        zf = zipfile.ZipFile(io.BytesIO(raw))
        names = {n.lower(): n for n in zf.namelist()}
        prod = _rows(zf, names.get("products.txt"))
        excl = _rows(zf, names.get("exclusivity.txt"))
    except Exception as e:
        print(f"ob_exclusivity: fetch/parse failed ({str(e)[:100]})", flush=True)
        return {}
    # (Appl_No, Product_No) → ingredient
    ing = {}
    for p in prod:
        k = (p.get("Appl_No"), p.get("Product_No"))
        if p.get("Ingredient"):
            ing[k] = p["Ingredient"]
    out = {}
    for e in excl:
        k = (e.get("Appl_No"), e.get("Product_No"))
        name = ing.get(k)
        code, date = e.get("Exclusivity_Code", ""), e.get("Exclusivity_Date", "")
        if not name or not code:
            continue
        rec = {"code": code, "label": _label(code), "date": date,
               "source": f"FDA Orange Book exclusivity.txt (Appl {e.get('Appl_No')}, {code})"}
        # one ingredient may be a combo "X; Y" — index each component
        for comp in name.lower().split(";"):
            comp = comp.strip()
            if len(comp) >= 5:
                out.setdefault(comp, []).append(rec)
    print(f"ob_exclusivity: {sum(len(v) for v in out.values())} exclusivity records across {len(out)} ingredients.", flush=True)
    return out


def enrich():
    ao = L.PROJECT / L.load_config()["paths"]["analysis_out"]
    T = L.read_json(ao / "targets.json")
    ob = fetch()
    pin_path = L.ROOT / "run" / "enrichment" / "ob_exclusivity.json"
    pin = {}
    filled = 0
    for t in T:
        mol = (t.get("molecule") or "").lower().strip()
        recs = ob.get(mol)
        if not recs:
            continue
        # keep the distinct (code,date) entries, latest first — the latest date is the protection floor
        seen, keep = set(), []
        for r in sorted(recs, key=lambda r: r.get("date") or "", reverse=True):
            key = (r["code"], r["date"])
            if key not in seen:
                seen.add(key)
                keep.append(r)
        pin[t["target_id"]] = keep[:8]
        filled += 1
    L.write_json(pin_path, pin)
    print(f"ob_exclusivity: {filled} targets now carry cited Orange Book exclusivity → enrichment/ob_exclusivity.json")
    return pin


if __name__ == "__main__":
    enrich()
