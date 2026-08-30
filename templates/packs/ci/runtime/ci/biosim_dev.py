"""biosim_dev.py — biosimilars IN DEVELOPMENT per reference biologic, from ClinicalTrials.gov (free, no key).

Fills the `biosimilars_in_development` GAP (87 biologics incl. Keytruda/Opdivo). The Purple Book only
carries APPROVED biosimilars; the PIPELINE lives in CT.gov as biosimilar PK/equivalence trials. A
"biosimilar in development" = a distinct NON-ORIGINATOR sponsor running a trial whose intervention/title
indicates a biosimilar of the reference INN. Conservative filter (a bare 'INN' trial by the originator is
NOT a biosimilar program). Cited to the CT.gov query; GAP if none.

Writes `.ci/run/enrichment/biosim_pipeline.json` keyed by target_id, consumed at the analysis layer
(`stages._inject_biosim`), so it lands on a normal run without re-baking discovery.

  CI_LIVE_UNIVERSE=1 doppler run -p dk-data-applications -c dev -- python3 .ci/bin/biosim_dev.py --all
"""
from __future__ import annotations
import concurrent.futures as _cf
import json
import re
import sys
import urllib.parse
import urllib.request

from . import ci_lib as L

CTGOV = "https://clinicaltrials.gov/api/v2/studies"
_BIOSIM_DEVELOPERS = re.compile(
    r"biocon|sandoz|celltrion|samsung bioepis|amgen|viatris|mylan|fresenius|coherus|"
    r"hikma|alvotech|stada|formycon|polpharma|dr\.? reddy|reddys|aurobindo|"
    r"henlius|bio-?thera|qilu|innovent|shanghai|hengrui|mabpharm|prestige|intas|reliance|"
    r"kashiv|lupin|zydus|biosimilar", re.I)
# a biosimilar candidate code (Bmab1800, ABP710, SB5, GP2017, PF-06439535, MSB11022, …) or the word.
_CANDIDATE = re.compile(r"\bbiosimilar\b|\b[A-Za-z]{1,5}-?\d{2,5}\b", re.I)


def _get(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "dk-ci/1.0 (research)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def biosimilars_in_dev(inn: str, originator: str | None = None) -> dict | None:
    """Distinct biosimilar-developer programs for `inn` in CT.gov, or None (GAP)."""
    q = urllib.parse.urlencode({
        "query.term": f"{inn} biosimilar", "pageSize": 100,
        "fields": ("protocolSection.identificationModule.briefTitle,"
                   "protocolSection.sponsorCollaboratorsModule.leadSponsor.name,"
                   "protocolSection.armsInterventionsModule.interventions,"
                   "protocolSection.designModule.phases,"
                   "protocolSection.statusModule.overallStatus")})
    try:
        d = _get(f"{CTGOV}?{q}")
    except Exception:
        return None
    orig = (originator or "").lower()
    progs = {}                                                # sponsor → {phases, status, candidate}
    for s in d.get("studies", []):
        ps = s.get("protocolSection", {})
        title = ps.get("identificationModule", {}).get("briefTitle", "") or ""
        spon = (ps.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {}) or {}).get("name", "") or ""
        intrs = " ".join(i.get("name", "") for i in
                         (ps.get("armsInterventionsModule", {}) or {}).get("interventions", []) or [])
        blob = f"{title} {intrs}"
        if orig and orig.split()[0] in spon.lower():          # originator's own trial → not a biosimilar program
            continue
        dev = bool(_BIOSIM_DEVELOPERS.search(spon))            # a known biosimilar developer is the lead
        mentions = bool(re.search(r"\bbiosimilar\b", blob, re.I))
        # count it as a program if a known developer runs a candidate-coded trial, OR any non-originator
        # trial that explicitly says "biosimilar" (the query already scoped to '<inn> biosimilar').
        if not ((dev and _CANDIDATE.search(blob)) or mentions):
            continue
        phases = (ps.get("designModule", {}) or {}).get("phases", []) or []
        st = (ps.get("statusModule", {}) or {}).get("overallStatus", "")
        rec = progs.setdefault(spon, {"phases": set(), "status": st})
        rec["phases"].update(phases)
    if not progs:
        return None
    return {"biosimilars_in_development": len(progs),
            "sponsors": sorted(progs)[:8],
            "phases": sorted({p for r in progs.values() for p in r["phases"]}),
            "source": f"ClinicalTrials.gov — '{inn} biosimilar' ({len(progs)} distinct developer programs)",
            "label": "ATTRIBUTED"}


def enrich(workers=8, only=None):
    ao = L.PROJECT / L.load_config()["paths"]["analysis_out"]
    T = L.read_json(ao / "targets.json")
    pin_path = L.ROOT / "run" / "enrichment" / "biosim_pipeline.json"
    pin = L.read_json(pin_path) if pin_path.exists() else {}
    todo = [t for t in T if (t.get("modality") or "").lower() == "biologic"
            and t["target_id"] not in pin and t.get("biosimilars_in_development") is None
            and not t.get("biosimilars_on_market") and (only is None or t["target_id"] in only)]
    print(f"biosim_dev: {len(todo)} biologics missing pipeline (·{workers} concurrent CT.gov).", flush=True)
    done = 0

    def _one(t):
        try:
            return t, biosimilars_in_dev(t.get("molecule") or t["brand"], t.get("company"))
        except Exception:
            return t, None

    with _cf.ThreadPoolExecutor(max_workers=workers) as ex:
        for i, (t, r) in enumerate(ex.map(_one, todo)):
            if r:
                pin[t["target_id"]] = r
                done += 1
                L.write_json(pin_path, pin)
            if r or (i + 1) % 20 == 0:
                print(f"  [{i+1}/{len(todo)}] {t['target_id']}: "
                      + (f"{r['biosimilars_in_development']} in dev ({', '.join(r['sponsors'][:3])})" if r else "GAP"), flush=True)
    print(f"biosim_dev: +{done} biologics now carry a cited biosimilar pipeline → {len(pin)} total.")
    return pin


if __name__ == "__main__":
    if "--all" in sys.argv:
        w = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 8
        enrich(workers=w)
    else:
        inn = sys.argv[1]
        print(json.dumps(biosimilars_in_dev(inn, sys.argv[2] if len(sys.argv) > 2 else None), indent=1))
