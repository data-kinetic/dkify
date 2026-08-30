"""intel.py — successor + competitor detection via ClinicalTrials.gov v2 (T010/T011).

For an at-risk molecule (+ its indication + originator company), find active Ph2/3 trials in the
same condition and split the interventions into:
  - SUCCESSOR: same sponsor as the originator (the company's own next-gen).
  - COMPETITOR: a rival sponsor (the pipeline forming against the drug).
Each cited (NCT id, sponsor, phase). The generic-count (Orange Book ANDA) stays a separate signal.

[SECRT]: declared UA from SEC_USER_AGENT.
"""
from __future__ import annotations
import json
import os
import re
import urllib.parse
import urllib.request

UA = os.environ.get("SEC_USER_AGENT", "dk admin@datakinetic.com")
CT = "https://clinicaltrials.gov/api/v2/studies"
# Ph2/3 in the condition by another sponsor IS the competitor signal — include completed (imminent).
_OK = {"RECRUITING", "ACTIVE_NOT_RECRUITING", "ENROLLING_BY_INVITATION", "NOT_YET_RECRUITING", "COMPLETED"}
_MODS = ("identificationModule", "statusModule", "designModule",
         "sponsorCollaboratorsModule", "armsInterventionsModule")


# common comparators / regimen backbones — interventions, but not "competitors" to the drug
_BACKBONE = {"placebo", "dexamethasone", "methotrexate", "prednisone", "prednisolone",
             "cyclophosphamide", "ramipril", "aspirin", "dapt", "orthonovum135", "warfarin",
             "carboplatin", "cisplatin", "paclitaxel", "folicacid", "vitamin", "saline"}


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _clean_drug(name):
    """Base drug name from a CT.gov intervention label, or None to drop it.
    Drops multi-drug comparator arms ('X or Y or Z'); strips dose/frequency/formulation so
    'Rivaroxaban 10 mg qd' and 'Rivaroxaban 15 mg qd' collapse to one 'Rivaroxaban'."""
    n = (name or "").strip()
    if len(re.findall(r"\bor\b", n, re.I)) >= 1 and "(" not in n:   # combined comparator arm
        return None
    n = re.sub(r"[,(].*$", "", n)                                   # drop after comma / parenthesis
    n = re.sub(r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|µg|g|ml|units?|iu|%|mg/ml|mg/kg)\b.*", "", n, flags=re.I)
    n = re.sub(r"\b(?:qd|bid|tid|qid|once|twice|three times|daily|weekly|monthly|tablet|capsule|"
               r"injection|infusion|oral|iv|subcutaneous|sc|po|extended[- ]release|er|xr|sr)\b.*", "", n, flags=re.I)
    n = re.sub(r"\s+", " ", n).strip(" -·")
    return n or None


def _ct(condition, n=100):
    fields = ",".join("protocolSection." + m for m in _MODS)
    url = (CT + "?query.cond=" + urllib.parse.quote(condition) + "&pageSize=" + str(n) +
           "&fields=" + fields)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read()).get("studies", [])


# mechanistic-relevance via NIH RxClass ATC: a real competitor shares the index drug's ATC
# therapeutic subgroup (level-2, e.g. anticoagulant B01 vs antiarrhythmic C01 vs beta-blocker C07).
# Authoritative + keyless; the openFDA label's pharm_class is too often absent to rely on.
_ATC = "https://rxnav.nlm.nih.gov/REST/rxclass/class/byDrugName.json"
_ATC_CACHE: dict = {}


def _atc_groups(name):
    """ATC level-2 groups (e.g. {'B01'}) for a drug. Cached; GAP-safe (empty set)."""
    k = _norm(name)
    if k in _ATC_CACHE:
        return _ATC_CACHE[k]
    g = set()
    try:
        url = _ATC + "?drugName=" + urllib.parse.quote(name) + "&relaSource=ATC"
        data = json.loads(urllib.request.urlopen(
            urllib.request.Request(url, headers={"User-Agent": UA}), timeout=15).read())
        for i in data.get("rxclassDrugInfoList", {}).get("rxclassDrugInfo", []):
            cid = i.get("rxclassMinConceptItem", {}).get("classId", "")
            if cid:
                g.add(cid[:3])
    except Exception:
        pass
    _ATC_CACHE[k] = g
    return g


def _relevant(comp_name, index_groups):
    """True if the competitor shares the index drug's ATC subgroup. Unknown index group or an
    unresolvable (e.g. pipeline-code) competitor → True (benefit of the doubt — never drop a real
    future threat); a resolvable, non-overlapping ATC group → False (demote, don't delete)."""
    if not index_groups:
        return True
    cg = _atc_groups(comp_name)
    if not cg:
        return True
    return bool(index_groups & cg)


def successors_competitors(molecule, condition, company, index_class=None):
    """Returns (successors, competitors) — lists of cited intervention records. GAP-safe.
    Competitors in a different ATC subgroup than the index drug are demoted to threat L."""
    if not condition:
        return [], []
    try:
        studies = _ct(condition)
    except Exception:
        return [], []
    cn, mn = _norm(company), _norm(molecule)
    idx_groups = _atc_groups(molecule)                       # the index drug's ATC subgroup(s)
    succ, comp = {}, {}
    for s in studies:
        ps = s.get("protocolSection", {})
        status = ps.get("statusModule", {}).get("overallStatus", "")
        phases = ps.get("designModule", {}).get("phases", [])
        if status not in _OK or not any(p in ("PHASE2", "PHASE3") for p in phases):
            continue
        nct = ps.get("identificationModule", {}).get("nctId", "")
        sponsor = ps.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {}).get("name", "")
        ivs = ps.get("armsInterventionsModule", {}).get("interventions", [])
        ph = "/".join(p.replace("PHASE", "Ph") for p in phases)
        for iv in ivs:
            if iv.get("type") != "DRUG":
                continue
            name = _clean_drug(iv.get("name", ""))                    # normalize + drop combined arms
            if not name:
                continue
            ivn = _norm(name)
            if not ivn or (mn and mn in ivn) or ivn in _BACKBONE or any(b in ivn for b in _BACKBONE):
                continue                                              # skip self + comparator backbones
            rec = {"molecule": name[:50], "sponsor": sponsor, "phase": ph, "nct": nct,
                   "source": f"ClinicalTrials.gov {nct}"}
            same = bool(cn) and (cn in _norm(sponsor) or _norm(sponsor) in cn)
            if same:                                              # originator's own next-gen
                rec["threat"] = "H" if "Ph3" in ph else "M"
                succ.setdefault(ivn, rec)
            else:
                rel = _relevant(name, idx_groups)
                rec["relevance"] = "relevant" if rel else "adjacent (different class)"
                rec["threat"] = ("H" if "Ph3" in ph else "M") if rel else "L"
                comp.setdefault(ivn, rec)
    # rank relevant competitors ahead of adjacent ones, then by phase
    co = sorted(comp.values(), key=lambda c: (c["threat"] == "L", c["threat"] != "H"))
    return list(succ.values())[:5], co[:6]


if __name__ == "__main__":
    import sys
    mol, cond, comp = sys.argv[1], sys.argv[2], sys.argv[3]
    su, co = successors_competitors(mol, cond, comp)
    print(f"{mol} ({cond}) / {comp}")
    print(f"  SUCCESSORS ({len(su)}):", [s["molecule"] + " [" + s["nct"] + "]" for s in su])
    print(f"  COMPETITORS ({len(co)}):", [c["molecule"] + " (" + c["sponsor"][:18] + ") [" + c["nct"] + "]" for c in co])
