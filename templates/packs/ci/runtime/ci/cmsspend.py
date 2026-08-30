"""cmsspend.py — US public-payer drug SPEND as a cited revenue proxy (for drugs with no financials).  [CITED]

Private / foreign companies with no SEC or EDINET filing leave their drugs' revenue GAP. CMS publishes,
free and per-brand, what the US public payers actually spent on each drug — Medicare Part D (retail),
Medicare Part B (clinician-administered) and Medicaid. Summed, that is a real, citeable LOWER-BOUND on
the drug's US revenue (it excludes commercial payers and ex-US), which is enough to size and rank a
target when no worldwide figure exists. Labeled ESTIMATED — a public-payer proxy, never presented as
total worldwide revenue.

  python3 .ci/bin/cmsspend.py Latuda          # one brand
  python3 .ci/bin/cmsspend.py --all           # fill us_payer_spend for every GAP-revenue drug
"""
from __future__ import annotations
import json
import os
import re
import sys
import urllib.parse
import urllib.request

from . import ci_lib as L

BASE = "https://data.cms.gov/data-api/v1/dataset"
DATASETS = {  # payer → (dataset id, brand column)
    "medicare_part_d": "7e0b4365-fd63-4a29-8f5e-e0ac9f66a81b",
    "medicare_part_b": "76a714ad-3a2c-43ac-b76d-9dadf8f7d890",
    "medicaid":        "be64fce3-e835-4589-b46b-024198e524a6",
}
UA = "dk admin@datakinetic.com"


def _base_brand(brand):
    """Drop formulation/salt suffixes + parentheticals so 'Entresto Sprinkle'→Entresto matches CMS Brnd_Name."""
    b = re.sub(r"\(.*?\)", "", brand or "").strip()
    b = re.sub(r"\s+(xr|er|sr|cr|odt|hfa|sprinkle|pen|solostar|co-?pack(?:aged)?|copackaged|sodium|potassium|"
               r"hydrochloride|hcl|maleate|mesylate|sulfate|acetate|citrate|tartrate|fumarate|succinate|"
               r"phosphate|calcium|meglumine)\b.*$", "", b, flags=re.I).strip()
    return b.split()[0] if b.split() else (brand or "").strip()


def _get(dataset_id, brand):
    url = (f"{BASE}/{dataset_id}/data?filter%5BBrnd_Name%5D={urllib.parse.quote(brand)}&size=20")
    try:
        rows = json.loads(urllib.request.urlopen(
            urllib.request.Request(url, headers={"User-Agent": UA}), timeout=25).read())
    except Exception:
        return None, None
    if not rows:
        return None, None
    # latest year present across rows; sum across manufacturers
    years = sorted({int(m.group(1)) for r in rows for k in r for m in [re.match(r"Tot_Spndng_(\d{4})", k)]
                    if m and r.get(k)}, reverse=True)
    if not years:
        return None, None
    yr = years[0]
    total = sum(float(r.get(f"Tot_Spndng_{yr}") or 0) for r in rows)
    return (round(total / 1e6, 1) if total else None), yr     # → USD millions


def spend_for(brand):
    """US public-payer spend (Part D + Part B + Medicaid), latest year, in USD millions. GAP-safe (None)."""
    bb = _base_brand(brand)
    out, latest, parts = {}, None, []
    for payer, did in DATASETS.items():
        musd, yr = _get(did, bb)
        if musd:
            out[payer] = musd
            latest = max(latest or 0, yr)
            parts.append(f"{payer.replace('_', ' ')} ${int(musd):,}M ({yr})")
    if not out:
        return None
    total = round(sum(out.values()), 1)
    return {"us_payer_spend_musd": total, "breakdown": out, "year": latest,
            "label": "ESTIMATED",
            "source": "CMS " + " + ".join(parts) + " — US public-payer spend (proxy; excludes commercial + ex-US)"}


def enrich(path):
    """Add us_payer_spend (CMS proxy) to every universe drug that has no cited revenue. Idempotent."""
    uni = L.read_json(path)
    mols = uni.get("molecules", [])
    todo = [m for m in mols if not (m.get("filing") or {}).get("extraction") and not m.get("us_payer_spend")]
    print(f"cmsspend: {len(todo)} GAP-revenue drugs to probe against CMS.", flush=True)
    done = 0
    for i, m in enumerate(todo):
        sp = spend_for(m["brand"])
        if sp:
            m["us_payer_spend"] = sp
            done += 1
        if (i + 1) % 25 == 0:
            L.write_json(path, uni)
            print(f"  cms {i+1}/{len(todo)} … ({done} with US spend)", flush=True)
    L.write_json(path, uni)
    print(f"cmsspend: {done}/{len(todo)} GAP-revenue drugs now carry a cited US public-payer spend proxy.")
    return uni


if __name__ == "__main__":
    if "--all" in sys.argv:
        cfg = L.load_config()
        enrich(L.ROOT / "run" / "discovered" / "universe.pipeline.json")
    else:
        print(json.dumps(spend_for(sys.argv[1]), indent=1))
