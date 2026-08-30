"""biologics.py — biologic LOE + BIOSIMILAR awareness via openFDA BLA / Purple Book (T082).

Biologics aren't in the Orange Book; their loss of exclusivity is the 12-year reference-product
exclusivity from the original BLA approval (BPCIA §351(k)) — the EARLIEST date a biosimilar may be
APPROVED. openFDA's drugsfda endpoint exposes every BLA (reference + biosimilar) with its approval
date and its INN; FDA mandates a 4-letter suffix on biosimilars (adalimumab-atto), so we can map
each approved biosimilar back to its reference product and COUNT it.

That gives the harness real biosimilar awareness (it previously counted zero biosimilars for every
biologic), and lets us split biologics into two segments:

  • cliff-defense  — reference biologic, 12y exclusivity in the window, NO biosimilar approved yet
                     (under BPCIA an in-window biologic legally cannot have one). The biosimilar
                     count here = developers in DEVELOPMENT (filled later by the CT.gov enricher).
  • retention      — reference biologic that ALREADY has ≥1 approved biosimilar on market (its 12y
                     lapsed in the past). Erosion is real, not projected: count + first-entry date
                     are cited from openFDA. The play is harvest / loyalty retention / next-gen switch,
                     not defend-the-cliff. `segment: "retention"`, loe is past (clamped to 0).

Keyless (OPENFDA_API_KEY optional). GAP-safe.

  doppler run -p dk-data-applications -c dev -- python3 .ci/bin/biologics.py            # both segments
  doppler run -p dk-data-applications -c dev -- python3 .ci/bin/biologics.py --retention # post-LOE only
"""
from __future__ import annotations
import datetime
import json
import os
import re
import sys
import urllib.parse
import urllib.request

def _as_of_date():
    """The pipeline's PINNED as_of reference (reproducible; NEVER date.today()) — the SAME pinned month
    small molecules use via L.months_to_date. Sourced the same way the rest of the pipeline sources it
    (ci_lib.as_of over the project config). Returns a date at the first of the pinned month."""
    try:
        from . import ci_lib as L
        ref = L.as_of(L.load_config())                   # 'YYYY-MM-..' (pinned; default 2026-06-01)
        return datetime.date(int(ref[:4]), int(ref[5:7]), 1)
    except Exception:
        return datetime.date(2026, 6, 1)                 # pinned fallback (matches ci_lib.as_of default)


AS_OF = _as_of_date()                                    # pinned reference month — replaces wall-clock TODAY
KEY = os.environ.get("OPENFDA_API_KEY")
_SUFFIX = re.compile(r"-[a-z]{4}$")                       # FDA biosimilar 4-letter suffix (e.g. -atto)


def _exclusivity_years():
    """BPCIA exclusivity years from the capability manifest (capabilities.yaml), default 12."""
    try:
        from . import ci_lib as L
        for mod in L.load_capabilities().get("modalities", []):
            if mod.get("id") == "biologic" and mod.get("basis") == "approval_plus_years":
                return int(mod.get("exclusivity_years", 12))
    except Exception:
        pass
    return 12


def _get(url):
    if KEY:
        url += ("&" if "?" in url else "?") + "api_key=" + KEY
    return json.loads(urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": "dk admin@datakinetic.com"}), timeout=40).read())


def _base_inn(generic):
    """Strip a biosimilar's 4-letter suffix (ustekinumab-auub → ustekinumab) to the reference INN."""
    g = (generic or "").lower().split(",")[0].strip()
    return _SUFFIX.sub("", g)


BIOSIM_GAP_YEARS = 8     # a true biosimilar is approved ≥8y after the reference (BPCIA forces ≥12y);
#                          a suffixed ORIGINATOR variant (lecanemab-irmb) is same-era → not a biosimilar.


def _ref_and_biosims(products):
    """Given all approved BLA products that share a base INN, split into (reference, biosimilars).
    Reference = earliest original approval. A biosimilar carries the FDA suffix AND is approved ≥8y
    after the reference (so a same-era suffixed originator is NOT mistaken for a biosimilar)."""
    products = sorted(products, key=lambda p: p["appr"])
    ref = products[0]
    biosims = [p for p in products[1:]
               if p["suffix"] and (p["appr"].year - ref["appr"].year) >= BIOSIM_GAP_YEARS
               and _norm_sponsor(p["sponsor"]) != _norm_sponsor(ref["sponsor"])]
    return ref, biosims


def _norm_sponsor(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())[:10]


def scan_blas(page_cap=30):
    """Scan openFDA BLAs once → per base-INN, the list of approved products (reference + any
    biosimilars), each with approval date / sponsor / suffix flag. Classification is deferred to
    _ref_and_biosims so the approval-gap rule can separate true biosimilars from suffixed originators."""
    by_inn: dict = {}      # base inn → [ {appr, brand, sponsor, bla, suffix} ]
    for skip in range(0, page_cap * 100, 100):
        url = ("https://api.fda.gov/drug/drugsfda.json?search="
               + urllib.parse.quote("openfda.application_number:BLA*") + f"&limit=100&skip={skip}")
        try:
            results = _get(url).get("results", [])
        except Exception:
            break
        if not results:
            break
        for r in results:
            of = r.get("openfda", {})
            gen = (of.get("generic_name") or [""])[0]
            brand = (of.get("brand_name") or [""])[0]
            if not gen or not brand:
                continue
            orig = [s for s in r.get("submissions", []) if s.get("submission_type") == "ORIG"
                    and s.get("submission_status") == "AP" and s.get("submission_status_date")]
            if not orig:
                continue
            appr = min(s["submission_status_date"] for s in orig)
            try:
                d = datetime.date(int(appr[:4]), int(appr[4:6]), int(appr[6:8]))
            except ValueError:
                continue
            g = (gen or "").lower().split(",")[0].strip()
            by_inn.setdefault(_base_inn(gen), []).append(
                {"appr": d, "brand": brand.title(), "sponsor": r.get("sponsor_name", ""),
                 "bla": r.get("application_number", ""), "suffix": bool(_SUFFIX.search(g))})
    refs, biosims = {}, {}
    for inn, prods in by_inn.items():
        ref, bs = _ref_and_biosims(prods)
        refs[inn] = ref
        if bs:
            biosims[inn] = bs
    return refs, biosims


def first_us_biosimilar(inn):
    """TARGETED Purple Book lookup (GAP-1): for ONE reference biologic's INN, query openFDA's BLA
    set directly (openfda.generic_name:"<inn>") and return (first_biosimilar_date, biosimilar_count).

    The bulk scan_blas() page-walk only sets first_biosimilar where BOTH the reference and ≥1 biosimilar
    happen to land in the scanned pages, so most biologics came back None. This per-INN query pulls the
    reference AND every suffixed biosimilar in one shot, so ANY biologic with an approved US biosimilar
    gets a cited first-approval date — not just the ~20 pre-classified retention drugs. A biologic with
    no approved biosimilar (e.g. Keytruda/pembrolizumab) correctly returns (None, 0). GAP-safe.

    Same classification rule as _ref_and_biosims: a real biosimilar carries the FDA 4-letter suffix,
    is approved ≥8y after the reference (BPCIA floor), and has a DIFFERENT sponsor — so a same-era
    suffixed originator is never mistaken for a biosimilar. The date is the APPROVAL date (not the
    settlement-gated US launch), consistent with how the rest of this module reports it."""
    key = _base_inn(inn)
    if not key:
        return None, 0
    url = ("https://api.fda.gov/drug/drugsfda.json?search="
           + urllib.parse.quote(f'openfda.generic_name:"{key}"') + "&limit=100")
    try:
        results = _get(url).get("results", [])
    except Exception:
        return None, 0
    prods = []
    for r in results:
        of = r.get("openfda", {})
        gen = (of.get("generic_name") or [""])[0]
        if not gen or _base_inn(gen) != key:              # must be the SAME reference INN (post-suffix)
            continue
        orig = [s for s in r.get("submissions", []) if s.get("submission_type") == "ORIG"
                and s.get("submission_status") == "AP" and s.get("submission_status_date")]
        if not orig:
            continue
        appr = min(s["submission_status_date"] for s in orig)
        try:
            d = datetime.date(int(appr[:4]), int(appr[4:6]), int(appr[6:8]))
        except ValueError:
            continue
        g = gen.lower().split(",")[0].strip()
        prods.append({"appr": d, "sponsor": r.get("sponsor_name", ""), "suffix": bool(_SUFFIX.search(g))})
    if not prods:
        return None, 0
    _ref, biosims = _ref_and_biosims(prods)
    if not biosims:
        return None, 0
    return min(b["appr"] for b in biosims), len(biosims)


def _row(rec, inn, loe, segment, biosim_count, first_biosim, years):
    from . import discover as D
    months = round((loe - AS_OF).days / 30.44)            # pinned as_of, NOT wall-clock (reproducible)
    tk, hq = D.map_company(rec["sponsor"])
    comps = []
    if biosim_count:
        # openFDA gives the biosimilar APPROVAL date, not its US market-entry (launch is gated by
        # patents/settlements and often years later — Humira biosimilars approved 2016, launched 2023).
        # So we say "approved {date}", never "on market since {date}", unless a launch date is known.
        comps = [{"comp_molecule": f"{biosim_count} biosimilar(s) approved",
                  "sponsor": "various", "phase": "Approved", "kind": "generic", "threat": "H",
                  "source": f"FDA Purple Book / openFDA — {biosim_count} approved biosimilar(s)"
                            + (f", first approved {first_biosim.isoformat()}" if first_biosim else "")}]
    src = (f"FDA Purple Book / openFDA {rec['bla']} approved {rec['appr'].isoformat()} + {years}y "
           f"reference-product exclusivity (BPCIA)")
    # BPCIA approval+{years}y is the EARLIEST a biosimilar may be APPROVED — NOT when it enters the market
    # (patents/settlements gate actual entry, typically years later). So a biologic cliff date is an
    # ESTIMATE / lower bound, never a CONFIRMED near-term cliff. loesettle overrides with the disclosed
    # 10-K exclusivity date where the company discloses one.
    loe_caveat = (f"biologic: {years}y BPCIA reference exclusivity from BLA approval is the EARLIEST a "
                  f"biosimilar may be APPROVED; actual US market entry is gated by patents/settlements and "
                  f"is typically later — this date is an estimated lower bound, not a confirmed cliff")
    loe_label = "ESTIMATED"
    # biosimilar STATUS string: openFDA gives the APPROVAL date, not the (often-later, settlement-gated)
    # US launch. We only have approval → say "approved", never "on market since" (which would imply launch).
    biosim_status = None
    if segment == "retention":
        # the first-biosimilar APPROVAL is the confirmed fact; actual US launch is unknown here, so the
        # label must say "first biosimilar approved {date}", NOT "on market since {date}" (no invented launch).
        first_str = (f"first biosimilar approved {first_biosim.isoformat()}" if first_biosim
                     else "first-biosimilar approval date unknown")
        src = (f"FDA Purple Book / openFDA — {biosim_count} approved biosimilar(s); {first_str}"
               f"; {rec['bla']} reference approved {rec['appr'].isoformat()}")
        loe_caveat = (f"post-LOE: {biosim_count} biosimilar(s) APPROVED ({first_str}) — the reference "
                      f"product is past its exclusivity; approval date is NOT the US market-entry date "
                      f"(launch is gated by patents/settlements and is often years later)")
        biosim_status = (f"{biosim_count} biosimilar(s) approved — {first_str}; US launch date not modelled "
                         f"(settlement-gated, typically later than approval)")
        loe_label = "CONFIRMED"          # biosimilars demonstrably APPROVED is a fact, not an estimate
    # GAP-2: EU biosimilar timing from the EMA medicines output (the EPO/OPS source is empty). EU
    # biosimilars frequently PRECEDE the US (Humira: EU 2017 vs US 2016 approval, EU launch < US launch),
    # so this is the value: the earliest EU marketing authorisation = the EU effective LOE for the
    # reference biologic. Cited to EMA; None when there is no EU biosimilar (or the file is unreachable).
    eu_first = eu_eff_loe = eu_src = None
    try:
        from . import ema
        e = ema.eu_first_biosimilar(inn)
        if e:
            eu_first, eu_eff_loe, eu_src = e["date"], e["date"], e["source"]
    except Exception:
        pass
    return {
        "company": D.clean_company(rec["sponsor"], tk), "ticker": tk or rec["sponsor"][:12], "hq_country": hq,
        "brand": rec["brand"], "molecule": inn, "therapeutic_area": "Unclassified",
        "loe_months": max(0, months), "launch": False, "us_patent": None, "modality": "biologic",
        "segment": segment, "biosimilars_on_market": biosim_count,
        "first_biosimilar": first_biosim.isoformat() if first_biosim else None,
        "biosimilar_status": biosim_status,    # "approved {date}" wording — never invents a launch/on-market date
        "eu_first_biosimilar": eu_first,       # earliest EU biosimilar marketing-authorisation (EMA); None=GAP
        "eu_effective_loe": eu_eff_loe,        # EU effective LOE = first EU biosimilar authorisation (EMA); None=GAP
        "eu_biosimilar_source": eu_src,        # EMA citation for the EU biosimilar date; None=GAP
        "loe_label": loe_label, "loe_caveat": loe_caveat,
        "loe_source": src, "filing": {}, "competitors": comps,
    }


def discover_biologics(win_start=None, win_end=None, page_cap=30, include_retention=True):
    """Reference biologics, biosimilar-aware. Returns cliff-defense rows (12y in window, no biosimilar
    yet) and — when include_retention — retention rows (≥1 biosimilar already on market)."""
    win_start = win_start or AS_OF                        # pinned as_of, NOT wall-clock (reproducible)
    win_end = win_end or AS_OF.replace(year=AS_OF.year + 2)
    years = _exclusivity_years()
    refs, biosims = scan_blas(page_cap)
    cliff, retention = [], []
    for inn, rec in refs.items():
        bsl = biosims.get(inn, [])
        n = len(bsl)
        first = min((b["appr"] for b in bsl), default=None)
        if n == 0:
            # GAP-1 backstop: the bulk page-scan only pairs a biosimilar with its reference when BOTH
            # land in the scanned pages, so it under-counts. Re-check this reference with the targeted
            # per-INN Purple Book lookup — ANY biologic with an approved US biosimilar now gets a cited
            # first-approval date (Keytruda etc. correctly stay 0/None).
            tfirst, tn = first_us_biosimilar(inn)
            if tn:
                n, first = tn, tfirst
        if n >= 1:                                        # biosimilars already approved → retention
            loe = first or rec["appr"].replace(year=rec["appr"].year + years)
            retention.append(_row(rec, inn, loe, "retention", n, first, years))
            continue
        loe = rec["appr"].replace(year=rec["appr"].year + years)   # BPCIA 12y cliff
        if win_start <= loe <= win_end:                   # pre-cliff, in window, no biosimilar yet
            cliff.append(_row(rec, inn, loe, "cliff-defense", 0, None, years))
    cliff.sort(key=lambda r: r["loe_months"])
    retention.sort(key=lambda r: -r["biosimilars_on_market"])      # most-eroded first
    return (cliff + retention) if include_retention else cliff


def discover_retention(page_cap=30):
    """Only the post-LOE reference biologics that ALREADY have biosimilars on market (Humira, Avastin…)."""
    refs, biosims = scan_blas(page_cap)
    years = _exclusivity_years()
    out = []
    for inn, rec in refs.items():
        bsl = biosims.get(inn, [])
        n = len(bsl)
        first = min((b["appr"] for b in bsl), default=None)
        if n == 0:                                        # GAP-1 backstop: targeted per-INN Purple Book check
            tfirst, tn = first_us_biosimilar(inn)
            if tn:
                n, first = tn, tfirst
        if n == 0:
            continue
        out.append(_row(rec, inn, first, "retention", n, first, years))
    out.sort(key=lambda r: -r["biosimilars_on_market"])
    return out


def biosim_developers(molecule, page=60):
    """Count distinct sponsors running BIOSIMILAR trials for a reference molecule on ClinicalTrials.gov
    — the in-development biosimilar threat (an in-window biologic can't have an APPROVED biosimilar yet
    under BPCIA, but developers race in trials). Cited, GAP-safe (0)."""
    url = ("https://clinicaltrials.gov/api/v2/studies?query.term=" + urllib.parse.quote(f"{molecule} biosimilar")
           + f"&pageSize={page}&fields=protocolSection.identificationModule,"
             "protocolSection.sponsorCollaboratorsModule,protocolSection.armsInterventionsModule")
    try:
        studies = json.loads(urllib.request.urlopen(
            urllib.request.Request(url, headers={"User-Agent": "dk admin@datakinetic.com"}), timeout=30).read()).get("studies", [])
    except Exception:
        return 0, [], None
    mn = re.sub(r"[^a-z0-9]", "", (molecule or "").lower())
    sponsors = set()
    for s in studies:
        ps = s.get("protocolSection", {})
        ivs = " ".join(iv.get("name", "") for iv in ps.get("armsInterventionsModule", {}).get("interventions", []))
        title = ps.get("identificationModule", {}).get("briefTitle", "")
        blob = re.sub(r"[^a-z0-9 -]", "", (ivs + " " + title).lower())
        if "biosimilar" not in blob and not re.search(mn + r"-[a-z]{3,4}\b", blob):
            continue                                          # must actually be a biosimilar study
        sp = ps.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {}).get("name", "")
        if sp:
            sponsors.add(sp)
    n = len(sponsors)
    return n, sorted(sponsors)[:6], (f"ClinicalTrials.gov — {n} sponsor(s) running {molecule} biosimilar trials" if n else None)


def enrich_universe(path, threat_for_biologics=True):
    """Post-discovery biologic enrichment of universe.pipeline.json (idempotent): (1) tag every row's
    `segment` (default 'cliff'); (2) for in-window reference biologics, add the in-development biosimilar
    threat from CT.gov; (3) append the retention segment (references with biosimilars already on market)."""
    from . import ci_lib as L
    uni = L.read_json(path)
    mols = uni.get("molecules", [])
    for m in mols:
        m.setdefault("segment", "cliff")
    if threat_for_biologics:
        for m in mols:
            if m.get("modality") == "biologic" and m.get("segment") == "cliff" and not m.get("competitors"):
                n, sample, src = biosim_developers(m["molecule"])
                if n:
                    m["biosimilars_in_development"] = n
                    m["competitors"] = [{"comp_molecule": f"{n} biosimilar developer(s) in trials",
                                         "sponsor": "; ".join(sample[:3]) or "various", "phase": "Development",
                                         "kind": "generic", "threat": "H" if n >= 3 else "M", "source": src}]
    # EU biosimilar timing (EMA) + per-INN US Purple Book backstop — closes the eu_effective_loe gap
    # (was 0/121) and the first_biosimilar gap, and re-classifies a 'cliff' biologic to 'retention' when a
    # biosimilar is in fact already approved (post-LOE). Idempotent, GAP-safe, cited; never fabricated.
    from . import ema
    eu_n = us_n = flip = 0
    for m in mols:
        if m.get("modality") != "biologic":
            continue
        inn = m.get("molecule", "")
        eu = ema.eu_first_biosimilar(inn)
        if eu and eu.get("date"):
            m["eu_first_biosimilar"] = eu["date"]
            m["eu_effective_loe"] = eu["date"][:7]
            m["eu_biosimilar_source"] = eu.get("source", "EMA medicines output")
            eu_n += 1
        if not m.get("first_biosimilar"):
            d, cnt = first_us_biosimilar(inn)
            if d:
                m["first_biosimilar"] = d
                m["biosimilars_on_market"] = m.get("biosimilars_on_market") or cnt or 1
                us_n += 1
                if m.get("segment") == "cliff":              # biosimilar already approved → it's post-LOE
                    m["segment"] = "retention"
                    flip += 1
    print(f"biologics.enrich_universe: +{eu_n} EU biosimilar dates, +{us_n} US first-biosimilar, "
          f"{flip} cliff→retention re-classified.", flush=True)
    seen = {(m["ticker"], m["molecule"]) for m in mols}
    added = 0
    for r in discover_retention():
        if (r["ticker"], r["molecule"]) not in seen:
            mols.append(r)
            seen.add((r["ticker"], r["molecule"]))
            added += 1
    uni["molecules"] = mols
    L.write_json(path, uni)
    n_cliff = sum(1 for m in mols if m.get("segment") == "cliff")
    n_ret = sum(1 for m in mols if m.get("segment") == "retention")
    print(f"biologics.enrich_universe: {len(mols)} molecules — {n_cliff} cliff + {n_ret} retention "
          f"(+{added} retention added); biosimilar threat tagged on in-window biologics.")
    return uni


if __name__ == "__main__":
    if "--enrich-universe" in sys.argv:
        from . import ci_lib as L
        enrich_universe(L.ROOT / "run" / "discovered" / "universe.pipeline.json")
    elif "--retention" in sys.argv:
        rows = discover_retention()
        print(f"biologics: {len(rows)} reference biologics with biosimilars ALREADY on market (retention segment)")
        for r in rows[:20]:
            print(f"  {r['ticker']:12} {r['brand'][:22]:22} {r['molecule'][:20]:20} "
                  f"{r['biosimilars_on_market']:>2} biosim (since {r['first_biosimilar']}) | {r['hq_country']}")
    else:
        rows = discover_biologics()
        cliff = [r for r in rows if r["segment"] == "cliff-defense"]
        ret = [r for r in rows if r["segment"] == "retention"]
        print(f"biologics: {len(cliff)} cliff-defense (pre-biosimilar) + {len(ret)} retention (biosimilars on market)")
        for r in (cliff[:8] + ret[:8]):
            print(f"  [{r['segment'][:9]:9}] {r['brand'][:20]:20} {r['molecule'][:18]:18} "
                  f"LOE {r['loe_months']:>3}mo | biosim_on_market={r['biosimilars_on_market']}")
