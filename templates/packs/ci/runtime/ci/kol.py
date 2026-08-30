"""kol.py — live KOL discovery from ClinicalTrials.gov trial officials (T084, forks KOL-AZ).

For an indication, the people running its Ph2/3 trials ARE the KOLs to talk to. CT.gov v2
exposes each trial's overallOfficials (name, affiliation, role); aggregating across the
condition's trials gives real, named investigators ranked by trial-PI activity — the
strongest who-to-approach signal (KOL-AZ v5). Each cited by NCT.

Bibliometrics (h-index, pub count) are NOT in CT.gov, so each named KOL is enriched against the
free OpenAlex Authors API (name + institution): on a CONSERVATIVE, disambiguated match we fill a
real h-index, i10-indexed pub count and institution country (bibliometrics="OpenAlex", cited by
author id). No confident match → the fields stay 0 / None = honest GAP (never fabricated), and the
influence tier falls back to active-trial count alone. When the h-index is real it feeds the tier
alongside active-trial count. Runs in the live acquisition path (discover.py); the deterministic
people stage just reads the result.

  doppler run -p 01-data-kinetic-platform -c dev -- python3 .ci/bin/kol.py "atrial fibrillation"
"""
from __future__ import annotations
import json
import os
import re
import time
import urllib.parse
import urllib.request

UA = os.environ.get("SEC_USER_AGENT", "dk admin@datakinetic.com")
CT = "https://clinicaltrials.gov/api/v2/studies"
# OpenAlex Authors API — free, no key. Polite mailto per their etiquette so we stay in the fast pool.
OPENALEX = "https://api.openalex.org/authors"
OPENALEX_MAILTO = os.environ.get("OPENALEX_MAILTO", "admin@datakinetic.com")
# concept (research-field) tokens that mark a candidate as a clinical investigator — used to accept an
# OpenAlex author whose INSTITUTION we can't string-match but whose top fields are clearly medical.
_CLINICAL_CONCEPTS = ("medicine", "oncology", "immunology", "cancer", "surgery", "internal medicine",
                      "pathology", "pharmacology", "cardiology", "hematology", "neurology", "urology",
                      "gastroenterology", "endocrinology", "radiology", "biology", "immune system",
                      "disease", "clinical", "virology", "infectious")
# generic institution words that must NOT count as an institution "overlap" on their own — every
# hospital/university shares them, so matching on "institute"/"university" alone is a false positive.
_INST_STOP = {"university", "universite", "universita", "hospital", "hospitalier", "clinic", "clinical",
              "institut", "institute", "center", "centre", "medical", "medicine", "school", "college",
              "department", "division", "national", "general", "health", "research", "cancer", "system",
              "foundation", "academic", "comprehensive", "memorial", "trust", "faculty", "saint", "city"}
_OK = {"RECRUITING", "ACTIVE_NOT_RECRUITING", "ENROLLING_BY_INVITATION", "NOT_YET_RECRUITING", "COMPLETED"}
_MODS = ("identificationModule", "statusModule", "designModule", "contactsLocationsModule", "armsInterventionsModule")
_ROLE = {"PRINCIPAL_INVESTIGATOR": "Principal Investigator", "STUDY_CHAIR": "Study Chair",
         "STUDY_DIRECTOR": "Study Director"}
# CT.gov often lists the sponsor itself as "Study Director" — these are orgs, not KOLs.
_ORG = ("inc", "ltd", "llc", "gmbh", "corp", "pharmaceutical", "pharma", "sponsor", "monitor",
        "therapeutics", "biotech", "laboratories", "sciences", " ag", " sa", "plc", "company",
        "roche", "bristol", "myers", "squibb", "novartis", "pfizer", "merck", "astrazeneca", "amgen")
# company-marker tokens that mark an AFFILIATION as a pharma/biotech employer (not an academic/hospital
# site). Reuses the _ORG markers + a few that are too common as surname fragments to live in _ORG (a
# person can be surnamed "Roche"/"Merck", but no clinician's *affiliation* is bare "biopharma"/"oncology
# inc"). Industry medical monitors / CRO contacts get caught here, not in the name filter.
_AFFIL_COMPANY = ("inc", "ltd", "llc", "gmbh", "corp", "pharmaceutical", "pharma", "biopharma",
                  "therapeutics", "biotech", "biosciences", "laboratories", " labs", "sciences",
                  " ag", " sa", "plc", " co.", "company", "sponsor", "monitor", "clinical research org",
                  "cro", "contract research", "genentech")
# AFFILIATION fragments that prove an ACADEMIC / HOSPITAL site (a real KOL) — these override the company
# markers, so e.g. "University of X, Dept of Oncology Sciences" is NOT misread as a company.
_ACADEMIC = ("universit", "hospital", "clinic", "school of medicine", "medical center",
             "medical centre", "cancer center", "cancer centre", "institute of", "college",
             "academ", "health system", "foundation trust", "nhs", "klinik", "hôpital", "hopital",
             "centre hospitalier", "national cancer", "cancer institute", "comprehensive cancer",
             "memorial", "polyclinic", "faculty of medicine", "department of")
# major pharma/biotech employers — anyone whose affiliation names one of these is HARD-excluded as a
# competitor-employed contact, regardless of role. (Generic marker list; the target's own company name
# is added at call time.)
_PHARMA_COS = ("astrazeneca", "abbvie", "bristol", "myers", "squibb", "novartis", "pfizer", "merck",
               "msd", "amgen", "roche", "genentech", "sanofi", "gsk", "glaxosmithkline", "bayer",
               "boehringer", "novo nordisk", "takeda", "gilead", "regeneron", "biogen", "lilly",
               "eli lilly", "johnson & johnson", "janssen", "moderna", "biontech", "vertex", "teva",
               "ucb", "alkermes", "jazz pharma", "daiichi", "astellas", "eisai", "kyowa", "incyte",
               "seagen", "nextcure", "exelixis", "bristol-myers", "abbott")


# generic non-name tokens that, when present in a CT.gov "name", mark it as an org/desk label rather
# than a person (e.g. "Study Team", "Medical Information"). Kept lean; _ORG already covers corp suffixes.
_GENERIC = ("study team", "study director", "medical information", "clinical trial", "trial information",
            "contact", "department", "office", "group", "team", "committee", "registry", "call center",
            "hotline", "recruitment", "coordinator", "manager", "unknown", "n/a")


def _norm(s):
    return re.sub(r"[^a-z]", "", (s or "").lower())


def _name_tokens(name):
    """Lowercase 2+ char alpha tokens of a personal name, ignoring 1-char initials (so 'Steven A.
    Rosenberg' -> {'steven','rosenberg'}); used for a conservative surname/first-name match."""
    return {t for t in re.findall(r"[a-z]{2,}", (name or "").lower())}


def _openalex_fetch(name):
    """Raw OpenAlex Authors search JSON for a name, or {} on any error (GAP-safe). Uses the harness
    netcache when CI_CACHE_DIR is set; otherwise a plain urllib GET with a UA + timeout."""
    url = (OPENALEX + "?search=" + urllib.parse.quote(name or "") +
           "&per-page=5&mailto=" + urllib.parse.quote(OPENALEX_MAILTO))

    def go():
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        return urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "replace")

    try:
        try:
            from . import netcache
            body = netcache.get(url, go)
        except ImportError:
            body = go()
        time.sleep(0.1)                                            # polite pacing between authors
        return json.loads(body) if body else {}
    except Exception:
        return {}


def _openalex_match(name, institution):
    """Disambiguate OpenAlex candidates for a (name, institution) KOL and return real bibliometrics, or
    None to KEEP THE GAP. Conservative anti-hallucination rule: accept a candidate ONLY if its name
    closely matches (every 2+char token of our KOL name appears in the candidate's name) AND either its
    last-known institution overlaps the KOL's institution OR its top research concepts are clinically
    relevant. Among accepted candidates, institution-overlap matches win; ties break on works_count."""
    data = _openalex_fetch(name)
    results = data.get("results") or []
    if not results:
        return None
    want_name = _name_tokens(name)
    if not want_name:
        return None
    want_inst = {t for t in re.findall(r"[a-z]{4,}", (institution or "").lower())} - _INST_STOP
    best = None
    for a in results:
        cand_name = _name_tokens(a.get("display_name"))
        if not want_name.issubset(cand_name):                     # name must closely match (no guessing)
            continue
        insts = a.get("last_known_institutions") or []
        inst_text = " ".join((i.get("display_name") or "").lower() for i in insts)
        inst_tokens = {t for t in re.findall(r"[a-z]{4,}", inst_text)} - _INST_STOP
        inst_overlap = bool(want_inst & inst_tokens)
        concepts = " ".join((c.get("display_name") or "").lower() for c in (a.get("x_concepts") or [])[:6])
        clinical = any(c in concepts for c in _CLINICAL_CONCEPTS)
        if not (inst_overlap or clinical):                        # need institution OR clinical-field proof
            continue
        stats = a.get("summary_stats") or {}
        h = stats.get("h_index")
        if h is None:
            continue
        country = None
        for i in insts:
            if i.get("country_code"):
                country = i["country_code"]
                break
        cand = {
            "h_index": int(h),
            # i10_index = works with >=10 citations — the more honest "substantive/relevant pubs" proxy
            # than raw works_count (which counts every minor item), so we report it and label it as such.
            "relevant_pubs": int(stats.get("i10_index") or 0),
            "works_count": int(a.get("works_count") or 0),
            "country": country,
            "author_id": (a.get("id") or "").rsplit("/", 1)[-1],
            "_inst_overlap": inst_overlap,
        }
        # prefer an institution-confirmed match; otherwise the highest-h clinical match.
        if best is None or (cand["_inst_overlap"], cand["h_index"]) > (best["_inst_overlap"], best["h_index"]):
            best = cand
    return best


def _is_person(name, company=None):
    name = name or ""
    low = name.lower()
    if any(ch.isdigit() for ch in name) or len(name) > 45:     # phone-desk "names" carry digits
        return False
    if any(tok in low for tok in _ORG) or any(g in low for g in _GENERIC):
        return False
    if company and _norm(company) and _norm(company) in _norm(name):
        return False
    return len(re.findall(r"[A-Za-z]{2,}", name)) >= 2          # at least first + last name


def _is_competitor_affil(aff, blocked=()):
    """True if an AFFILIATION names the target's own company or a known pharma/biotech competitor — a
    competitor-employed contact (medical monitor / industry PI), NOT an independent KOL. HARD exclusion."""
    low = (aff or "").lower()
    if not low:
        return False
    for co in tuple(_PHARMA_COS) + tuple(blocked):
        if co and co in low:
            return True
    return False


def _is_company_affil(aff):
    """True if an AFFILIATION resolves to a pharma/biotech/CRO EMPLOYER rather than an academic/hospital
    site. Academic markers win ties (a university dept can read 'Sciences'), so only non-academic strings
    bearing a company marker are dropped. Empty/unknown affiliation is NOT treated as a company (kept)."""
    low = (aff or "").lower()
    if not low:
        return False
    if any(a in low for a in _ACADEMIC):                        # university / hospital / institute → KOL
        return False
    return any(tok in low for tok in _AFFIL_COMPANY)


def _ct(condition, molecule=None, n=100):
    fields = ",".join("protocolSection." + m for m in _MODS)
    # CONSTRAIN to trials whose INTERVENTION is the molecule — not just the same condition. Matching by
    # condition alone surfaced PIs of OTHER drugs' (minocycline, paliperidone, aripiprazole) and even non-drug
    # trials as this molecule's 'clinical KOLs' — fabrication-adjacent on a client call (audit). When no
    # molecule is supplied, fall back to the condition-only pull (the prior behaviour).
    url = (CT + "?query.cond=" + urllib.parse.quote(condition) +
           (("&query.intr=" + urllib.parse.quote(molecule)) if molecule else "") +
           "&filter.advanced=" + urllib.parse.quote("AREA[Phase](PHASE2 OR PHASE3)") +
           "&pageSize=" + str(n) + "&fields=" + fields)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read()).get("studies", [])


def _names_molecule(ps, molecule):
    """True if the study's interventions actually name the molecule (a server-side query.intr can still be
    fuzzy) — the post-filter that guarantees a surfaced KOL is THIS drug's investigator, not a same-condition
    trial of a different drug. True when no molecule is supplied (condition-only fallback)."""
    if not molecule:
        return True
    mn = _norm(molecule)
    iv = ps.get("armsInterventionsModule", {}).get("interventions", [])
    blob = _norm(" ".join((i.get("name") or "") + " " + " ".join(i.get("otherNames") or []) for i in iv))
    return mn in blob or any(t in blob for t in mn.split() if len(t) >= 5)


def kols_for(condition, limit=5, company=None, molecule=None):
    """Top trial-active KOLs for THIS molecule in an indication, in the people-stage shape. GAP-safe ([]).
    Constrained to trials whose intervention is the molecule (not just the same condition) so a surfaced KOL
    is genuinely this drug's investigator."""
    if not condition:
        return []
    try:
        studies = _ct(condition, molecule)
    except Exception:
        return []
    # hard-block the target's OWN company by its name tokens (so a target-employed PI is excluded even if
    # the company isn't in the static _PHARMA_COS list); 2+ char alpha tokens only, drops "the/inc/co".
    blocked = tuple(t for t in re.findall(r"[a-z]{3,}", (company or "").lower())
                    if t not in ("inc", "corp", "company", "the", "ltd", "llc", "plc", "and", "pharmaceuticals", "pharma"))
    by = {}
    for s in studies:
        ps = s.get("protocolSection", {})
        status = ps.get("statusModule", {}).get("overallStatus", "")
        phases = ps.get("designModule", {}).get("phases", [])
        if status not in _OK or not any(p in ("PHASE2", "PHASE3") for p in phases):
            continue
        if not _names_molecule(ps, molecule):                   # the trial must actually study THIS drug
            continue
        nct = ps.get("identificationModule", {}).get("nctId", "")
        for off in ps.get("contactsLocationsModule", {}).get("overallOfficials", []):
            name = (off.get("name") or "").strip()
            aff = (off.get("affiliation") or "").strip()
            if not name or not _is_person(name, company):
                continue
            if _norm(name) and _norm(name) in _norm(aff):       # name == its own org → the org itself
                continue
            # AFFILIATION gate (T084 fix): drop industry medical-monitors / CRO contacts and HARD-exclude
            # anyone employed by the target company or a known competitor — keep only academic/hospital PIs.
            if _is_competitor_affil(aff, blocked) or _is_company_affil(aff):
                continue
            # A "Study Director" is a sponsor/CRO role by CT.gov convention; keep one ONLY with a clear
            # academic/hospital affiliation — else it is a sponsor employee (e.g. 'Jocelyn Tabora (Ardelyx)'),
            # not an independent KOL, and must not be surfaced in people.json.
            if off.get("role") == "STUDY_DIRECTOR" and not any(a in aff.lower() for a in _ACADEMIC):
                continue
            k = _norm(name)
            rec = by.setdefault(k, {"name": name, "institution": aff,
                                    "role": _ROLE.get(off.get("role", ""), "Investigator"), "trials": set()})
            rec["trials"].add(nct)
            if not rec["institution"] and off.get("affiliation"):
                rec["institution"] = off["affiliation"].strip()
    # rank by observed active-trial count FIRST, then enrich only the top `limit` from OpenAlex (one
    # polite API call per KOL — no point querying investigators who won't make the cut).
    ranked = sorted(by.values(), key=lambda r: -len(r["trials"]))[:limit]
    people = []
    for rec in ranked:
        n = len(rec["trials"])
        nct = sorted(rec["trials"])
        # GAP-fill bibliometrics from OpenAlex (name + institution). Returns None when no confident match
        # → we KEEP THE GAP rather than guess. Any network/parse error already yields None upstream.
        bib = _openalex_match(rec["name"], rec["institution"])
        ct_src = f"ClinicalTrials.gov {nct[0]}" + (f" (+{n - 1} more)" if n > 1 else "")
        if bib:
            # REAL bibliometrics. influence may now incorporate the h-index (a genuine impact signal)
            # alongside active-trial count: a high h-index OR multiple active trials → top tiers.
            h = bib["h_index"]
            tier = ("Critical" if (h >= 60 or n >= 3) else
                    "High" if (h >= 25 or n == 2) else "Med")
            people.append({
                "name": rec["name"], "institution": rec["institution"] or "(not disclosed)",
                "country": bib["country"], "role": rec["role"],
                "influence": tier,
                "influence_basis": f"h-index {h} (OpenAlex) + {n} active trial(s)",
                "h_index": h,
                # mibc_pubs = i10-indexed (>=10 citations) works — an honest "substantive pubs" proxy.
                "mibc_pubs": bib["relevant_pubs"], "active_trials": n,
                "bibliometrics": "OpenAlex",                      # real, cited (see source)
                "source": ct_src + f"; OpenAlex {bib['author_id']} (h-index, i10={bib['relevant_pubs']}, works={bib['works_count']})",
            })
        else:
            # HONEST GAP fallback: no confident OpenAlex match → tier INFERRED FROM ACTIVE-TRIAL COUNT
            # only (never assert impact off a bibliometric we don't have). h_index/mibc_pubs stay 0
            # (numeric, arithmetic-safe), flagged as unmeasured; country has no real value → None.
            tier = "Critical" if n >= 3 else "High" if n == 2 else "Med"
            people.append({
                "name": rec["name"], "institution": rec["institution"] or "(not disclosed)",
                "country": None, "role": rec["role"],            # country unresolved = GAP
                "influence": tier,
                "influence_basis": f"inferred from {n} active trial(s); bibliometrics unavailable (no OpenAlex match)",
                "h_index": 0, "mibc_pubs": 0, "active_trials": n,
                "bibliometrics": "GAP",                          # explicit: h_index/pubs unmeasured, not a real 0
                "source": ct_src,
            })
    people.sort(key=lambda p: (-p["h_index"], -p["active_trials"]))
    return people[:limit]


if __name__ == "__main__":
    import sys
    for p in kols_for(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 5):
        print(f"  {p['name']:28} {p['role']:22} trials={p['active_trials']} {p['influence']:8} | "
              f"{p['institution'][:30]} | {p['influence_basis']} | {p['source']}")
