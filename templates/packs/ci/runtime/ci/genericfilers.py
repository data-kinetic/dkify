"""genericfilers.py — NAMED generic (ANDA) filers per drug from the openFDA Drugs@FDA register.  [CITED]

The Orange Book gives the COUNT of ANDA filers ('13 ANDA generics filed'); it does not name them, so the
deck + dashboard could only assert a bare number — a credibility gap a buyer flagged ('list the 13 filers').
This routes to the public openFDA Drugs@FDA API (api.fda.gov/drug/drugsfda), which lists every ANDA
application for an active ingredient with its APPLICANT and marketing status. For a pre-cliff drug the
Para-IV filers show as 'Tentative Approval' (approved but settlement-blocked from launch until the cliff) —
exactly the queue that drives the erosion. Pins to enrichment/generic_filers.json keyed by target_id and
injects a NAMED `generic_filers` record at the analysis layer, so the 'N ANDA filers' claim becomes
'N ANDA filers incl. Zydus, Aurobindo, Dr Reddy's, Hetero, …' — cited to each ANDA number. GAP-safe;
nothing is fabricated (a drug openFDA does not list yields an empty record, never an invented name).

  doppler run -p dk-data-applications -c dev -- env CI_LIVE_UNIVERSE=1 python3 .ci/bin/genericfilers.py --all
"""
from __future__ import annotations
import json
import os
import re
import sys
import urllib.parse
import urllib.request

from . import ci_lib as L

KEY = os.environ.get("OPENFDA_API_KEY", "")
UA = os.environ.get("SEC_USER_AGENT") or os.environ.get("CI_USER_AGENT") or "dk admin@datakinetic.com"
PIN = L.ROOT / "run" / "enrichment" / "generic_filers.json"

# corporate suffixes / noise to strip so an applicant reads as a recognisable house name on a client surface
_SUFFIX = re.compile(
    r"\b(pharmaceuticals?|pharms?|pharma|laboratories|labs|laboratory|inc|llc|ltd|limited|corp|corporation|"
    r"co|company|group|holdings?|usa|us|gmbh|ag|sa|spa|plc|industries|international|intl|sciences?|"
    r"healthcare|health|therapeutics|biotech|generics?|r\s*&\s*d|private|pvt)\b\.?", re.I)
_STATUS_RANK = {"prescription": 0, "over-the-counter": 0, "none (tentative approval)": 1, "discontinued": 2}


def _get(url):
    return json.loads(urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": UA}), timeout=40).read().decode("utf-8", "replace"))


def _clean_applicant(name):
    """A long legal applicant ('DR REDDYS LABS INC', 'FOSUN WANBANG (JIANGSU) PHARMACEUTICAL GROUP CO.,')
    → a recognisable house name ('Dr Reddys', 'Fosun Wanbang'). Keeps the distinguishing tokens, drops the
    corporate-suffix noise; never invents — only trims what the register supplied."""
    n = re.sub(r"\(.*?\)", " ", name or "")                 # drop parenthetical locality
    n = _SUFFIX.sub(" ", n)
    n = re.sub(r"[.,]", " ", n)
    n = re.sub(r"\s+", " ", n).strip(" -·")
    n = " ".join(w.title() for w in n.split())              # title-case ('DR REDDYS'→'Dr Reddys', 'SUN'→'Sun')
    return n[:32]


def _status_label(statuses):
    """The most-advanced marketing status across an applicant's product rows (a filer with one Prescription
    line is 'marketed'; a Tentative Approval is a settlement-blocked Para-IV filer; else discontinued)."""
    best = min(statuses, key=lambda s: _STATUS_RANK.get((s or "").lower(), 1)) if statuses else ""
    low = (best or "").lower()
    if "tentative" in low:
        return "tentative approval"
    if low in ("prescription", "over-the-counter"):
        return "marketed"
    if "discontinued" in low:
        return "discontinued"
    return best.lower() or "filed"


def acquire(active_ingredient):
    """Named ANDA filers for an active ingredient, deduped by applicant + ranked (marketed → tentative →
    discontinued). Each carries its cited ANDA number + status. GAP-safe ([]); never fabricated."""
    ing = (active_ingredient or "").strip()
    if not ing:
        return []
    # apixaban-style single INN; for a combination keep the first active (the broad-label ANDA target)
    ing = re.split(r"[;/]| and ", ing)[0].strip().upper()
    q = urllib.parse.quote(f'products.active_ingredients.name:"{ing}" AND application_number:ANDA*')
    url = f"https://api.fda.gov/drug/drugsfda.json?search={q}&limit=100" + (f"&api_key={KEY}" if KEY else "")
    try:
        data = _get(url)
    except Exception:
        return []
    by_appl: dict = {}
    for r in data.get("results", []):
        anda = (r.get("application_number") or "").strip()
        appl = _clean_applicant(r.get("sponsor_name") or "")
        if not appl or not anda.startswith("ANDA"):
            continue
        statuses = [p.get("marketing_status") for p in (r.get("products") or [])]
        rec = by_appl.setdefault(appl.lower(), {"applicant": appl, "andas": [], "_status": []})
        rec["andas"].append(anda)
        rec["_status"] += statuses
    out = []
    for rec in by_appl.values():
        out.append({"applicant": rec["applicant"], "anda": sorted(rec["andas"])[0],
                    "n_andas": len(set(rec["andas"])), "status": _status_label(rec["_status"])})
    out.sort(key=lambda x: (_STATUS_RANK.get({"marketed": "prescription", "tentative approval": "none (tentative approval)",
                                               "discontinued": "discontinued"}.get(x["status"], x["status"]), 1),
                            x["applicant"]))
    return out


def load_pinned():
    return L.read_json(PIN) if PIN.exists() else {}


def record_for(named, ingredient):
    """The pinned record shape: the named filers + a one-line summary + the cited source."""
    if not named:
        return None
    names = ", ".join(d["applicant"] for d in named[:8])
    extra = f" + {len(named) - 8} more" if len(named) > 8 else ""
    return {"count": len(named), "named": named,
            "summary": f"{len(named)} named ANDA filer(s) on record: {names}{extra}",
            "source": "openFDA Drugs@FDA register (ANDA applicants by active ingredient)"}


def enrich_universe(path):
    """Acquire + pin the named ANDA filers for every small-molecule cliff drug that has a filer count but no
    names yet. Incremental (skips a target already pinned); one openFDA call per distinct active ingredient."""
    from . import stages
    uni = L.read_json(path)
    mols = uni.get("molecules", [])
    pin = load_pinned()
    by_ingr: dict = {}
    for m in mols:
        if m.get("modality") == "biologic":                 # biologics face biosimilars (Purple Book), not ANDAs
            continue
        if m.get("segment", "cliff") != "cliff":
            continue
        tid = stages._tid(m)
        if tid in pin:                                       # already acquired (incremental)
            continue
        ingr = (m.get("molecule") or "").strip().lower()
        if ingr:
            by_ingr.setdefault(ingr, []).append(tid)
    print(f"genericfilers: {sum(len(v) for v in by_ingr.values())} drugs across {len(by_ingr)} ingredients to name.", flush=True)
    done = 0
    for i, (ingr, tids) in enumerate(sorted(by_ingr.items())):
        named = acquire(ingr)
        rec = record_for(named, ingr)
        for tid in tids:
            pin[tid] = rec or {"count": 0, "named": [], "summary": None, "source": None}
        if rec:
            done += 1
        if (i + 1) % 20 == 0 or rec:
            print(f"  [{i+1}/{len(by_ingr)}] {ingr}: {rec['count'] if rec else 0} named"
                  + (f" (e.g. {named[0]['applicant']}, {named[0]['status']})" if named else ""), flush=True)
        L.write_json(PIN, pin)
    print(f"genericfilers: {done} ingredients with named filers → pinned to {PIN.name}.")
    return pin


if __name__ == "__main__":
    if "--all" in sys.argv:
        enrich_universe(L.ROOT / "run" / "discovered" / "universe.pipeline.json")
    else:
        ing = sys.argv[1] if len(sys.argv) > 1 else "apixaban"
        named = acquire(ing)
        print(json.dumps(record_for(named, ing), indent=1))
