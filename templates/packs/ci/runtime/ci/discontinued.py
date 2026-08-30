"""discontinued.py — FDA Orange Book MARKETING-STATUS gate (a cliff universe must hold MARKETED drugs only).

Discovery matched the Orange Book by PATENT-EXPIRY date without checking whether the product is still
marketed — so withdrawn/discontinued drugs (Daklinza, Olysio, Viekira, Bevyxxa, Epanova …) leaked into the
universe even though they are off-market with no revenue to defend and no real 'end of LOE'. The Orange Book
products.txt carries a Type per product (RX / OTC / DISCN). A drug ALL of whose products are DISCN is
discontinued. We match by Trade_Name (brand-precise — ingredient is too coarse: generic omega-3 is RX while
Epanova's NDA is DISCN). Pinned to enrichment/discontinued.json + dropped at load_universe. Cited-or-keep
(a brand with no Orange Book match — e.g. a biologic — is NEVER dropped).

  CI_LIVE_UNIVERSE=1 doppler run -p dk-data-applications -c dev -- python3 .ci/bin/discontinued.py
"""
from __future__ import annotations
import io
import re
import zipfile

import requests

from . import ci_lib as L

EOBZIP = "https://www.fda.gov/media/76860/download"
_UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko)"}
_SALT = re.compile(r"\b(phosphate|sulfate|sodium|hydrochloride|hcl|potassium|meglumine|tosylate|maleate|"
                   r"mesylate|hydrobromide|acetate|citrate|fumarate|succinate|calcium|bitartrate|disoproxil|"
                   r"alafenamide|lysine|camsylate|diaspartate|pamoate|dihydrochloride|dimethyl sulfoxide|"
                   r"besylate|tromethamine|ditosylate|monohydrate)\b", re.I)


def _norm(s):
    return " ".join((s or "").upper().split())


def _bases(ingredient):
    """Base molecule tokens of an ingredient string (salt-stripped, combo-split) for molecule-level matching."""
    out = []
    for part in re.split(r"[;,/]| and ", (ingredient or "").lower()):
        b = _SALT.sub("", part)
        b = re.sub(r"[^a-z0-9 ]", " ", b).strip()
        if len(b) >= 4:
            out.append(b)
    return out


def _tables():
    """({Trade_Name: set(Type)}, {base_ingredient: set(Type)}) from the live Orange Book products.txt."""
    raw = requests.get(EOBZIP, headers=_UA, timeout=90, allow_redirects=True).content
    zf = zipfile.ZipFile(io.BytesIO(raw))
    names = {n.lower(): n for n in zf.namelist()}
    rows = zf.read(names["products.txt"]).decode("latin-1", "replace").splitlines()
    hdr = [h.strip() for h in rows[0].split("~")]
    tn, ty, ing = hdr.index("Trade_Name"), hdr.index("Type"), hdr.index("Ingredient")
    by_trade, by_base = {}, {}
    for line in rows[1:]:
        if not line.strip():
            continue
        c = line.split("~")
        t = c[ty].strip()
        by_trade.setdefault(_norm(c[tn]), set()).add(t)
        for b in _bases(c[ing]):
            by_base.setdefault(b, set()).add(t)
    return by_trade, by_base


def enrich():
    from . import stages
    cfg = L.load_config()
    by_trade, by_base = _tables()
    uni = stages.load_universe(cfg)
    pin = {}
    for m in uni:
        brand = _norm(m.get("brand"))
        types = by_trade.get(brand)
        if not (types and types == {"DISCN"}):
            continue                                          # brand still has an RX/OTC product → marketed
        # brand is all-DISCN — but only EXCLUDE if the MOLECULE is off-market everywhere. A discontinued
        # FORMULATION whose base molecule is still RX under another brand (tafamidis meglumine/Vyndaqel →
        # tafamidis/Vyndamax) is NOT an off-market drug — the cliff is real; keep it. A combo (>1 base) is
        # its own product: if the combo brand is DISCN it is off-market regardless of the mono components.
        bases = _bases(m.get("molecule"))
        combo = len(bases) > 1
        molecule_marketed = (not combo) and any((by_base.get(b) or set()) - {"DISCN"} for b in bases)
        if molecule_marketed:
            continue
        pin[stages._tid(m)] = {"brand": m.get("brand"), "molecule": m.get("molecule"),
                               "reason": "all Orange Book products Type=DISCN and no RX form of the molecule (off-market)"
                                         if not combo else "discontinued combination product (all Orange Book products DISCN)",
                               "source": "FDA Orange Book products.txt (Type=DISCN)"}
    L.write_json(L.ROOT / "run" / "enrichment" / "discontinued.json", pin)
    print(f"discontinued: {len(pin)} off-market (DISCN) drugs flagged for exclusion from the cliff universe:")
    for tid, r in sorted(pin.items()):
        print(f"  {tid:48} {r['brand']}")
    return pin


if __name__ == "__main__":
    enrich()
