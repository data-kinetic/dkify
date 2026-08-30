"""stages.py — the .ci pipeline stages.

Anchor-first, anti-hallucination (D005): market = substring-verified reported revenue,
NOT a multiplied funnel. Every score is a pure, reproducible function over cited facts.
All scoring functions are pure so the gate can re-derive and assert byte-equality.
"""
from __future__ import annotations

import functools
import os
import re

from . import ci_lib as L


def _tid(m):
    """Unique per-molecule target id (a company may have many at-risk molecules)."""
    return re.sub(r"[^a-z0-9]+", "_", f"{m['ticker']}_{m['molecule']}".lower()).strip("_")

# Geo scope (brief §8). Western-Europe handled by an include set of countries.
GEO_INCLUDE = {"USA", "Canada", "Australia", "Israel",
               "United Kingdom", "Germany", "Switzerland", "France", "Netherlands",
               "Sweden", "Denmark", "Belgium", "Ireland", "Italy", "Spain", "Norway", "Austria"}
GEO_EXCLUDE = {"Saudi Arabia", "United Arab Emirates"}   # + South America (by continent, n/a in fixture)


def _input_root(cfg):
    return L.PROJECT / cfg["paths"]["input_root"]


_BIOSIM_WORDING = re.compile(r"(?:already )?on market since", re.I)


def _sanitize_loe_wording(m):
    """#29 — a biosimilar's Purple Book date is an APPROVAL date, not a (settlement-gated) US launch.
    Rewrite the discovery-baked loe_source / loe_caveat phrasing 'on market since {date}' → 'first
    approved {date}' at the ONE point every stage reads the universe, so no source/factor copied
    downstream (exclusivity basis, risk/SWOT factor sources, scoring_details) implies a launch date."""
    for k in ("loe_source", "loe_caveat"):
        v = m.get(k)
        if isinstance(v, str) and _BIOSIM_WORDING.search(v):
            m[k] = _BIOSIM_WORDING.sub("first approved", v)
    return m


_EPI_PIN = None


def _epi_pin():
    """Cited agentic-epidemiology enrichment (epi.enrich_epi) keyed by target_id — consumed at the ANALYSIS
    layer so it lands on every run without re-baking the discovery universe (see ci-pinned-vs-analysis-layer)."""
    global _EPI_PIN
    if _EPI_PIN is None:
        p = L.ROOT / "run" / "enrichment" / "epi_named.json"
        _EPI_PIN = L.read_json(p) if p.exists() else {}
    return _EPI_PIN


def _inject_epi(m):
    """Fill a molecule's addressable-population epi from the enrichment pin when discovery didn't extract one
    from the 10-K (most cases — 10-Ks rarely state per-drug population). The pinned value is cited to a named
    public source (CDC/SEER/ACS/registry), label CONSENSUS — never fabricated."""
    if not m.get("epi"):
        ep = _epi_pin().get(_tid(m))
        if ep:
            m["epi"] = ep
    return m


_BIOSIM_PIN = None


def _biosim_pin():
    global _BIOSIM_PIN
    if _BIOSIM_PIN is None:
        p = L.ROOT / "run" / "enrichment" / "biosim_pipeline.json"
        _BIOSIM_PIN = L.read_json(p) if p.exists() else {}
    return _BIOSIM_PIN


def _inject_biosim(m):
    """Fill a biologic's `biosimilars_in_development` from the CT.gov enrichment pin (biosim_dev.py) when
    discovery's Purple Book pass only knew the APPROVED count. Cited to CT.gov; never fabricated."""
    if m.get("biosimilars_in_development") is None and not m.get("biosimilars_on_market"):
        bp = _biosim_pin().get(_tid(m))
        if bp:
            m["biosimilars_in_development"] = bp.get("biosimilars_in_development")
            m["biosimilars_in_development_detail"] = bp
    return m


_REIMB_PIN = None


def _reimb_pin():
    global _REIMB_PIN
    if _REIMB_PIN is None:
        p = L.ROOT / "run" / "enrichment" / "reimbursement.json"
        _REIMB_PIN = L.read_json(p) if p.exists() else {}
    return _REIMB_PIN


def _inject_reimbursement(m):
    """Attach the cited ex-US HTA market-access read (reimburse.py → NICE/G-BA/HAS/ICER/PBAC/CADTH) — the
    data behind the world-model 'payers' claim, beyond the US-CMS proxy. Purely additive; cited-or-absent."""
    r = _reimb_pin().get(_tid(m))
    if r and r.get("markets"):
        m["reimbursement"] = r
    return m


_FILERS_PIN = None


def _filers_pin():
    """NAMED generic (ANDA) filers per target (genericfilers.acquire → openFDA Drugs@FDA), keyed by
    target_id — injected at the ANALYSIS layer so the '13 ANDA filers' claim can NAME them on every run."""
    global _FILERS_PIN
    if _FILERS_PIN is None:
        p = L.ROOT / "run" / "enrichment" / "generic_filers.json"
        _FILERS_PIN = L.read_json(p) if p.exists() else {}
    return _FILERS_PIN


_DISCN_PIN = None


def _discontinued():
    """Target_ids of drugs the FDA Orange Book marks Type=DISCN AND verified off-market (discontinued.py).
    A patent-cliff universe must hold MARKETED drugs — a withdrawn drug has no revenue to defend and no real
    'end of LOE', and only leaked in because discovery matched the Orange Book by patent-expiry without a
    marketing-status check. Dropped at load_universe; a drug NOT in this pin is untouched (GAP-safe)."""
    global _DISCN_PIN
    if _DISCN_PIN is None:
        p = L.ROOT / "run" / "enrichment" / "discontinued.json"
        _DISCN_PIN = set(L.read_json(p)) if p.exists() else set()
    return _DISCN_PIN


_KOL_PIN = None


def _kol_pin():
    """Re-acquired CT.gov KOLs per target_id (kol.kols_for with the current intervention filter + a clean
    indication), pinned by a targeted re-pull. Injected at the ANALYSIS layer so a drug whose discovery-time
    people were baked by an OLDER kol.py (fewer matches) gets the fuller current investigator set without
    re-baking the universe — the .rd/.bl pinned-and-injected pattern. Cited-or-GAP."""
    global _KOL_PIN
    if _KOL_PIN is None:
        p = L.ROOT / "run" / "enrichment" / "kol_named.json"
        _KOL_PIN = L.read_json(p) if p.exists() else {}
    return _KOL_PIN


def _inject_kol(m):
    """Override a drug's `people` with the freshly re-acquired CT.gov KOLs when the pin carries them (the pin
    is the current finder; the baked set is stale/sparser). GAP-safe: no pin entry → people untouched."""
    recs = _kol_pin().get(_tid(m))
    if recs:
        m["people"] = recs
    return m


_ISSUER_PIN = None


def _issuer_pin():
    """Applicant-string → SEC-validated public parent (discover.pin_issuer_map), keyed by the discovered
    applicant `company` string. Injected at the ANALYSIS layer so a raw Orange-Book holder ('PF PRISM CV')
    rolls up to its real listed parent (PFE) and the universe file stays pristine — pinned-and-injected."""
    global _ISSUER_PIN
    if _ISSUER_PIN is None:
        p = L.ROOT / "run" / "enrichment" / "issuer_map.json"
        _ISSUER_PIN = L.read_json(p) if p.exists() else {}
    return _ISSUER_PIN


def _inject_issuer(m):
    """Normalize a raw Orange-Book applicant holder to its SEC-validated public parent so the company
    roll-up shows one clean card per issuer (no truncated 'PF PRISM CV' chips, no NVO/NOVO split). A
    holder with no SEC-filer parent is marked `unlisted` and presented by clean name only — never a
    fabricated ticker. Purely a relabel; GAP-safe (no pin / no match → molecule untouched)."""
    rec = _issuer_pin().get(str(m.get("company") or ""))
    if not rec:
        return m
    if rec.get("ticker"):                                    # resolved to a real listed parent → merge under it
        m["ticker"] = rec["ticker"]
        m["company"] = rec.get("company") or m["company"]
        if rec.get("hq_country"):
            m["hq_country"] = rec["hq_country"]
        if rec.get("parent_company"):
            m["parent_company"] = rec["parent_company"]
    else:                                                    # genuinely private / non-SEC → clean name, no fake chip
        m["company"] = rec.get("company") or m["company"]
        if rec.get("hq_country"):                             # correct the country (OB defaults every applicant to USA)
            m["hq_country"] = rec["hq_country"]
        m["unlisted"] = True
    return m


def _inject_filers(m):
    """Attach the cited NAMED ANDA filers (openFDA Drugs@FDA) and stamp the named applicants onto the
    'N ANDA generics filed' competitor row, so the count the deck/SWOT/page cite is no longer a bare number
    — it reads 'incl. Aurobindo, Dr Reddy's, Zydus, …', each cited to its ANDA. Purely additive; GAP-safe."""
    rec = _filers_pin().get(_tid(m))
    if rec and rec.get("named"):
        # surface only the ACTIVE filers — a tentative-approval (Para-IV, settlement-blocked) or marketed ANDA
        # is a live threat; a DISCONTINUED ANDA is not. Fall back to all only if none are active.
        active = [d for d in rec["named"] if d.get("status") != "discontinued"] or rec["named"]
        names = [d["applicant"] for d in active]
        m["generic_filers"] = {**rec, "active": active, "active_count": len(active)}
        for c in m.get("competitors", []):
            if "generics filed" in (c.get("comp_molecule") or "").lower() or "ANDA count" in (c.get("source") or ""):
                c["developers"] = names
                c["sponsor"] = ", ".join(names[:4]) + (f" + {len(names) - 4} more" if len(names) > 4 else "")
                c["source"] = (c.get("source") or "") + f" · named applicants: openFDA Drugs@FDA ({active[0]['anda']}…)"
    return m


# Discovery occasionally tags a molecule with its MINOR brand (a small capsule/legacy formulation) when the
# franchise revenue lives under the primary brand — cabozantinib's revenue is CABOMETYX (~$2.1B), not the
# COMETRIQ capsule (~$14M). Correct the display brand at the analysis layer; the matching drug_revenue pin
# (run/enrichment/drug_revenue.json) carries the primary-brand figure. Cited-or-GAP; no fabrication.
_BRAND_FIX = {"exel_cabozantinib_s_malate": "Cabometyx", "jnj_ustekinumab": "Stelara"}


def _inject_brand_fix(m):
    b = _BRAND_FIX.get(_tid(m))
    if b:
        m["brand"] = b
    return m


_FRANCHISE_RX = re.compile(r"[A-Za-z]{3,}\s*[/+]\s*[A-Za-z]{3,}")


def _inject_franchise_gap(m):
    """A COMBINATION product whose 10-K revenue line is a COMBINED FRANCHISE ('Januvia/Janumet 2,544') has no
    separable revenue — the franchise figure is attributed to the mono (Januvia). Hard-GAP the combo: suppress
    even the CMS payer proxy so its revenue is NOT double-counted against the franchise line. Flag it so the
    export states the reason. Only fires for a true combination whose own extraction quote names a sibling
    brand (not a single product's two-formulation line)."""
    mol = m.get("molecule") or ""
    if ";" in mol or " and " in mol.lower():
        q = ((m.get("filing") or {}).get("extraction") or {}).get("quote") or ""
        if _FRANCHISE_RX.search(q):
            m["us_payer_spend"] = None
            m["revenue_note"] = "reported within a combined franchise revenue line (attributed to the lead product); not separately disclosed"
    return m


_LOE_DATE_RX = re.compile(r"\b(20\d{2}-\d{2}(?:-\d{2})?)\b")
# The month the discovered universe's RELATIVE loe_months were measured from (discover.py TODAY). Used only
# to anchor the few rows with no cited absolute date — reconstruct their implied date ONCE so they too count
# down on future runs instead of staying frozen-relative. New discovery writes loe_date directly (see
# discover.py), so this baseline is a back-compat bridge for the currently-pinned universe.
_DISCOVERY_BASELINE = "2026-06"


def _settlement_date(m):
    """A disclosed generic/biosimilar-entry SETTLEMENT date (YYYY-MM) from the 10-K, or None. A disclosed
    settlement is the company's own statement of when generics enter and is the operative cliff — earlier OR
    later than the patent — so it overrides the universe loe_date (mirrors exclusivity.stack)."""
    ge = m.get("generic_entry")
    if isinstance(ge, dict) and ge.get("date") and ge.get("label") == "CONFIRMED":
        return ge["date"][:7] if len(ge["date"]) >= 7 else ge["date"] + "-01"
    return None


def _patent_loe_date(m):
    """The BARE patent / BPCIA-floor cliff date (absolute YYYY-MM) WITHOUT any settlement override — the date
    the composition patent (small molecule) or BPCIA reference exclusivity (biologic) alone expires. Read from
    the molecule's own loe_date if discovery stamped one, else the latest cited patent date in loe_source /
    loe_caveat (biologic: approval+Ny). _retime_loe preserves this so exclusivity.stack derives single_patent_loe
    and the composition-patent basis date from the TRUE patent, not a settlement-clobbered loe_months."""
    if m.get("loe_date"):
        return str(m["loe_date"])[:7]
    src = m.get("loe_source") or ""
    # BPCIA biologic floor: "…approved 2014-09-04 + 12y reference-product exclusivity (BPCIA)" — the cliff is
    # the APPROVAL date PLUS the exclusivity years, NOT the (past) approval date itself.
    mb = re.search(r"approved\s+(\d{4})-(\d{2})-\d{2}\s*\+\s*(\d+)\s*y", src, re.I)
    if mb:
        return f"{int(mb.group(1)) + int(mb.group(3))}-{mb.group(2)}"
    text = src + " " + (m.get("loe_caveat") or "")
    ds = _LOE_DATE_RX.findall(text)
    return max(d[:7] for d in ds) if ds else None


def _absolute_loe_date(m):
    """The EFFECTIVE cliff date (absolute YYYY-MM): a disclosed settled generic-entry date when one exists
    (it is the company's own statement of when generics enter and OVERRIDES the patent — earlier OR later),
    else the bare patent/BPCIA floor. The durable ANCHOR we recompute loe_months from against as_of."""
    sd = _settlement_date(m)
    return sd if sd else _patent_loe_date(m)


def _retime_loe(m, as_of_ym):
    """Recompute loe_months = months_between(absolute loe_date, as_of) so the cliff countdown is honest on
    the run date. Retention drugs (biosimilars already on market) are already past LOE → loe_months stays 0,
    no countdown. Also preserves loe_months_patent (the bare-patent floor) so exclusivity.stack shows the true
    composition-patent date even when an earlier disclosed settlement drives the effective cliff."""
    if (m.get("segment") or "cliff") != "cliff":
        return m
    pd = _patent_loe_date(m)                                  # bare patent floor (no settlement)
    ld = _absolute_loe_date(m)                                # effective (settlement-overridden)
    if not ld:
        # no cited absolute date (e.g. a biologic on the BPCIA approval+12y floor) — freeze the absolute date
        # IMPLIED by the baked relative months against the discovery baseline, so it still counts down going
        # forward (this run it is a no-op; only future runs measure the smaller remaining months).
        baked = m.get("loe_months")
        if baked is None:
            return m
        ld = L.months_to_date(baked, _DISCOVERY_BASELINE)
        pd = pd or ld
    m["loe_date"] = ld                                        # durable absolute anchor (stamped onto the row)
    m["loe_months"] = max(0, L.months_between(ld, as_of_ym))
    # preserve the bare-patent floor months — exclusivity.stack reads loe_months_patent for single_patent_loe /
    # the composition-patent basis date, so a settlement-driven earlier effective cliff no longer makes the
    # CONFIRMED patent date contradict its own cited source (the regression the patent-floor audit caught).
    if pd:
        m["loe_months_patent"] = max(0, L.months_between(pd, as_of_ym))
    return m


def load_universe(cfg):
    # CI_LIVE_UNIVERSE=1 → use the live-discovered universe (real companies + LOE); else fixtures.
    # _retime_loe is innermost so the recomputed (as_of-relative) loe_months is what every injector + the
    # ranking sees — the countdown is measured from the RUN date, not a months value frozen at discovery.
    as_of_ym = L.as_of(cfg)
    # _inject_class_ta_fix is OUTERMOST so it overrides the issuer-normalized row last (TA/class corrections,
    # and the biosimilar→retention reclass that supersedes _retime_loe's BPCIA-floor loe_months).
    _inj = lambda m: _inject_class_ta_fix(_inject_kol(_inject_filers(_inject_reimbursement(_inject_biosim(_inject_epi(_inject_issuer(
        _inject_franchise_gap(_inject_brand_fix(_retime_loe(_sanitize_loe_wording(m), as_of_ym))))))))))
    # a cliff universe holds MARKETED drugs only — drop FDA-Orange-Book-DISCN, verified-off-market products
    # (withdrawn drugs have no revenue to defend and no real 'end of LOE'). Filter AFTER injection because the
    # discontinued pin is keyed by the issuer-normalized target_id. GAP-safe: empty pin → no drop.
    discn = _discontinued()
    _keep = lambda mols: _cap_implausible_proxy(_dedup_revenue_attribution(
        _dedup_universe([m for m in (_inj(x) for x in mols) if _tid(m) not in discn])))
    if os.environ.get("CI_LIVE_UNIVERSE") == "1":
        p = L.ROOT / "run" / "discovered" / "universe.pipeline.json"
        if p.exists():
            return _keep(L.read_json(p)["molecules"])
    return _keep(L.read_json(_input_root(cfg) / "universe.json")["molecules"])


def _dedup_universe(mols):
    """Issuer normalization can collapse two applicant rows for the SAME drug onto one target_id — Alexion's
    Soliris and AstraZeneca's Soliris both become azn_eculizumab; Centocor's Remicade/Stelara merge into
    JNJ's. Keep ONE row per target_id (the richest — most cited fields) so the rank stays reproducible and
    the company roll-up doesn't double-count the molecule. Deterministic: stable on original order, strict
    '>' keeps the earlier row on a tie."""
    def richness(m):
        return (m.get("loe_months") is not None, len(m.get("competitors") or []),
                bool((m.get("filing") or {}).get("extraction")), bool(m.get("us_payer_spend")))
    best = {}
    for i, m in enumerate(mols):
        tid = _tid(m)
        if tid not in best or richness(m) > richness(best[tid][1]):
            best[tid] = (i, m)
    rows = [m for _, m in sorted(best.values(), key=lambda x: x[0])]
    # Second pass: collapse SALT-VARIANT duplicates of the SAME single molecule under the same issuer — the
    # universe carries both 'ivabradine' (Corlanor base) and 'ivabradine hydrochloride' (the salt) as two
    # rows, double-counting the product. Combos (≥2 components) are NOT collapsed (a real distinct product).
    seen, out = {}, []
    for m in rows:
        mol = (m.get("molecule") or "").lower()
        if ";" in mol or " and " in mol:                     # combination product → keep (distinct)
            out.append(m); continue
        base = _SALT_RX.sub("", mol)
        base = re.sub(r"[^a-z0-9 ]", " ", base).strip()
        key = (m.get("ticker"), base)
        if key in seen:                                      # a salt-variant of an already-kept molecule
            if richness(m) > richness(seen[key]):            # keep the richer; drop the other
                out[out.index(seen[key])] = m; seen[key] = m
            continue
        seen[key] = m; out.append(m)
    return out


_SALT_RX = re.compile(r"\b(phosphate|sulfate|sodium|hydrochloride|hcl|potassium|meglumine|tosylate|maleate|"
                      r"mesylate|hydrobromide|acetate|citrate|fumarate|succinate|calcium|bitartrate|disoproxil|"
                      r"alafenamide|lysine|camsylate|diaspartate|pamoate|dihydrochloride|besylate|tromethamine|"
                      r"ditosylate|monohydrate|lactate|sorbitex)\b", re.I)


# A product-table cell is only REVENUE if its quote isn't an intangible-asset value, a milestone
# payment, an unapproved pipeline row, or an impairment — adversarial-audit finding: those minted
# fabricated revenue (azn_baxdrostat $1,291M intangible, azn_olaparib $600M milestone, IcoSema pipeline).
_NONREV_RX = re.compile(r"intangible asset|acquired from|not amortis|milestone|regulatory submission|"
                        r"upfront|impairment|in-process|book value|carrying (?:value|amount)", re.I)
# A "Brand + Brand $X" line is a COMBINED-franchise figure (e.g. 'Tafinlar + Mekinist (USD 2.2 billion)')
# double-counted onto each component molecule — attributing it to ONE molecule's revenue is wrong, so GAP it.
_COMBO_RX = re.compile(r"[A-Z][A-Za-z]{2,}\s*\+\s*[A-Z][A-Za-z]{2,}")
_REV_FIX = None


def _corrected_revenues():
    """Per-target revenue override built ONCE from the cited drug product-revenue table (drug_revenue.json):
    (1) reject a row whose quote is NOT product revenue → GAP; (2) prefer the series' MOST-RECENT value
    (newest-first, same convention revtrend uses) over a stale-peak filing extraction (azn/lly/gsk picked
    the oldest/largest year). Combined-franchise double-counts (one line on >1 molecule) are collapsed
    universe-wide by _dedup_revenue_attribution (which sees the universe extraction path too), not here.
    Deterministic (pinned file) so the gate's byte-equality re-derivation holds."""
    global _REV_FIX
    if _REV_FIX is not None:
        return _REV_FIX
    _REV_FIX = {}
    p = L.PROJECT / ".ci" / "run" / "enrichment" / "drug_revenue.json"
    if not p.exists():
        return _REV_FIX
    dr = L.read_json(p)
    for tid, r in dr.items():
        q = (r.get("quote") or "")
        if _NONREV_RX.search(q):                             # not product revenue → GAP (never fabricated)
            _REV_FIX[tid] = None
            continue
        s = r.get("drug_revenue_series") or []
        if not s:
            continue
        _REV_FIX[tid] = float(s[0])                          # newest-first → most-recent disclosed year
    return _REV_FIX


def _dedup_revenue_attribution(mols):
    """Collapse a COMBINED-FRANCHISE / CO-PACK revenue figure the filing reports ONCE but the universe
    attributes to MULTIPLE molecules — J&J's 'PREZISTA/PREZCOBIX/REZOLSTA/SYMTUZA 1,579' booked onto 4 HIV
    products, Novartis 'Kisqali USD 4.8 billion' booked onto BOTH the ribociclib mono AND the letrozole/
    ribociclib co-pack. Keep the figure on ONE lead (a single-molecule member whose brand names the franchise
    line) and hard-GAP the rest (revenue AND the CMS proxy), so the company roll-up counts the franchise
    exactly ONCE and no combo wears a CONFIRMED figure it doesn't earn alone. Generalizes the Januvia/Janumet
    fix across the whole universe (drug_revenue.json pin AND the raw filing-extraction path). Deterministic."""
    p = L.PROJECT / ".ci" / "run" / "enrichment" / "drug_revenue.json"
    drj = L.read_json(p) if p.exists() else {}

    def _eff(m):                                             # the EFFECTIVE revenue value + its quote (pin first, then extraction)
        d = drj.get(_tid(m)) or {}
        s = d.get("drug_revenue_series") or []
        if s and not _NONREV_RX.search(d.get("quote") or ""):
            return float(s[0]), (d.get("quote") or "")
        ext = (m.get("filing") or {}).get("extraction")
        if ext and ext.get("value_musd") and not _NONREV_RX.search(ext.get("quote") or ""):
            return float(ext["value_musd"]), (ext.get("quote") or "")
        return None, None

    groups = {}
    for m in mols:
        val, q = _eff(m)
        if val is None or not q:
            continue
        sig = re.sub(r"[^a-z0-9]+", " ", q.lower()).strip()[:24]   # same franchise line → same 24-char signature
        groups.setdefault((m.get("ticker"), sig, round(val)), []).append(m)

    def _is_combo(m):
        mol = (m.get("molecule") or "").lower()
        return (";" in mol) or (" and " in mol)

    for (tkr, sig, val), members in groups.items():
        if len(members) < 2:
            continue
        # lead = a single-molecule member, preferring the one whose brand names the franchise line; rest GAP.
        lead = sorted(members, key=lambda m: (_is_combo(m),
                                              (m.get("brand") or "").split()[0].lower() not in sig if m.get("brand") else True,
                                              len(m.get("molecule") or ""), _tid(m)))[0]
        sibs = [m.get("brand") or m.get("molecule") for m in members if m is not lead]
        for m in members:
            if m is lead:
                continue
            m["_franchise_gap"] = True
            m["us_payer_spend"] = None                       # suppress the CMS proxy too → not double-counted
            m["revenue_note"] = (f"reported within a combined franchise revenue line attributed to "
                                 f"{lead.get('brand')} ({lead.get('molecule')}); not separately disclosed")
        # the lead KEEPS the figure (so the franchise is counted once) but must DISCLOSE that the figure is the
        # combined franchise total, not the lead molecule alone — else a $1,579M HIV-franchise line reads as
        # Prezista-only CONFIRMED revenue (audit CRITICAL: JNJ Symtuza, NVS Tafinlar+Mekinist).
        lead["revenue_franchise_note"] = (f"combined-franchise revenue line covering "
                                          f"{lead.get('brand')} + {', '.join(s for s in sibs if s)}; the figure is the "
                                          f"franchise total attributed to the lead product, not {lead.get('molecule')} alone")
    # HYALURONIDASE SC co-formulation: "daratumumab and hyaluronidase-fihj" (Darzalex Faspro) is the SAME drug
    # as the mono daratumumab (Darzalex) delivered subcutaneously — hyaluronidase is the ENHANZE delivery
    # enzyme, not a second therapeutic agent. Its CMS proxy double-counts the mono's 10-K franchise. When the
    # base molecule exists as a separate same-ticker target WITH revenue, GAP the SC co-formulation's proxy.
    # (Contrast a true fixed-dose combo like Invokamet = canagliflozin + metformin, two distinct APIs — kept.)
    rev_by_ticker_mol = {}
    for m in mols:
        e, _ = _eff(m)
        if e is not None:
            rev_by_ticker_mol[(m.get("ticker"), (m.get("molecule") or "").lower().strip())] = m
    for m in mols:
        mol = (m.get("molecule") or "").lower()
        mh = re.match(r"(.+?)\s+and\s+hyaluronidase", mol)
        if mh and not m.get("_franchise_gap"):
            base = mh.group(1).strip()
            lead = rev_by_ticker_mol.get((m.get("ticker"), base))
            if lead is not None and lead is not m:
                m["_franchise_gap"] = True
                m["us_payer_spend"] = None
                m["revenue_note"] = (f"subcutaneous (hyaluronidase) co-formulation of {lead.get('brand')} "
                                     f"({base}); revenue reported within the {base} franchise, not separately disclosed")
    # SINGLE-MEMBER combined-franchise line: a mono whose own revenue QUOTE names two brands joined by '+'
    # ('Tafinlar + Mekinist (USD 2.2 billion)') is a combined-franchise figure even when the sibling never
    # entered a dedup group (NVS Mekinist self-GAPs via an empty pinned series, so dabrafenib was alone). Keep
    # the value (the franchise is still counted once) but disclose it's the combined total, not the mono alone.
    for m in mols:
        if m.get("_franchise_gap") or m.get("revenue_franchise_note"):
            continue
        val, q = _eff(m)
        if val is None or not q:
            continue
        mc = _COMBO_RX.search(q)
        if mc:
            m["revenue_franchise_note"] = (f"combined-franchise revenue line ('{mc.group(0)}'); the figure is the "
                                           f"franchise total attributed to {m.get('brand')}, not {m.get('molecule')} alone")
    return mols


_CO_TOTALS = None


def _co_totals():
    """{ticker: total_company_revenue_musd ($M)} read straight from the financial pins (reports.json richest,
    then financials.json), normalized. Pin-only (NOT via load_universe) so the proxy cap can consult it inside
    the universe post-pass without recursing."""
    global _CO_TOTALS
    if _CO_TOTALS is None:
        from . import company as _c
        out = {}
        for fn in ("reports.json", "financials.json"):
            p = L.PROJECT / ".ci" / "run" / "enrichment" / fn
            if not p.exists():
                continue
            for tkr, r in (L.read_json(p) or {}).items():
                if tkr in out:
                    continue
                raw = r.get("total_revenue_musd") or r.get("total_company_revenue_musd")
                if raw:
                    out[tkr] = _c._to_musd(raw)
        _CO_TOTALS = out
    return _CO_TOTALS


def _cap_implausible_proxy(mols):
    """Null an implausible CMS public-payer proxy ON THE ROW, so every consumer (scoring, roll-up, export) sees
    the same GAP. CMS Tot_Spndng is GROSS pre-rebate spend; for a high-volume primary-care drug it can exceed
    the drug's true NET revenue and even a diversified filer's whole company (Boehringer's Jardiance gross
    Part D ≈ $21B = 82% of its €26B, and Jardiance is a Lilly-alliance product BI books a fraction of). A
    single drug's gross public-payer spend over HALF its filer's total is not a credible revenue lower-bound."""
    tot = _co_totals()
    for m in mols:
        sp = m.get("us_payer_spend") or {}
        v = sp.get("us_payer_spend_musd")
        ct = tot.get(m.get("ticker"))
        if v and ct and float(v) > 0.5 * ct:
            m["us_payer_spend"] = None
            m["revenue_note"] = (m.get("revenue_note") or
                                 (f"US public-payer GROSS spend proxy (${int(float(v)):,}M) exceeds half the "
                                  f"filer's total revenue — implausible as a net-revenue lower bound (likely an "
                                  f"alliance/co-promoted product booked by the partner); not separately disclosed"))
    return mols


# Cited corrections for openFDA therapeutic-area / pharm-class mis-joins discovery baked into the universe (a
# wrong-but-CLEAN string the noise-scrubber can't catch). Ticker-agnostic molecule-substring match, applied at
# the analysis layer so a fix lands without re-baking discovery. Each is a known therapeutic fact.
_TA_FIX = [
    ("asfotase", "Endocrine/Metabolic"),   # Strensiq — enzyme replacement (hypophosphatasia), NOT Infectious/antiviral
    ("sebelipase", "Endocrine/Metabolic"), # Kanuma — enzyme replacement (LAL-D), NOT Infectious
    ("epoetin", "Hematology"),             # Retacrit — erythropoiesis-stimulating agent, NOT Infectious
    ("ketorolac", "Ophthalmology"),        # Acular LS — ophthalmic NSAID, NOT Cardiometabolic
    ("darunavir", "Infectious"),           # Symtuza/Prezcobix/Prezista — HIV, NOT Oncology
    ("cobicistat", "Infectious"),
    ("elbasvir", "Infectious"),            # Zepatier — HCV antiviral, NOT Oncology
    ("grazoprevir", "Infectious"),
    ("raltegravir", "Infectious"),         # Isentress — HIV integrase inhibitor, NOT Immunology
    ("relebactam", "Infectious"),          # Recarbrio — β-lactam/β-lactamase antibiotic, NOT Cardiometabolic
    ("imipenem", "Infectious"),
]
_CLASS_FIX = [
    ("asfotase", "Enzyme Replacement Therapy (tissue-nonspecific alkaline phosphatase)"),
    ("sebelipase", "Enzyme Replacement Therapy (lysosomal acid lipase)"),
    ("epoetin", "Erythropoiesis-Stimulating Agent"),
    ("tafamidis", "Transthyretin (TTR) Stabilizer"),                 # Vyndaqel — NOT a gadolinium MRI contrast agent
    ("tisotumab", "Tissue Factor-directed Antibody-Drug Conjugate"),  # Tivdak — NOT a PD-1 blocker
    ("ketorolac", "Ophthalmic Nonsteroidal Anti-inflammatory Drug"),
]
_BIOSIMILAR_PRODUCTS = ("epoetin",)        # Retacrit is itself a biosimilar → no reference-product cliff


def _inject_class_ta_fix(m):
    """Apply the cited TA / pharm-class corrections and reclassify a marketed BIOSIMILAR product as retention
    (it has no reference-product exclusivity, so the BPCIA approval+12y 'cliff' is fictional — Pfizer Retacrit)."""
    mol = (m.get("molecule") or "").lower()
    for sub, ta in _TA_FIX:
        if sub in mol:
            m["therapeutic_area"] = ta
            break
    for sub, dc in _CLASS_FIX:
        if sub in mol:
            m["drug_class"] = dc
            break
    if any(sub in mol for sub in _BIOSIMILAR_PRODUCTS):
        m["segment"] = "retention"
        m["loe_months"] = 0
        m["loe_label"] = "ESTIMATED"
        m["loe_caveat"] = ("this product is itself a BIOSIMILAR of an originator biologic — it has no "
                           "reference-product exclusivity and the originator's BPCIA exclusivity lapsed years "
                           "ago, so there is no upcoming reference-product cliff (modelled as retention)")
    return m


def _rev_of(m):
    """Verified revenue (USD millions) or None (GAP — never fabricated). Prefers the corrected
    product-table revenue (newest year, non-revenue rows rejected) over a stale filing extraction, and
    rejects a filing extraction whose own quote is a non-revenue row (intangible/milestone/pipeline) or a
    combined-franchise line — those minted fabricated revenue and corrupted the rank."""
    if m.get("_franchise_gap"):                              # combined-franchise / co-pack duplicate → GAP (the franchise is counted on the lead)
        return None
    fix = _corrected_revenues()
    tid = _tid(m)
    if tid in fix:
        return fix[tid]                                      # corrected value, or None when rejected as non-revenue
    ext = m.get("filing", {}).get("extraction")
    if not ext:
        return None
    q = ext.get("quote", "") or ""
    # A COMBINATION molecule (metformin+sitagliptin = Janumet) whose quote is a combined-FRANCHISE line
    # ("Januvia/Janumet 2,544") is double-counting the mono's franchise revenue onto the combo — GAP it; the
    # mono (Januvia) keeps the franchise figure. NOTE: a SINGLE product's two-formulation line ("Keytruda/
    # Keytruda Qlex 31,680") is NOT a combination molecule, so it is untouched.
    is_combo = ";" in (m.get("molecule") or "") or " and " in (m.get("molecule") or "").lower()
    if is_combo and re.search(r"[A-Za-z]{3,}\s*[/+]\s*[A-Za-z]{3,}", q):
        return None
    if _NONREV_RX.search(q) or _COMBO_RX.search(q):          # filing quote is not single-molecule product revenue
        return None
    return float(ext["value_musd"])


def geo_allowed(hq: str) -> bool:
    g = L.load_capabilities().get("geo")               # manifest-driven (capabilities.yaml)
    if g and g.get("in_scope"):
        return hq in set(g["in_scope"]) and hq not in set(g.get("excluded", []))
    return hq in GEO_INCLUDE and hq not in GEO_EXCLUDE  # fallback if the manifest is absent


def _fmt_musd(v) -> str:
    return f"{int(v):,}" if v is not None else "GAP"          # GAP-safe (tail drugs have no cited revenue)


# ── Stage 00 · catalog ────────────────────────────────────────────────────────
def stage_catalog(cfg):
    root = _input_root(cfg)
    files = [{"path": str(p.relative_to(L.PROJECT)), "sha256": L.sha256_file(p),
              "bytes": p.stat().st_size}
             for p in sorted(root.rglob("*")) if p.is_file()]
    L.write_json(L.PROJECT / cfg["paths"]["data_out"] / "manifest.json",
                 {"count": len(files), "files": files})


# ── Stage 03 · model (company/molecule spine, integrity) ─────────────────────
def model(cfg):
    uni = load_universe(cfg)
    companies = {}
    molecules = []
    for m in uni:
        companies.setdefault(m["ticker"], {"company": m["company"], "ticker": m["ticker"],
                                           "hq_country": m["hq_country"]})
        molecules.append({"molecule": m["molecule"], "brand": m["brand"], "ticker": m["ticker"],
                          "therapeutic_area": m["therapeutic_area"]})
    return {"companies": list(companies.values()), "molecules": molecules}


def stage_model(cfg):
    L.write_json(L.PROJECT / cfg["paths"]["analysis_out"] / "model.json", model(cfg))


# ── Stage 05 · LOE / launch matrix ────────────────────────────────────────────
def loe_window(loe_months: int, launch: bool) -> str:
    m = min(loe_months, 12) if launch else loe_months
    return ("<=6mo" if m <= 6 else "<=12mo" if m <= 12 else "<=24mo" if m <= 24
            else "<=36mo" if m <= 36 else ">36mo")


def loe_matrix(cfg):
    return [{"molecule": m["molecule"], "ticker": m["ticker"], "loe_months": m["loe_months"],
             "launch": m["launch"], "window": loe_window(m["loe_months"], m["launch"]),
             "source": m["loe_source"]} for m in load_universe(cfg)]


def stage_loe(cfg):
    L.write_jsonl(L.PROJECT / cfg["paths"]["analysis_out"] / "loe-matrix.jsonl", loe_matrix(cfg))


# ── Stage 06 · market sizing (anchor-first, substring-verified) ──────────────
_DRUGREV_PIN = None


def _drugrev_pin():
    global _DRUGREV_PIN
    if _DRUGREV_PIN is None:
        p = L.PROJECT / ".ci" / "run" / "enrichment" / "drug_revenue.json"
        _DRUGREV_PIN = L.read_json(p) if p.exists() else {}
    return _DRUGREV_PIN


def extract_revenue(m) -> dict:
    """A cited revenue-evidence cell built from the CORRECTED revenue (_rev_of) and the pinned 10-K product
    quote — NOT the raw filing extraction. The raw extraction carried milestone/intangible lines (AZN olaparib
    '600 milestone', eculizumab '10,981 intangible') that contradicted the corrected revenue block and broke
    the [m:metric]→[cit:rev] reproducibility chain. cit_id == the [cit:rev_<molecule>] the metric ledger refs;
    CONFIRMED only when the figure is a literal substring of the quote (thousands separators normalized), else
    ATTRIBUTED — the same gate revtrend uses, so the two ledgers agree."""
    mid = m["molecule"].replace("/", "_")
    val = _rev_of(m)
    dr = _drugrev_pin().get(_tid(m)) or {}
    f = m.get("filing", {}) or {}
    ext = f.get("extraction") or {}
    quote = dr.get("quote") or (ext.get("quote") if val is not None else "") or ""
    source = dr.get("source") or (f"{m['ticker']} {f.get('form', '10-K')} {f.get('accession', '')}".strip())
    qn = re.sub(r"(?<=\d)[ ,](?=\d)", "", quote)              # normalize '8,400' / '1 198' thousands separators
    verified = bool(val is not None and quote and str(int(round(val))) in qn)
    note = m.get("revenue_franchise_note")                    # lead-of-franchise: figure is the franchise total
    rec = {"cit_id": f"rev_{mid}",
           "claim": f"{m['brand']} ({m['molecule']}) net_product_revenue" + (f" — {note}" if note else ""),
           "value": (float(val) if val is not None else None),
           "unit": "USD_millions", "quote": quote, "source": source,
           "label": "CONFIRMED" if verified else "ATTRIBUTED", "verified": verified}
    return rec


def market_evidence(cfg):
    # one cited cell per drug carrying a CORRECTED revenue (so every rev_* the metric ledger references
    # resolves to a cell whose value/quote MATCH the revenue block); GAP drugs emit none (no fabricated cite).
    return [extract_revenue(m) for m in load_universe(cfg)
            if geo_allowed(m["hq_country"]) and _rev_of(m) is not None]


def market_metrics(cfg):
    # The reproducible revenue/market-share ledger MUST use the CORRECTED revenue (_rev_of: rejects the
    # milestone/intangible/combined-franchise rows, prefers the pinned 10-K product figure) — NOT the raw
    # filing extraction. Reading the raw extraction minted a ledger where revenue_at_risk_olaparib=600 (an
    # AZN sales-MILESTONE line) and market_share off a $10,981M intangible, so the pitch headline cited a
    # [m:revenue_at_risk] token that resolved to a number the revenue block contradicted. GAP molecules
    # (no cited revenue) emit no metric — never a fabricated one.
    # the metric's revenue-input label MUST match the evidence cell (extract_revenue): a gross-alliance figure
    # that fails substring verification (Dupixent $17,806.7 vs the rounded quote) is ATTRIBUTED in BOTH ledgers,
    # never CONFIRMED in one and ATTRIBUTED in the other (the REGN inconsistency the audit caught).
    rev = {}
    for m in load_universe(cfg):
        if not geo_allowed(m["hq_country"]):
            continue
        r = _rev_of(m)
        if r is not None:
            rev[_tid(m)] = (m, r, extract_revenue(m)["label"])
    ta_total = {}
    for _tidk, (m, r, _lbl) in rev.items():
        ta_total[m["therapeutic_area"]] = ta_total.get(m["therapeutic_area"], 0.0) + r
    out = []
    for _tidk, (m, r, rlbl) in rev.items():
        mid = m["molecule"].replace("/", "_")
        conf = L.confidence({"source_tier": 5, "recency": 5, "corroboration": 4,
                             "specificity": 5, "derivation_strength": 5})
        rrec = {"metric_id": f"revenue_at_risk_{mid}", "query_ref": f"revenue_at_risk_{mid}",
                "value": r, "unit": "USD_millions",
                "inputs": [{"ref": f"[cit:rev_{mid}]", "value": r, "label": rlbl}],
                "confidence": conf}
        if rlbl != "CONFIRMED":                              # gross-alliance / non-substring figure → carry the weaker label
            rrec["label"] = rlbl
            rrec["basis"] = "revenue input not substring-CONFIRMED (gross-alliance / rounded-prose figure) — see the revenue block caveat"
        out.append(rrec)
        denom = ta_total[m["therapeutic_area"]]
        share = round(r / denom, 4) if denom else None
        # market_share is a RELATIVE share within our in-universe same-TA cliff set, NOT true market share —
        # label ESTIMATED and surface the denominator (else a lone-in-TA drug shows 1.0 with an uncited basis,
        # implying it IS the whole market). The denominator is now an explicit input, re-derivable.
        out.append({"metric_id": f"market_share_{mid}", "query_ref": f"market_share_{mid}",
                    "value": share, "unit": "fraction", "label": "ESTIMATED",
                    "basis": f"in-universe {m['therapeutic_area']} cliff-drug revenue share (relative, not true market share)",
                    "inputs": [{"ref": f"[cit:rev_{mid}]", "value": r, "label": rlbl},
                               {"ref": f"in_universe_{m['therapeutic_area'].replace(' ', '_')}_revenue_sum",
                                "value": round(denom, 1), "label": "ESTIMATED"}],
                    "confidence": conf})
    return out


def stage_market(cfg):
    ao = L.PROJECT / cfg["paths"]["analysis_out"]
    L.write_jsonl(ao / "evidence-ledger.jsonl", market_evidence(cfg))
    L.write_jsonl(ao / "metric-ledger.jsonl", market_metrics(cfg))


# ── Stage 07 · competitors & replacements ─────────────────────────────────────
_TARGET_CLASS_MEMO = {}


def _target_class_cond(m):
    """(pharm_class, indication+TA text) for the INDEX drug — needed to judge whether a same-company
    pipeline asset is genuinely same-class/indication (#22). Sourced from the cited openFDA label
    (classify), memoised per run; GAP-safe — a failed lookup falls back to the TA so the relabeler
    downgrades a contested 'same class/indication' claim to 'unverified', never asserts it falsely."""
    key = m.get("molecule") or _tid(m)
    if key in _TARGET_CLASS_MEMO:
        return _TARGET_CLASS_MEMO[key]
    moa, cond = m.get("drug_class"), None
    try:
        from . import classify
        moa = moa or classify.pharm_class(m["molecule"])
        ta, cond, _s, _c = classify.ta_and_condition(m["molecule"])
        cond = " ".join(x for x in (cond, m.get("therapeutic_area") or ta) if x)
    except Exception:
        cond = m.get("therapeutic_area")
    _TARGET_CLASS_MEMO[key] = (moa, cond)
    return moa, cond


def _relabel_succession(comps, m):
    """Re-derive each successor/pipeline row's relevance from CITED class+indication agreement (not the
    LLM's self-asserted flag) and the sponsor role, so the landscape never asserts 'own pipeline · same
    class/indication' for an off-class asset (#22, e.g. Ninlaro→rusfertide) nor 'own pipeline' for a
    co-developed JV (#30, e.g. milvexian)."""
    from . import successor as SU
    pend = [c for c in comps if "pipeline" in (c.get("relevance") or "") or c.get("kind") == "successor"]
    if not pend:
        return comps
    target_moa, target_cond = _target_class_cond(m)
    drop = set()
    for r in pend:
        is_jv = (r.get("sponsor_role") == "collaborator") or (r.get("role") == "collaborator")
        owner = "co-developed pipeline (JV)" if is_jv else "own pipeline"
        sc = SU._shares_class(target_moa, m.get("molecule"), r.get("moa", ""))
        si = SU._shares_indication(target_cond, m.get("molecule"), r.get("indication", ""),
                                   r.get("trial_conditions") or [])
        # Drop a row that is NOT a real successor: either it shares NEITHER class NOR indication (both
        # judged False — rusfertide for Ninlaro), or it is wholly UNCHARACTERIZED (no moa AND no
        # indication text — a bare name with no clinical profile, a mis-detection like epoetin alfa /
        # Bortezomib on Darzalex). A successor we cannot even characterize should not be asserted as one.
        cand_moa = (r.get("moa") or "").strip()
        cand_ind = (r.get("indication") or "").strip()
        if (sc is False and si is False) or (not cand_moa and not cand_ind):
            drop.add(id(r))
            continue
        if sc and si:
            scope = "same class / same indication"
        elif si and sc is None:
            scope = "same indication"
        elif si:
            scope = "same indication (different class)"
        elif sc and si is None:
            scope = "same class"
        elif sc is None and si is None:
            scope = "class/indication unverified (GAP)"
        else:
            scope = "different indication"
        r["relevance"] = f"{owner} · {scope}"
    return [c for c in comps if id(c) not in drop]


def competitors(cfg):
    from . import successor # lazy (successor imports stages)
    pinned = successor.load_pinned()                          # live-acquired, cited same-company successors
    rows = []
    for m in load_universe(cfg):
        tid = _tid(m)
        comps = list(m["competitors"])
        seen = {re.sub(r"[^a-z0-9]", "", (c.get("comp_molecule") or c.get("molecule") or "").lower()) for c in comps}
        for s in pinned.get(tid, []):                         # merge successors not already in the set
            key = re.sub(r"[^a-z0-9]", "", (s.get("comp_molecule") or "").lower())
            if key and key not in seen:
                comps.append(s)
                seen.add(key)
        # The SERVED competitor landscape (the page's "Competitive & risk" table) must pass the SAME canonical
        # gate scoring/risk/SWOT use — else the table contradicts the risk card ('0 competitors' on the left,
        # 4 junk rows on the right). Filter every kind=='competitor' row through the full canonical filter
        # (adjacent-class, molecule-shape, backbone/SoC/imaging/marketed-comparator, pre-2014 stale trial);
        # keep non-competitor rows (the in-house successor, the ANDA/biosimilar aggregate, generics).
        comps = [c for c in comps
                 if c.get("kind") != "competitor" or (
                     c.get("relevance") != "adjacent (different class)"
                     and _is_molecule_shape(c.get("comp_molecule") or c.get("molecule"))
                     and not _is_rival_backbone(c.get("comp_molecule") or c.get("molecule"))
                     and _rival_trial_recent(c))]
        comps = _relabel_succession(comps, m)                 # #22/#30 — honest successor relevance
        # SUCCESSOR AUTHORITY: drop kind=='successor' rows when replace.json says no genuine in-house
        # replacement exists — so the served competitive TABLE agrees with risk/SWOT/the deck (which read
        # merged_comps) instead of naming a successor one tab denies (audit: jazz JZP3507).
        if _replace_auth(m).get("has_replacement") is False:
            comps = [c for c in comps if c.get("kind") != "successor"]
        rows.append({"molecule": m["molecule"], "ticker": m["ticker"], "target_id": tid, "competitors": comps})
    return rows


def stage_competitors(cfg):
    L.write_jsonl(L.PROJECT / cfg["paths"]["analysis_out"] / "competitors.jsonl", competitors(cfg))


# ── Stage 08 · ranking (deterministic composite + geo filter + materialize) ──
import math


def pts_timing(loe_months, launch, estimated_floor=False, months_past_loe=0):
    # CONTINUOUS decay (T010): every month-to-LOE gives a distinct score, so targets never tie on
    # timing the way the old 6-month buckets did. ~250 at the cliff → ~95 far out. Monotonic.
    # months_past_loe > 0 means the cliff is ALREADY in the PAST (a retention biologic whose biosimilars
    # are on market). Such a drug is NOT max-urgency — the cliff happened years ago and erosion is already
    # under way; flagging it 250/250 ("0 mo to LOE") would invert the timing direction and is exactly what
    # a pharma reviewer would catch (Humira's US cliff was 2016, not "now"). Decay AWAY from the cliff into
    # the past, symmetric to the pre-LOE decay, so timing peaks AT the cliff and falls off on both sides.
    if months_past_loe and months_past_loe > 0:
        return int(round(max(95, min(250, 250 - 2.6 * months_past_loe))))
    m = min(loe_months, 12) if launch else loe_months
    # A biologic on the bare BPCIA approval+12y FLOOR (no disclosed settlement date) is NOT really months
    # from a cliff — that floor is the earliest a biosimilar may be APPROVED; real market entry lags ~2y
    # (patents/settlements). Add that lag so a fabricated near-cliff can't mint a near-max timing score
    # and falsely rank the biologic #1.
    if estimated_floor:
        m = m + 24
    return int(round(max(95, min(250, 250 - 2.6 * m))))


def _months_past_loe(m):
    """Months ELAPSED since a retention biologic's effective LOE (first-biosimilar approval), measured off
    the PINNED as_of (reproducible — never wall-clock). 0 for everything still pre-LOE."""
    if not (m.get("modality") == "biologic" and m.get("segment") == "retention"):
        return 0
    fb = m.get("first_biosimilar")
    if not fb:
        return 0
    ref = _as_of_pinned()                      # pinned 2026-06-01 (cached; never wall-clock)
    ry, rm = int(ref[:4]), int(ref[5:7])
    fy, fmo = int(fb[:4]), int(fb[5:7])
    return max(0, (ry - fy) * 12 + (rm - fmo))


@functools.lru_cache(maxsize=1)
def _as_of_pinned():
    return L.as_of(L.load_config())


def _cms_proxy_musd(m):
    """US public-payer (CMS Part D+B+Medicaid) spend in USD millions, or None.
    A cited lower-bound revenue PROXY (cmsspend.py, ESTIMATED) used only when the 10-K
    revenue parse is GAP — never presented as worldwide revenue. Implausible proxies are nulled on the row
    upstream by _cap_implausible_proxy, so every consumer (this, the roll-up, the export) sees the same GAP."""
    p = m.get("us_payer_spend") or {}
    v = p.get("us_payer_spend_musd")
    return float(v) if v else None


def pts_market(rev_musd, proxy_musd=None):
    # rev_musd = cited 10-K worldwide revenue. When that is GAP but a CMS US public-payer
    # spend PROXY exists, size off the proxy (a US-public lower bound) instead of flooring —
    # so a drug with a $4B CMS proxy isn't pinned near the 100 floor while its timing maxes out.
    musd = rev_musd or proxy_musd
    if not musd:                                  # GAP — neither revenue nor proxy (never fabricated)
        return 100
    # log-scaled so $1B and $30B land differently (the old ≥$10B bucket flattened them).
    pts = int(round(max(100, min(250, 45 * math.log10(musd) + 55))))
    # a proxy is a US-public-payer LOWER bound (excludes commercial + ex-US): cap below a verified
    # 10-K max so a proxy can never out-score a drug with cited worldwide revenue.
    return min(pts, 230) if (not rev_musd and proxy_musd) else pts


_ANDA = re.compile(r"(\d+)\s*(?:ANDA|generic|biosimilar)", re.I)

# Control-arm / standard-of-care backbones routinely listed as comparator interventions on CT.gov
# (chemo, immunomodulators, established cytotoxics) — interventions, not same-class RIVALS to the
# index drug. Cited, generic (no per-target hardcode); mirrors intel._BACKBONE so scoring, risk and
# SWOT all drop the same control arms even if a row slipped past upstream detection.
_RIVAL_BACKBONE = {
    # oncology cytotoxic / immunomodulator backbones (molecule + common brand)
    "dacarbazine", "temozolomide", "sulforaphane", "lenalidomide", "thalidomide",
    "pomalidomide", "bortezomib", "velcade", "doxorubicin", "pld", "pegylatedliposomaldoxorubicin",
    "vincristine", "etoposide", "fluorouracil",
    "capecitabine", "gemcitabine", "pemetrexed", "docetaxel", "irinotecan", "oxaliplatin",
    "leucovorin", "hydroxychloroquine", "azacitidine", "decitabine", "melphalan", "cytarabine",
    "campath", "alemtuzumab",
    # non-drug / regimen control arms (transplant, conditioning) — never a same-class molecule rival
    "asct", "nonmyeloablative", "myeloablative", "stemcelltransplant", "transplant",
    # dietary / placebo-equivalent control arms (CT.gov 'comparator' noise, not a competing drug)
    "extractofgreenandblacktea", "greentea", "blacktea", "dietarysupplement",
    # cardiometabolic background therapy: basal/prandial insulins are co-administered backbone, not
    # a GLP-1 / SGLT2 / DPP-4 same-class RIVAL; common BP/anticoag co-meds are concomitant, not rivals
    "insulindegludec", "insulinglulisine", "insulinglargine", "insulinaspart", "insulinlispro",
    "lispro", "humaninsulin", "nphinsulin", "valsartan", "ramipril", "amlodipine", "perindopril",
    # peri-procedural anesthetics listed as trial co-interventions (e.g. anticoagulant surgery arms)
    "bupivacaine", "lidocaine", "ropivacaine",
    # leukemia/heme conditioning + induction chemo backbone (ALL/AML trial arms), not a same-class rival
    "asparaginase", "pegaspargase", "busulfan", "daunorubicin", "idarubicin", "fludarabine",
    "clofarabine", "mercaptopurine", "methotrexate", "cyclophosphamide", "cytarabine",
    # supportive-care agents on onc trial arms (anemia / G-CSF / bone) — never a tumor-target rival
    "epoetinalfa", "epoetin", "darbepoetin", "filgrastim", "pegfilgrastim", "zoledronicacid",
    # HIV: NRTI/NtRTI backbone is co-administered with any protease inhibitor (not a PI rival), and
    # unrelated antivirals (herpes) sometimes appear as trial co-meds
    "tenofovir", "zidovudine", "lamivudine", "emtricitabine", "abacavir", "acyclovir", "netivudine",
    # LMWH / heparin anticoagulants are an OLDER injectable class, co-administered or comparator background
    # — never an emerging branded RIVAL to an oral Factor Xa / DOAC (apixaban led with 'Certoparin', a noise row)
    "certoparin", "dalteparin", "enoxaparin", "tinzaparin", "nadroparin", "heparin", "fondaparinux",
    "warfarin", "acenocoumarol",
    # gadolinium MRI CONTRAST agents are imaging co-procedure arms, never a same-class therapeutic rival
    # (tafamidis/TTR-amyloidosis surfaced 'Gadobenate/Gadopentetate Dimeglumine' as its lead 'rival')
    "gadobenate", "gadopentetate", "gadoterate", "gadobutrol", "gadoxetate", "gadodiamide", "gadoteridol",
    "gadoversetamide", "iohexol", "iodixanol", "technetium", "fluorodeoxyglucose", "fdg",
    # iron chelators + statins as cross-class COMPARATOR arms (a statin is not a PCSK9/lipid-target rival here)
    "deferasirox", "deferoxamine", "deferiprone",
    "atorvastatin", "rosuvastatin", "simvastatin", "pravastatin", "lovastatin", "fluvastatin", "pitavastatin",
    # MARKETED DOACs / their dev codes appear as the COMPARATOR arm of anticoagulant trials (apixaban led with
    # 'Rivaroxaban · Anthos' — a marketed Xarelto comparator mislabeled Ph2 — and 'DU-176b'/edoxaban). A
    # marketed same-class drug is an existing competitor, NEVER a 'Ph2 pipeline rival' threatening the cliff.
    "rivaroxaban", "edoxaban", "du-176b", "du176b", "dabigatran", "betrixaban", "apixaban",
    # imaging / contrast / PET-tracer agents are diagnostic co-procedure arms, never a therapeutic rival
    # (enzalutamide surfaced 'Perflutren Lipid Microspheres' (ultrasound contrast) + '[18F]PSMA-PET' as 'rivals')
    "perflutren", "microspheres", "lipidmicrospheres", "psma-pet", "psmapet", "fluciclovine", "piflufolastat",
    "florbetapir", "flutemetamol", "gallium68", "ga-68", "f-18", "18f", "68ga", "pettracer", "pyl",
    # respiratory STANDARD-OF-CARE controllers/relievers are background therapy, not an IL-5/IL-4 same-class rival
    # (mepolizumab surfaced generic 'montelukast', 'budesonide', 'nedocromil' — SoC asthma background, not rivals)
    "montelukast", "budesonide", "nedocromil", "fluticasone", "salbutamol", "albuterol", "salmeterol",
    "formoterol", "ipratropium", "theophylline", "beclomethasone", "mometasone",
    # generic oncology cytotoxic/taxane/platinum BACKBONE chemo on comparator arms — not a targeted-agent rival
    "taxane", "paclitaxel", "nab-paclitaxel", "nabpaclitaxel", "carboplatin", "cisplatin", "platinum",
    "prednisone", "prednisolone", "dexamethasone",
    # ALREADY-MARKETED (mostly now-generic) drugs that recur as 'Ph3 rival' cards from an old comparator trial
    # — a marketed drug is an existing competitor, not an EMERGING pipeline threat (audit: AZLI inhaled
    # antibiotic on a CFTR deck, Lurasidone/Latuda on an antipsychotic deck). Old-generic antipsychotics +
    # inhaled CF antibiotics are the concrete recurring offenders.
    "aztreonam", "azli", "tobramycin", "colistin", "colistimethate", "lurasidone", "olanzapine",
    "risperidone", "quetiapine", "paliperidone", "ziprasidone", "haloperidol", "clozapine", "asenapine",
    "minocycline",
}


def _is_rival_backbone(name):
    n = re.sub(r"[^a-z0-9]", "", (name or "").lower())
    return bool(n) and (n in _RIVAL_BACKBONE or any(b in n for b in _RIVAL_BACKBONE))


# A live competitive THREAT to a cliff is a recent program. A rival cited only to a pre-2014 CT.gov trial
# (NCT below ~02000000) is almost always a discontinued / completed legacy study, not a current rival
# (apixaban led with 'AZD1305' — a discontinued ~2009 AstraZeneca antiarrhythmic, NCT00915356). This
# recency gate drops those stale artifacts at the canonical chokepoint, alongside the backbone/shape gates.
_MIN_RIVAL_NCT = 2_000_000


def _rival_trial_recent(c):
    """False when a rival is cited ONLY to an old (pre-~2014) CT.gov trial — a stale/discontinued program,
    not a live threat. True when the NCT is recent, the source is non-CT.gov (filing/Orange Book), or no NCT
    is parseable (don't drop on absence of evidence — only on positive evidence of staleness)."""
    src = c.get("source") or ""
    mo = re.search(r"NCT0*(\d+)", src)
    if not mo or "NCT" not in src:
        return True
    return int(mo.group(1)) >= _MIN_RIVAL_NCT


# A real rival is a drug MOLECULE (an INN / brand), not a trial-title fragment, a formulation/regimen
# phrase, a salt/diluent/control arm, or a ®/™ product blurb. The CT.gov competitor scrape lets junk
# through ('Ultrase® MT12' a pancreatic enzyme, 'Treatment of edaravone … sublingual table' a truncated
# trial TITLE, 'CHOP14 chemotherapy', 'Hypertonic sodium chloride 10%', 'Radium bromatum pills') — this
# shape-gate drops it at the canonical chokepoint so SWOT/scoring/risk never present it as a rival.
_NOT_MOLECULE = re.compile(
    r"®|™|\b(?:treatment of|study|extension|core study|cohort|arm|regimen|chemotherapy|radiotherapy|"
    r"ointment|cream|gel|pills?|inhalation|sublingual|tablets?|capsules?|injection|infusion|solution|"
    r"placebo|comparator|standard of care|best supportive care|sodium chloride|hypertonic saline|"
    r"normal saline|growth hormone|dietary supplement|vehicle|sham|"
    r"background|therapy|best available|usual care|active control)\b", re.I)


def _is_molecule_shape(name):
    """True if `name` looks like a real drug molecule/brand (1-3 tokens, no formulation/title/control
    words, no ®/™), i.e. something that can legitimately be NAMED as a rival. Junk → False."""
    n = (name or "").strip()
    if len(n) < 3 or len(n.split()) >= 4:                 # a molecule/brand is 1-3 tokens; 4+ words is a phrase/title
        return False
    return not _NOT_MOLECULE.search(n)


# Defensive drug_class scrub applied at the ONE serving chokepoint (the target row that becomes
# targets.json → the API). openFDA MoA tags carry mechanistic-interaction NOISE ('Endoglycosidase',
# '… Antibody Interactions') and historic snapshots truncated mid-word ('… Interactio'). A pharma
# exec who sees "Keytruda — drug class: Endoglycosidase" dismisses the whole analysis, so we scrub
# at read-time too (not only at classify time) — guarantees the API is clean even off a stale snapshot.
_CLASS_NOISE_TOK = re.compile(
    r"^\s*(?:endoglycosidase|"
    r"(?:cell surface )?receptor interactions?|"
    r"[\w-]+(?:-directed)? antibody interactio\w*|"
    r"[\w-]+ interactions?)\s*$", re.I)


def _clean_drug_class(dc):
    """Scrub mechanistic-interaction noise + repair mid-word truncation from a '; '-joined openFDA
    class string. Returns the cleaned string, or None if nothing therapeutic survives (honest GAP)."""
    if not dc or not isinstance(dc, str):
        return dc
    toks, seen, out = dc.split(";"), set(), []
    for raw in toks:
        t = raw.strip()
        if not t or _CLASS_NOISE_TOK.match(t):            # drop pure interaction-bucket / endoglycosidase noise
            continue
        # repair a mid-word truncation: '… Antibody Interactio' → '… Antibody Interactions'
        t = re.sub(r"\bInteractio\b", "Interactions", t)
        k = t.lower()
        if k in seen:
            continue
        seen.add(k)
        out.append(t)
    return "; ".join(out) or None


_FORMULATION = re.compile(
    r"\b(film[- ]?coated|tablets?|capsules?|oral suspension|injection|extended[- ]release|delayed[- ]release|"
    r"XR|ER|IR|SR|ODT|XL|hydrochloride|sodium|sulfate|besylate|mesylate|tosylate|maleate|fumarate|"
    r"hydrobromide|citrate|phosphate|acetate|dihydrochloride|diaspartate|pamoate)\b", re.I)


def _base_mol(name):
    """A molecule's BASE identity for dedup — strip the formulation / salt suffix so 'Brivaracetam' and
    'Brivaracetam Film-coated' (two CT.gov rows from one trial) collapse to one rival, not two."""
    return re.sub(r"\s+", " ", _FORMULATION.sub(" ", name or "")).strip().lower()


def canonical_rivals(comps):
    """THE one rival filter used by every scorer/consumer (scoring, risk, SWOT) so the deck never
    contradicts itself on the rival count. A canonical rival is a CT.gov `kind=='competitor'` row
    that is same-class (relevance != 'adjacent (different class)') and is NOT a control-arm /
    standard-of-care backbone. This EXCLUDES the company's own successor (kind=='successor'), the
    ANDA / biosimilar aggregate rows (kind None/'generic'), adjacent-class arms, and SoC comparators.
    Formulation/salt variants of the same molecule are collapsed so the rival count is honest."""
    raw = [c for c in comps
           if c.get("kind") == "competitor"
           and c.get("relevance") != "adjacent (different class)"
           and _is_molecule_shape(c.get("comp_molecule") or c.get("molecule"))   # a real molecule, not a title/regimen/control
           and not _is_rival_backbone(c.get("comp_molecule") or c.get("molecule"))   # not a marketed/SoC/imaging comparator
           and _rival_trial_recent(c)]                                              # not a stale pre-2014 discontinued trial
    seen, out = set(), []
    for c in raw:                                                                   # dedup formulation/salt variants
        k = _base_mol(c.get("comp_molecule") or c.get("molecule"))
        if k and k not in seen:
            seen.add(k)
            out.append(c)
    return out


def _filer_count(comps):
    """006 — cited PENDING generic/biosimilar filer count embedded in the competitor set (Orange Book
    ANDA filers / Purple Book biosimilar filers that have NOT yet reached the market). REALIZED
    biosimilars-already-approved are handled separately (a far stronger signal) in pts_competition via
    biosimilars_on_market — do NOT also count them here or they would be double-weighted."""
    for c in comps:
        text = c.get("comp_molecule") or c.get("molecule") or ""
        if "ANDA count" in (c.get("source") or "") or "generics filed" in text.lower():
            mo = _ANDA.search(text)
            if mo:
                return int(mo.group(1))
    return 0


def pts_competition(comps, biosim_on_market=0):
    # weight only CANONICAL rivals (same filter as risk/SWOT) so the scoring rival count can't
    # disagree with the displayed/risk count. The aggregate ANDA/biosimilar filer row is NOT a
    # rival — it feeds `filers` separately (cited Orange/Purple Book count) from the full set.
    rivals = canonical_rivals(comps)
    n_high = sum(1 for c in rivals if c.get("threat") == "H")
    n_med = sum(1 for c in rivals if c.get("threat") == "M")
    n_low = sum(1 for c in rivals if c.get("threat") == "L")
    # continuous in the exact weighted rival counts (the old min(2,n_high) cap erased detail).
    # 006: more/closer generic filers ⇒ faster erosion ⇒ higher competitive pressure (cited count, capped).
    filers = min(40, 2 * _filer_count(comps))
    # REALIZED biosimilars-on-market (Purple Book approvals, retention/post-LOE) are the MOST certain,
    # most severe competitive-pressure signal — far stronger than a pending ANDA/biosimilar FILER. A
    # biologic already eroded by N approved biosimilars (Humira=10, Stelara=9, denosumab=5) must score
    # near-max pressure, not the 130 floor it got when this was omitted (which contradicted risk/swot).
    # First biosimilar ⇒ +70 (decisive franchise event); each additional ⇒ +12, saturating.
    realized = (70 + min(70, 12 * (biosim_on_market - 1))) if biosim_on_market and biosim_on_market > 0 else 0
    return int(round(max(120, min(250, 130 + 30 * n_high + 14 * n_med + 5 * n_low + filers + realized))))


def pts_propensity(timing, market, competition):
    # transparent ESTIMATED formula over the cited domains (disclosed, reproducible)
    return round(0.30 * timing + 0.40 * market + 0.30 * competition)


def _funnel(m, rev):
    from . import market_funnel
    return market_funnel.funnel(m, rev)


def pts_epi(m):
    """Points from the cited addressable population (epi.py). GAP → 0 (never fabricated, D005)."""
    epi = m.get("epi")
    if not epi:
        return 0
    pop = epi.get("value") or 0
    return (250 if pop >= 10_000_000 else 200 if pop >= 1_000_000 else 150 if pop >= 100_000 else 100)


# ── scoring DOMAIN registry (config selects which are active; D013 manifest pattern) ─────────
# Each domain: a points fn (m, sub)→0..max, plus the metadata for its per-factor provenance row.
# Adding a domain = a registry entry + a config line. `sub` carries the already-scored domains
# (so propensity can weight them).
def _prop_points(m, ctx):
    from . import propensity
    return propensity.score(m, ctx)


DOMAINS = {
    "timing": {"label": "LOE/launch timing", "metric": "loe_window",
               "points": lambda m, sub, ctx: pts_timing(
                   m["loe_months"], m["launch"],
                   estimated_floor=(m.get("modality") == "biologic" and m.get("loe_label") == "ESTIMATED"
                                    and not (m.get("generic_entry") or {}).get("date")),
                   months_past_loe=_months_past_loe(m)),
               # honest raw: a retention biologic is "{n} mo POST-LOE", not "0 mo" (which reads as at-the-cliff).
               "raw": lambda m, rev: (f"{_months_past_loe(m)} mo post-LOE" if _months_past_loe(m) > 0
                                      else f"{m['loe_months']} mo"),
               "conf": lambda m, rev: "H",
               "source": lambda m, rev: m["loe_source"]},
    "market": {"label": "Market (revenue at risk)", "metric": "revenue_at_risk",
               "points": lambda m, sub, ctx: pts_market(_rev_of(m), _cms_proxy_musd(m)),
               # when 10-K revenue is GAP, fall back to the cited CMS public-payer proxy (US lower bound)
               # so timing & market reconcile instead of the market floor pinning a $4B-spend drug to ~100.
               "raw": lambda m, rev: (f"${_fmt_musd(rev)}M" if rev
                                      else (f"${_fmt_musd(_cms_proxy_musd(m))}M US public-payer (proxy)" if _cms_proxy_musd(m)
                                            else "GAP — revenue not extracted")),
               "conf": lambda m, rev: ("H" if rev else "M" if _cms_proxy_musd(m) else "L"),
               "source": lambda m, rev: (f"{m['ticker']} {m['filing'].get('form', '')}" if rev
                                         else ((m.get('us_payer_spend') or {}).get('source') if _cms_proxy_musd(m)
                                               else "pending MD&A table parse (T085)"))},
    "competition": {"label": "Competitive pressure", "metric": "competition",
                    "points": lambda m, sub, ctx: pts_competition(m["competitors"], m.get("biosimilars_on_market") or 0),
                    # canonical rival count (same-class CT.gov competitors only) so scoring == risk == SWOT;
                    # modality+state-aware filer label: realized biosimilars say "on market" (matches risk/swot),
                    # pending pipeline says "filers" (biosimilars for biologics, generics/ANDA for small molecules)
                    "raw": lambda m, rev: (f"{len(canonical_rivals(m['competitors']))} rivals · "
                                           + (f"{m.get('biosimilars_on_market')} biosimilars on market"
                                              if (m.get('biosimilars_on_market') or 0) > 0
                                              else f"{_filer_count(m['competitors'])} {'biosimilar' if m.get('modality') == 'biologic' else 'ANDA'} filers")),
                    "conf": lambda m, rev: "M",
                    "source": lambda m, rev: f"CT.gov rivals + {'FDA Purple Book biosimilar' if m.get('modality') == 'biologic' else 'FDA Orange Book ANDA'} filer count"},
    "propensity": {"label": "Propensity to need us", "metric": "propensity",
                   "points": lambda m, sub, ctx: _prop_points(m, ctx),
                   "raw": lambda m, rev: "need×capability-gap×service-fit", "conf": lambda m, rev: "M",
                   "source": lambda m, rev: "dk universe (portfolio breadth) + SWOT service-fit + loe (independent of timing/market/competition)"},
    "epidemiology": {"label": "Epidemiology (addressable pop.)", "metric": "epi_population",
                     "points": lambda m, sub, ctx: pts_epi(m),
                     "raw": lambda m, rev: (f"~{int(m['epi']['value']):,} {m['epi']['unit']}" if m.get("epi") else "GAP — not disclosed"),
                     "conf": lambda m, rev: ("H" if m.get("epi") else "L"),
                     "source": lambda m, rev: (m["epi"]["source"] if m.get("epi") else "no cited epi (D005)")},
}


def scoring_domains(cfg):
    """The enabled scoring domains, in config order. Falls back to the legacy flat `weights`."""
    sc = (cfg.get("scoring") or {}).get("domains")
    if sc:
        return [d for d in sc if d.get("enabled", True) and d["id"] in DOMAINS]
    w = cfg.get("weights", {})                       # backward-compat
    return [{"id": k, "max": v} for k, v in w.items() if v and k in DOMAINS]


def _breadth(cfg):
    """Per-company at-risk molecule count (commercial-portfolio breadth) — a cited propensity input."""
    b = {}
    for mm in load_universe(cfg):
        if geo_allowed(mm["hq_country"]):
            b[mm["ticker"]] = b.get(mm["ticker"], 0) + 1
    return b


_BREADTH_CACHE: list = [None, None]


def _ctx(cfg):
    if _BREADTH_CACHE[0] is not cfg:                      # recompute when cfg identity changes
        _BREADTH_CACHE[0], _BREADTH_CACHE[1] = cfg, {"breadth": _breadth(cfg), "cfg": cfg}
    return _BREADTH_CACHE[1]


def score_target(cfg, m):
    """Compute (rev, subscores, composite) over the enabled domains — the single source of truth."""
    rev = _rev_of(m)
    ctx = _ctx(cfg)
    sub = {}
    for d in scoring_domains(cfg):
        sub[d["id"]] = min(DOMAINS[d["id"]]["points"](m, sub, ctx), d.get("max", 250))
    return rev, sub, sum(sub.values())


def tier_of(composite):
    # Re-calibrated for the continuous sub-scores + real propensity (005, T011): the composite range
    # is unchanged (0–1000) but single-brand companies now score lower (propensity reflects portfolio
    # breadth), so the bands shift down to preserve the fixture's A–B split. Bands ≈ 68/54/40/28 %.
    return ("A" if composite >= 680 else "B" if composite >= 540 else "C" if composite >= 400
            else "D" if composite >= 280 else "E")


def _excl_map(cfg):
    """006 — effective-LOE stacking, read from exclusivity.jsonl if the stage has run (GAP-safe)."""
    p = L.PROJECT / cfg["paths"]["analysis_out"] / "exclusivity.jsonl"
    return {r["target_id"]: r for r in L.read_jsonl(p)} if p.exists() else {}


def _bind_narrative(lead, archetype, signals):
    """Append a CITED archetype_signal clause to the per-archetype lead_narrative so it differs
    company-to-company instead of one constant string on hundreds of targets (the Defender line was
    identical on 250 targets across 26 companies). Keeps the archetype's framing; adds THIS company's numbers."""
    if not lead:
        return lead
    sig = {s.get("name"): s.get("value") for s in (signals or [])}
    ce, tas = sig.get("cliff_exposure"), sig.get("distinct_tas")
    tac, rd = sig.get("ta_concentration"), sig.get("rd_intensity")
    pct = lambda v: f"{v * 100:.0f}%" if isinstance(v, float) and v <= 1 else str(v)
    clause = None
    if archetype == "Defender" and ce:
        clause = f"{ce} at-risk franchise(s) across {tas or '?'} TAs"
    elif archetype == "Diversified Major" and ce:
        clause = f"{ce} at-risk franchises to sequence by payback"
    elif archetype == "Specialist" and tac is not None:
        clause = f"~{pct(tac)} concentrated in your core TA"
    elif archetype == "Innovator" and rd is not None:
        clause = f"R&D intensity {pct(rd)} — pipeline-led"
    elif archetype == "Single-Asset Biotech":
        clause = "the company is the asset — one cliff is existential"
    elif ce:
        clause = f"{ce} at-risk franchise(s)"
    return f"{lead} ({clause})" if clause else lead


def ranking(cfg):
    """Pure: returns (targets sorted desc, scoring_details keyed by ticker)."""
    rows = []
    excl = _excl_map(cfg)
    for m in load_universe(cfg):
        if not geo_allowed(m["hq_country"]):          # B017 geo filter
            continue
        rev, sub, composite = score_target(cfg, m)
        rows.append({
            "target_id": _tid(m),
            "company": m["company"], "ticker": m["ticker"], "hq_country": m["hq_country"],
            "molecule": m["molecule"], "brand": m["brand"], "therapeutic_area": m["therapeutic_area"],
            "loe_months": m["loe_months"], "loe_date": m.get("loe_date"), "launch": m["launch"], "market_usd_m": rev,
            "eu_loe": m.get("eu_loe"),                         # EU LOE via EPO OPS (T087); None=GAP
            "effective_loe": excl.get(_tid(m)),                # 006 — stacked LOE basis (C1); None=GAP
            "epi": m.get("epi"),                              # cited addressable population (T040/T041); None=GAP
            "drug_class": _clean_drug_class(m.get("drug_class")),  # MoA/ATC (openFDA), noise-scrubbed; None=GAP
            "funnel": _funnel(m, rev),                        # TAM/SAM/SOM (005); cited/bracketed/GAP
            "tier": tier_of(composite), "composite": composite,
            "subscores": sub,
            "segment": m.get("segment", "cliff"),            # cliff-defense vs retention (biosimilars on market)
            "revenue_note": m.get("revenue_note"),           # why revenue is GAP (combined-franchise line attributed to the lead)
            "revenue_franchise_note": m.get("revenue_franchise_note"),   # lead-of-franchise: figure is the franchise total, not the mono alone
            "us_payer_spend": m.get("us_payer_spend"),       # CMS US public-payer spend proxy (when revenue is GAP)
            "modality": m.get("modality"),                   # 'biologic' | None (small-mol/combination)
            "loe_label": m.get("loe_label"),                 # ESTIMATED for biologic BPCIA-floor cliffs
            "loe_caveat": m.get("loe_caveat"),               # the honest patent-vs-entry disclaimer
            "generic_entry": m.get("generic_entry"),         # cited settlement/min-exclusivity date (loesettle)
            "biosimilars_on_market": m.get("biosimilars_on_market"),
            "biosimilars_in_development": m.get("biosimilars_in_development"),
            "biosimilars_in_development_detail": m.get("biosimilars_in_development_detail"),  # CT.gov sponsors/phases
            "reimbursement": m.get("reimbursement"),          # cited ex-US HTA market-access (NICE/G-BA/HAS); None=GAP
            "first_biosimilar": m.get("first_biosimilar"),
            "eu_first_biosimilar": m.get("eu_first_biosimilar"),   # earliest EU biosimilar authorisation (EMA); None=GAP
            "eu_effective_loe": m.get("eu_effective_loe"),         # EU effective LOE = first EU biosimilar (EMA); None=GAP
            "confidence": L.confidence({"source_tier": 5, "recency": 5, "corroboration": 4,
                                        "specificity": 4, "derivation_strength": 5}),
            "snapshot": cfg["project"]["snapshot"],
        })
    # cliff-defense targets rank first; the retention segment (already past LOE) sorts after, by composite
    rows.sort(key=lambda r: (r["segment"] != "cliff", -r["composite"], r["target_id"]))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    # Stamp each target row with its parent company's evidence-based ARCHETYPE so the deck + the
    # dashboard read a correct, drug-attached archetype per target (was null on all 431). Same map
    # `companies()` uses, so a target and its company never disagree.
    arch = company_archetypes(cfg, rows)
    for r in rows:
        a = arch[r["ticker"]]
        r["archetype"] = a["archetype"]
        _ln = _bind_narrative(a["lead_narrative"], a["archetype"], a["archetype_signals"])
        if r.get("modality") != "biologic" and isinstance(_ln, str):   # small molecule → generics, not biosimilars
            _ln = re.sub(r"\bbiosimilars?\b", lambda mo: "generics" if mo.group(0).endswith("s") else "generic", _ln, flags=re.I)
        r["archetype_lead_narrative"] = _ln
        r["archetype_entry_tier"] = a["entry_tier"]
        r["archetype_signals"] = a["archetype_signals"]
    from . import propensity # drug-specific cited propensity rationale
    details, ctx = {}, _ctx(cfg)
    for m in load_universe(cfg):
        if not geo_allowed(m["hq_country"]):
            continue
        rev, sub, _ = score_target(cfg, m)
        mid = m["molecule"].replace("/", "_")
        # propensity's raw/source were a CONSTANT formula name for all 430 targets; propensity.detail(m, ctx)
        # already computes the cited, drug-specific factor values (need · gap [breadth + data-officer] · fit).
        pdet = propensity.detail(m, ctx)

        def _raw(d):
            return pdet[0] if d["id"] == "propensity" else DOMAINS[d["id"]]["raw"](m, rev)

        def _src(d):
            return pdet[1] if d["id"] == "propensity" else DOMAINS[d["id"]]["source"](m, rev)

        details[_tid(m)] = [
            {"domain": DOMAINS[d["id"]]["label"], "raw": _raw(d),
             "points": sub[d["id"]], "max": d.get("max", 250),
             "confidence": DOMAINS[d["id"]]["conf"](m, rev), "source": _src(d),
             "metric_id": f"{DOMAINS[d['id']]['metric']}_{mid}"}
            for d in scoring_domains(cfg)
        ]
    return rows, details


def stage_ranking(cfg):
    ao = L.PROJECT / cfg["paths"]["analysis_out"]
    rows, details = ranking(cfg)
    L.write_json(ao / "targets.json", rows)            # the /targets read model
    L.write_json(ao / "scoring_details.json", details)  # the /scoring_details read model


# ── Stage 11 · pitch packages (3 use-cases → BL service + timing) ────────────
def pitch_for(m):
    """The 3 pitch use-cases DERIVE from the SWOT service-fit (T032) — not a fixed template."""
    loe = m["loe_months"]
    out = []
    for u, s, st in service_fit(m):
        # use the real months-to-LOE (the arbitrary -6 understated the runway and contradicted every other
        # LOE figure on the page — audit). 'Now' already conveys the act-early imperative.
        timing = f"Now — {loe}mo before entry" if st == "live" else f"~{loe}mo pre-LOE"
        out.append([u, s, st, timing])
    return out


def stage_pitch(cfg):
    ao = L.PROJECT / cfg["paths"]["analysis_out"]
    kd = ao / "kb-chunks"
    kd.mkdir(parents=True, exist_ok=True)
    for f in kd.glob("pitch_*.json"):            # clear stale chunks from a prior run
        f.unlink()
    have_rev = {mm["metric_id"] for mm in market_metrics(cfg)}
    # The play must read the PER-TARGET archetype (a high-revenue single-cliff drug is a 'Defender' play even
    # at a 'Diversified Major' parent) — the same drug-attached archetype the deck + dashboard use, NOT the
    # company-level one (audit: 'The play' led with the wrong archetype vs the hero/SWOT/use-cases).
    tgt_arch = {t["target_id"]: t for t in L.read_json(L.PROJECT / cfg["paths"]["analysis_out"] / "targets.json")}
    for m in load_universe(cfg):
        if not geo_allowed(m["hq_country"]):
            continue
        mid = m["molecule"].replace("/", "_")
        tid = _tid(m)
        uses = pitch_for(m)
        rev = _rev_of(m)
        has_rev = f"revenue_at_risk_{mid}" in have_rev
        headline = (f"{m['brand']}: ${_fmt_musd(rev)}M revenue at risk [m:revenue_at_risk_{mid}], LOE in {m['loe_months']}mo; {len(uses)} use-cases."
                    if (has_rev and rev is not None) else
                    f"{m['brand']}: LOE in {m['loe_months']}mo (revenue GAP); {len(uses)} use-cases.")
        ac = tgt_arch.get(tid, {})
        chunk = {"chunk_id": f"pitch_{tid}", "headline": headline,
                 "archetype": ac.get("archetype"),
                 "lead_narrative": ac.get("archetype_lead_narrative") or ac.get("lead_narrative"),
                 "entry_tier": ac.get("archetype_entry_tier") or ac.get("entry_tier"),
                 "citations": ([f"[m:revenue_at_risk_{mid}]"] if has_rev else []),
                 "use_cases": [{"use_case": u[0], "bl_service": u[1], "status": u[2], "timing": u[3]} for u in uses],
                 "confidence": L.confidence({"source_tier": 5, "recency": 4, "corroboration": 4,
                                             "specificity": 4, "derivation_strength": 4})}
        L.write_json(kd / f"pitch_{tid}.json", chunk)


# ── Stage 09/10 · people discovery + who-to-approach + synthetic profiles ────
def load_people(cfg):
    return L.read_json(_input_root(cfg) / "people.json")["people"]


def approach_score(p):
    # active trial-PI count is the strongest who-to-talk-to signal (KOL-AZ v5)
    return round(p["active_trials"] * 3 + p["h_index"] / 50 + p["mibc_pubs"] / 20, 2)


def _kol_name_key(name):
    """Accent/transliteration-robust dedup key so one investigator listed under two spellings collapses —
    'Nicola Gökbuget' and 'Nicola Goekbuget' both → 'nicolagokbuget' (strip diacritics, fold the German
    oe/ue/ae/ss transliterations, drop non-letters)."""
    import unicodedata
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    for a, b in (("oe", "o"), ("ue", "u"), ("ae", "a"), ("ss", "s")):
        s = s.replace(a, b)
    return re.sub(r"[^a-z]", "", s)


def people_by_ticker(cfg):
    from . import kol # reuse the affiliation/honesty filters
    people = load_people(cfg)
    out = {}
    for m in load_universe(cfg):
        if not geo_allowed(m["hq_country"]):
            continue
        # live KOLs (CT.gov trial officials, T084) ride on the molecule; else the fixture
        src = m.get("people") or people.get(m["molecule"], [])
        # #14 — a KOL must be an INDEPENDENT (academic/hospital) investigator. Drop anyone whose
        # affiliation resolves to a pharma/biotech/CRO, and HARD-drop anyone employed by the target's
        # own company or a competitor (industry medical-monitors / sponsor contacts are not KOLs).
        blocked = tuple(t for t in [m.get("company"), m.get("ticker")] if t) + tuple(
            (c.get("sponsor") or "") for c in m.get("competitors", []))
        src = [p for p in src
               if not kol._is_company_affil(p.get("institution", ""))
               and not kol._is_competitor_affil(p.get("institution", ""), blocked)
               # #16 — a "Study Director" is a sponsor/CRO role by CT.gov convention; keep one ONLY with a
               # clear academic/hospital affiliation, else it is a sponsor employee (e.g. 'Jocelyn Tabora,
               # Ardelyx'), not an independent KOL. Applied here (not just in kols_for) because the stale
               # universe m['people'] field bypasses the re-acquired pin.
               and not (p.get("role") == "Study Director"
                        and not any(a in (p.get("institution", "") or "").lower() for a in kol._ACADEMIC))]
        ppl = sorted(src, key=lambda p: -approach_score(p))
        rows = []
        for p in ppl:
            # #19 — bibliometrics are NOT in CT.gov (h-index/pubs come back 0). The influence tier is
            # INFERRED FROM ACTIVE-TRIAL COUNT, so say so honestly instead of asserting a tier the shown
            # 0s contradict; expose the GAP and suppress an empty country.
            n = p.get("active_trials", 0)
            gap = (p.get("h_index", 0) == 0 and p.get("mibc_pubs", 0) == 0)
            # influence_basis must MATCH the bibliometrics field: when h-index/pubs ARE present (gap=False),
            # cite them — saying "bibliometrics unavailable" alongside h_index=40 is self-contradictory.
            basis = (f"inferred from {n} active trial(s); bibliometrics unavailable (CT.gov)" if gap
                     else f"h-index {p['h_index']} ({p.get('source', 'OpenAlex')}), {p.get('mibc_pubs', 0)} relevant pubs, {n} active trial(s)")
            # country GAP'd: the CT.gov-derived code is demonstrably unreliable (a Shanghai hospital tagged US,
            # MD Anderson tagged IN) — don't assert a country we can't verify; the institution string carries
            # the real geographic signal. Honest GAP over a wrong label.
            country = None
            profile = ((f"{p['name']} ({p['institution']}) — {p['role']}; influence {basis} "
                        f"[{p['source']}].") if gap else
                       (f"{p['name']} ({p['institution']}) — {p['role']}; h-index {p['h_index']}, "
                        f"{p['mibc_pubs']} relevant pubs, {n} active trials [{p['source']}]."))
            rows.append({
                "name": p["name"], "institution": p["institution"], "country": country,
                "role": p["role"], "influence": p["influence"], "influence_basis": basis,
                "h_index": p["h_index"], "pubs": p["mibc_pubs"],
                "bibliometrics": "GAP" if gap else "cited", "active_trials": n,
                "approach_score": approach_score(p), "source": p["source"],
                "profile": profile,
            })
        # dedup the SAME investigator listed under two trial affiliations/influence tiers (Vertex's
        # Felix Ratjen appeared twice). rows are sorted by approach_score desc, so keep the first
        # (highest-signal) occurrence of each normalised name.
        seen_names, deduped = set(), []
        for r in rows:
            key = _kol_name_key(r["name"])
            if key and key in seen_names:
                continue
            seen_names.add(key)
            deduped.append(r)
        out[_tid(m)] = deduped
    return out


def stage_people(cfg):
    L.write_json(L.PROJECT / cfg["paths"]["analysis_out"] / "people.json", people_by_ticker(cfg))


# ── Stage 19 · news / signal enrichment ──────────────────────────────────────
_SIG_JUNK = re.compile(r"(?:\$[\d,]+\s+){2,}|\b\d+\s*%\s*%|\bPRINCETON\b|, N\.?J?\.?$|[A-Z]{2,}\.$", re.I)


def _clean_sig_headline(h):
    """A real 8-K body-extract can leak a raw financial-table row ('$12,502 $12,342 1 % %') or a press-release
    dateline cut mid-word ('… PRINCETON, N.J') into the headline. Drop the unreadable ': <spec>' suffix and
    keep the clean event phrase so the rep never sees a spreadsheet fragment (audit)."""
    if not isinstance(h, str):
        return h
    head, _, spec = h.partition(": ")
    if spec and _SIG_JUNK.search(spec):
        return head.strip()
    return h


def signals(cfg):
    out = {}
    excl = _an_jsonl("exclusivity.jsonl")
    for m in load_universe(cfg):
        if not geo_allowed(m["hq_country"]):
            continue
        tid = _tid(m)
        sig = [{**s, "headline": _clean_sig_headline(s.get("headline"))} for s in m.get("signals", [])]  # real 8-K material events
        bio = "biosimilar" if m.get("modality") == "biologic" else "generic"
        fc = _filer_count(m.get("competitors") or [])
        loe = m.get("loe_months")
        eff = (excl.get(tid) or {}).get("effective_loe")
        # A DATED, drug-level cliff signal for EVERY cliff drug — the parent-company 8-Ks (shareholder votes,
        # earnings) say nothing about THIS molecule; the dated LOE + filer count is the material drug fact.
        if isinstance(loe, (int, float)):
            when = "imminent" if loe <= 12 else f"in {loe}mo"
            filers = f"; {fc} {bio} filer(s) on record" if fc else ""
            sig.append({"kind": "pipeline",
                        "headline": f"{m['brand']} loses US exclusivity {when}{(' — ' + eff) if eff else ''}{filers}",
                        "source": m["loe_source"]})
        # A disclosed settled US generic-entry date IS a named-filing engagement signal (often LATER than
        # the bare Orange-Book patent — the real cliff).
        ge = m.get("generic_entry")
        if isinstance(ge, dict) and ge.get("date") and ge.get("label") == "CONFIRMED":
            sig.append({"kind": "press", "headline": f"{m['brand']} disclosed settled US {bio} entry {ge['date']}",
                        "source": ge.get("source") or m["loe_source"]})
        # NAME the same-class rivals (their identity differs drug-to-drug) rather than restate the integer
        # rival count that the Competitive-pressure scoring domain already carries.
        _riv = canonical_rivals(merged_comps(m))
        if _riv:
            _names = ", ".join(_cm(c) for c in _riv[:3])
            sig.append({"kind": "press", "headline": f"Same-class rival(s) to {m['brand']}: {_names}" + (f" +{len(_riv) - 3} more" if len(_riv) > 3 else ""),
                        "source": _riv[0].get("source") or "CT.gov / Orange Book"})
        # NAME the company's OWN in-house successor(s) — the next-gen the parent 8-Ks never mention but the
        # filing-cited successor pin does (the genuine 'why now' for a lifecycle conversation).
        _succ = _parts(m)[0]
        if _succ:
            _sn = ", ".join(_succ_label(s) for s in _succ[:2])
            sig.append({"kind": "pipeline", "headline": f"{m['company']} advancing own successor(s) to {m['brand']}: {_sn}",
                        "source": _succ[0].get("source") or m["loe_source"]})
        out[tid] = sig                                  # keyed by target_id (molecule), not ticker
    return out


def stage_signals(cfg):
    L.write_json(L.PROJECT / cfg["paths"]["analysis_out"] / "signals.json", signals(cfg))


# ── Stage 20 · buyer groups (net-new B2B; person.kind=buyer) ─────────────────
# Franchise-unit keywords → the therapeutic areas a President-of-that-unit is a relevant buyer FOR. A
# President of a NAMED franchise unrelated to the drug's TA (e.g. "President, Cell Therapy" on a
# cardiovascular anticoagulant call) is NOT a credible buyer for that drug — drop them (audit finding).
_UNIT_TA = {
    "cell therapy": {"Oncology", "Hematology"}, "rayzebio": {"Oncology"}, "radiopharma": {"Oncology"},
    "oncology": {"Oncology", "Hematology"}, "hematology": {"Oncology", "Hematology"},
    "immunology": {"Immunology", "Dermatology", "Gastro", "Rare"}, "cardiovascular": {"Cardiometabolic"},
    "cardiometabolic": {"Cardiometabolic"}, "neuroscience": {"Neuro"}, "neurology": {"Neuro"},
    "respiratory": {"Respiratory"}, "vaccines": {"Vaccines"}, "virology": {"Infectious"},
    "ophthalmology": {"Ophthalmology"}, "dermatology": {"Dermatology"}, "rare disease": {"Rare"},
}
# Tier → the lead a buyer of that seat actually responds to (so the CEO, the CCO and the CMO don't all get
# the identical opener). {brand}/{succ} are filled per drug.
_TIER_LEAD = {
    "economic": "Lead with the company-level cliff impact — the aggregate revenue + EPS exposure when {brand} loses exclusivity",
    "strategic": "Lead with defending {brand}'s franchise economics — share retention through the cliff and the transition to {succ}",
    "operational": "Lead with the field play — segmenting and defending the {brand} prescriber base before generic entry",
}


def _buyer_franchise_ok(role, ta):
    """False only when the buyer is the President of a NAMED franchise unit that does not cover the drug's
    therapeutic area; C-suite (CEO/CCO/CMO) and region presidents (no named franchise) always pass."""
    rl = (role or "").lower()
    if "president" not in rl:
        return True
    unit = next((u for u in _UNIT_TA if u in rl), None)
    return unit is None or ta in _UNIT_TA[unit]


def buyers(cfg):
    personas = L.read_json(_input_root(cfg) / "buyers.json")["personas"]
    uni = list(load_universe(cfg))
    # real execs are per-company → collect once per ticker (any molecule that carries them),
    # so every molecule of a mapped company shows its named C-suite, not just the enriched row.
    real_by_ticker: dict = {}
    for m in uni:
        if m.get("buyers_real"):
            real_by_ticker.setdefault(m["ticker"], m["buyers_real"])
    from . import buyer # overlay agentic, substring-verified names
    for tkr, named in (buyer.load_pinned() or {}).items():  # (the cowork-harness extraction) — preferred
        if named:
            real_by_ticker[tkr] = named
    # repair every pinned buyer list against the current rules (drop org-fragment/hallucinated names like
    # "Kline Vaccines", drop non-franchise division presidents, re-tier "President, <unit>" to the unit it
    # actually owns, keep one CEO incumbent) — deterministic, no agentic re-extraction.
    _tkr2co = {m["ticker"]: m["company"] for m in uni}
    for tkr in list(real_by_ticker):
        real_by_ticker[tkr] = buyer.clean_buyers(real_by_ticker[tkr], _tkr2co.get(tkr))
    out = {}
    for m in uni:
        if not geo_allowed(m["hq_country"]):
            continue
        # The OPERATIONAL tier (brand/regional commercial lead) is the real entry point and
        # is almost never named in SEC filings → role-based persona (never a fabricated name),
        # parameterized to this molecule. Strategic/economic execs ARE named in the proxy.
        # Order: operational → strategic → economic (most reachable + motivated first).
        real = [{**b, "named": True} for b in real_by_ticker.get(m["ticker"], [])]
        # drop a named President of an unrelated franchise unit (not a credible buyer for THIS drug's TA)
        real = [b for b in real if _buyer_franchise_ok(b.get("role", ""), m.get("therapeutic_area", ""))]
        brand = m.get("brand", m["molecule"])
        persona = [{**p, "role": p["role"].replace("{brand}", brand),
                    "decision_driver": p["decision_driver"].replace("{brand}", brand) + _persona_cliff(m, brand),
                    "named": False, "source": "role-based persona (operational tier — needs a people-data source for names)"}
                   for p in personas.get(m["therapeutic_area"], personas["_default"])]
        order = {"operational": 0, "strategic": 1, "economic": 2}
        # prefer real named buyers; only fall back to personas when extraction is thin (<3 names)
        buyers_list = sorted(real if len(real) >= 3 else real + persona, key=lambda b: order.get(b.get("tier"), 3))
        cp = m.get("buyer_profile")                        # company engagement profile (004)
        if cp:
            from . import buyerprofile
            buyers_list = [buyerprofile.enrich(b, cp) for b in buyers_list]
        # #8 — engagement_angle is a COMPANY-level opener (identical across the company's drugs); anchor it to
        # THIS molecule's cited cliff so it differs drug-to-drug, not just company-to-company.
        _bio = "biosimilar" if m.get("modality") == "biologic" else "ANDA"
        _fc = _filer_count(m.get("competitors") or [])
        # #G3 — name the company's own next-gen successor in the opener (the angle named only the brand +
        # filer count; the named successor is the strongest, most drug-specific hook the data offers).
        _lead = _lead_successor(m)
        _succ_clause = f", ahead of your own {_succ_label(_lead)}" if _lead else ""
        _anchor = (f"{brand}'s {_fc} {_bio} filers at the {m.get('loe_months')}-mo cliff{_succ_clause}" if _fc
                   else f"{brand} at the {m.get('loe_months')}-mo cliff{_succ_clause}")
        # #G3b — when the angle PROMISES a quantified/financial lead, deliver the modelled erosion magnitude
        # ($-at-risk → year-1 retained) so the opener isn't a quantification claim with no number behind it.
        _er = _an("erosion.json").get(_tid(m)) or {}
        _anchor_musd, _ry = _er.get("anchor_musd"), (_er.get("retained_by_year") or [])
        _quant = (f" (${_fmt_musd(_anchor_musd)}M at risk, ~{_ry[0] * 100:.0f}% retained yr1)"
                  if (_anchor_musd and _ry) else "")
        _succ_nm = _succ_label(_lead) if _lead else "the successor"
        for b in buyers_list:
            # role-specific lead so the CEO, the CCO and the CMO don't all get the identical opener; the
            # company-level engagement_angle (when present) is appended as the relationship context.
            tier = b.get("tier", "strategic")
            lead = _TIER_LEAD.get(tier, _TIER_LEAD["strategic"]).format(brand=brand, succ=_succ_nm)
            q = _quant if tier == "economic" else ""
            base = f"{lead} — anchored to {_anchor}{q}."
            # the tier-specific lead + the drug anchor IS the angle — do NOT append the company-level
            # engagement_angle: it's a generic growth-archetype tail ('top-line upside — new-segment capture')
            # that contradicts a Defender play and reads as templated padding (audit). Dropped.
            b["engagement_angle"] = base
        out[_tid(m)] = buyers_list                         # per target_id (brand-correct)
    return out


def stage_buyers(cfg):
    L.write_json(L.PROJECT / cfg["paths"]["analysis_out"] / "buyers.json", buyers(cfg))


# ── Stage 21 · defensibility risk assessment (successor vs competitors vs generic) ──────────
def risk(cfg):
    """Pure: per molecule → defensibility verdict + severity×probability, from cited inputs."""
    out = {}
    for m in load_universe(cfg):
        if not geo_allowed(m["hq_country"]):
            continue
        comps = merged_comps(m)                              # include pinned successors (coherent with the competitive tab)
        succ = [c for c in comps if c.get("kind") == "successor"]
        rivals = canonical_rivals(comps)                     # SAME canonical filter as scoring + SWOT
        gen = [c for c in comps if c.get("kind") not in ("successor", "competitor")]
        has_ph3 = any(_is_ph3(s.get("phase")) for s in succ)
        has_succ = bool(succ)
        n_rivals = len(rivals)                               # canonical = same-class CT.gov competitors only
        loe = m["loe_months"]
        rev = _rev_of(m)
        # modality-aware: biologics face BIOSIMILARS (Purple Book / BPCIA), not generics (Orange Book)
        biosim_on_mkt = m.get("biosimilars_on_market") or 0
        gen_word = "biosimilar" if m.get("modality") == "biologic" else "generic"
        book = "FDA Purple Book" if m.get("modality") == "biologic" else "FDA Orange Book"
        succ_onmkt = any(re.search(r"market|approved", (s.get("phase") or ""), re.I) for s in succ)
        fc = _filer_count(comps)                              # cited generic/biosimilar FILER count (Orange/Purple Book)
        lead_succ = (next((s for s in succ if re.search(r"market|approved", (s.get("phase") or ""), re.I)), None)
                     or next((s for s in succ if _is_ph3(s.get("phase"))), None) or (succ[0] if succ else None))
        succ_nm = _cm(lead_succ) if lead_succ else None
        # a GAP-revenue drug must NOT score HIGHER severity than a known small franchise — an unknown stake is
        # at most M, never H (audit: a $113M drug bucketed 'L' while a no-revenue drug bucketed 'H').
        severity = ("H" if (rev and rev >= 5000) else "M" if (rev and rev >= 1000)
                    else "L" if rev else "M")   # franchise at stake (GAP revenue → M, never H)
        # CONCENTRATION bump: a drug that IS most of its company is existential even at a small absolute $
        # (a single-asset biotech's $113M cliff is not 'Low' severity). Raise severity by revenue share. (audit)
        _conc = (_an("revenue_trajectory.json").get(_tid(m)) or {}).get("concentration_pct") or 0
        if _conc >= 0.8:
            severity = "H"
        elif _conc >= 0.4 and severity == "L":
            severity = "M"
        # A multi-source generic/biosimilar WAVE erodes the BASE regardless of an in-house successor — the
        # successor is a franchise BRIDGE, not base protection — so a near-term cliff with a filed wave is NOT
        # 'Defensible'. The filer count + near-term LOE drive probability up even when a Ph3 successor exists.
        if biosim_on_mkt:                                    # biosimilar(s) already marketed → eroding, NOT defensible
            prob, verdict = "H", "Eroding"
        elif (fc >= 3 and loe <= 24) or (not has_succ and (n_rivals >= 2 or loe <= 12)):
            prob, verdict = "H", ("At-risk" if has_succ else "Likely-lost")   # base erodes; successor mitigates the franchise
        elif has_ph3 and n_rivals <= 1 and fc < 3 and loe > 24:
            prob, verdict = "L", "Defensible"               # genuinely defensible: far LOE, no filed wave, no branded rival
        else:
            prob, verdict = "M", "At-risk"
        succ_state = (f"on-market successor {succ_nm}" if succ_onmkt else f"Ph3 successor {succ_nm}" if has_ph3
                      else f"successor {succ_nm} in trials" if has_succ else "no successor detected")
        gen_state = (f"{biosim_on_mkt} {gen_word}(s) on market" if biosim_on_mkt
                     else (gen[0].get('comp_molecule') or gen[0].get('molecule')) if gen else f"{gen_word}s pending")
        out[_tid(m)] = {
            "verdict": verdict, "severity": severity, "probability": prob,
            "reasoning": (f"{succ_state}; {n_rivals} active branded rival(s); LOE {loe}mo"
                          + (f"; {fc} {gen_word} filer(s) filed" if fc else "") + f"; {gen_state}."),
            "factors": [
                {"factor": "Originator successor", "value": succ_state,
                 "source": lead_succ["source"] if lead_succ else "ClinicalTrials.gov (none found)"},
                {"factor": "Competitor pipeline",
                 "value": (f"{n_rivals} Ph2/3 rival(s) — lead {_cm(rivals[0])} ({rivals[0].get('phase')})" if rivals
                           else f"no same-class Ph2/3 rival cited for {m['molecule']} (GAP)"),
                 "source": rivals[0]["source"] if rivals else "ClinicalTrials.gov (none found)"},
                {"factor": f"{gen_word.capitalize()} imminence",
                 "value": f"LOE {loe}mo" + (f" · {fc} {gen_word} filer(s) on record" if fc else ""),
                 "source": m["loe_source"]},
            ],
        }
    return out


def stage_risk(cfg):
    L.write_json(L.PROJECT / cfg["paths"]["analysis_out"] / "risk.json", risk(cfg))


# ── Stage 22 · SWOT (cited, deterministic) → service fit ─────────────────────
_PINNED_SUCC = [None]


def _pinned_succ():
    """The live-acquired same-company successors, loaded once per run (used by competitors/risk/swot)."""
    if _PINNED_SUCC[0] is None:
        from . import successor
        try:
            _PINNED_SUCC[0] = successor.load_pinned() or {}
        except Exception:
            _PINNED_SUCC[0] = {}
    return _PINNED_SUCC[0]


# A genuine pipeline SUCCESSOR is a current/recent asset. NCT ids are ~chronological; a kind=successor cited
# ONLY by an old trial (below ~2014) is the index drug's already-marketed PREDECESSOR mis-detected as a
# successor (e.g. Rexulti's aripiprazole, cited by the 2004 trial NCT00095524), not a real pipeline successor.
_MIN_SUCCESSOR_NCT = 2_000_000


def _successor_is_stale(c):
    """True if a kind=successor candidate is cited only by an OLD trial (a marketed predecessor, not a
    pipeline successor). A successor with a recent trial or no cited NCT (10-K-named) is kept."""
    nums = re.findall(r"NCT0*(\d{3,8})", (c.get("source") or "") + " " + str(c.get("trial_ids") or ""))
    return bool(nums) and min(int(n) for n in nums) < _MIN_SUCCESSOR_NCT


_REPLACE_AUTH = {}


def _replace_auth(m):
    """The successor-authority record for a drug, computed INLINE via replace.replacement (cached per tid) —
    NOT read from the replace.json artifact. The `replace` stage (30) runs AFTER its consumers (competitors
    07, risk 21, swot 22, signals 19), so reading the artifact returned a one-run-stale answer (an Amgen
    biosimilar-of-a-rival kept surfacing as Uplizna's successor for a full run after the filter was fixed).
    Computing inline makes every consumer single-pass-correct and order-independent (same logic the replace
    stage writes to replace.json, so they agree).

    RE-RANK speed-up (feature 011, CI_RERANK=1): the inline compute calls classify/CT.gov per molecule, which
    over the whole universe is the single bottleneck of a re-rank (it dominated a full run.py over 436 mols).
    Replacement authority is STABLE run-to-run, so on a re-rank we seed this cache once from the existing
    replace.json pin (the prior full build): every unchanged molecule becomes a cache-hit and skips the live
    re-compute; only a molecule ABSENT from the pin — a freshly-added target — computes live. Correct because a
    re-rank changes the ranking, not the unchanged molecules' replacement facts."""
    if not _REPLACE_AUTH and os.environ.get("CI_RERANK") == "1":
        try:
            _p = L.PROJECT / L.load_config()["paths"]["analysis_out"] / "replace.json"
            if _p.exists():
                _REPLACE_AUTH.update(L.read_json(_p))
        except Exception:
            pass
    tid = _tid(m)
    if tid not in _REPLACE_AUTH:
        from . import replace as _r
        _REPLACE_AUTH[tid] = _r.replacement(m)
    return _REPLACE_AUTH[tid]


def merged_comps(m):
    """A molecule's competitor set WITH the pinned multi-source successors merged in — so risk, SWOT
    and the competitive landscape all agree on whether a successor exists (no 'no successor' on the risk
    slide while the competitive slide shows one). Deduped by molecule name. A kind=successor that is really
    an old-trial PREDECESSOR (direction error) is dropped so it is never presented as a successor.
    SUCCESSOR AUTHORITY: replace.json is the single source of truth on whether a genuine in-house replacement
    exists (same-company, late-stage, same-indication). When it says NONE, drop every kind=='successor' row
    here — the ONE chokepoint risk/SWOT/lifecycle/buyers/the deck all read — so no surface names a cross-
    company (SEP-363856=Sunovion) or cross-indication (JZP3507) asset as the in-house heir (audit)."""
    _no_succ = _replace_auth(m).get("has_replacement") is False
    comps = [c for c in m.get("competitors", [])
             if not (c.get("kind") == "successor" and (_successor_is_stale(c) or _no_succ))]
    pinned = [] if _no_succ else _pinned_succ().get(_tid(m), [])
    if pinned:
        seen = {re.sub(r"[^a-z0-9]", "", (c.get("comp_molecule") or c.get("molecule") or "").lower()) for c in comps}
        for s in pinned:
            if s.get("kind") == "successor" and _successor_is_stale(s):
                continue
            k = re.sub(r"[^a-z0-9]", "", (s.get("comp_molecule") or "").lower())
            if k and k not in seen:
                comps.append(s)
                seen.add(k)
    return comps


def _is_ph3(phase):
    """Late-stage detector tolerant of 'Ph3' / 'Phase III' / 'Phase 3' / 'Filed' / 'Approved'."""
    return bool(re.search(r"ph(?:ase)?\s*(?:3|iii)\b|filed|approved|submitted", phase or "", re.I))


def _parts(m):
    comps = merged_comps(m)
    return ([c for c in comps if c.get("kind") == "successor"],
            canonical_rivals(comps),                          # SAME canonical filter as scoring + risk
            [c for c in comps if c.get("kind") not in ("successor", "competitor")])


def _cm(c):
    """competitor/successor molecule name — live uses 'comp_molecule', fixtures use 'molecule'."""
    return c.get("comp_molecule") or c.get("molecule") or "?"


def _lead_successor(m):
    """The strongest named in-house successor for a drug — threat=H first, then on-market/approved, then
    a late-stage Ph3/Filed, else the first. Lets copy name 'the successor' CONCRETELY (e.g. milvexian,
    Orpathys, Retatrutide) instead of the generic word. None when no in-house successor is disclosed.
    Gated by replace.json (the authority): when it says NO replacement exists, surface none — and only pick
    from the assets replace.py actually KEPT (its indication / predecessor-subset / molecule-shape filters), so
    the lifecycle narrative never names a cross-indication asset (Entresto → abelacimab, an anti-FXIa
    anticoagulant) that the successors_pipeline block itself dropped (audit consistency fix)."""
    rj = _replace_auth(m)                                     # inline (not the lagging replace.json artifact)
    if rj.get("has_replacement") is False:
        return None
    keep = {(a.get("name") or "").strip().lower() for a in (rj.get("assets") or [])}
    if not keep:
        return None
    succ = [s for s in (_parts(m)[0] or [])
            if (s.get("comp_molecule") or s.get("molecule") or "").strip().lower() in keep]
    if not succ:
        return None
    return (next((s for s in succ if s.get("threat") == "H"), None)
            or next((s for s in succ if re.search(r"market|approved", s.get("phase", "") or "", re.I)), None)
            or next((s for s in succ if _is_ph3(s.get("phase"))), None)
            or succ[0])


def _succ_label(s):
    """A compact 'Name (Phase)' label for a successor, clipped for client copy — the phase parenthetical
    (e.g. '(Phase 3b/4 head-to-head SELECT-SWITCH study)') is stripped so the label stays tight."""
    nm = _cm(s)[:42]
    ph = re.sub(r"\s*\(.*", "", (s.get("phase") or "")).strip()[:26]
    return f"{nm} ({ph})" if ph else nm


def _target_facts(m):
    """The facts a capability `fit` rule evaluates against (capabilities.yaml)."""
    succ, rivals, gen = _parts(m)
    generic_threat = bool(gen) or any("generic" in _cm(c).lower() for c in m["competitors"])
    return {"has_successor": bool(succ), "rivals": len(rivals), "generics": len(gen),
            "generic_threat": generic_threat, "loe_months": m["loe_months"],
            "revenue_musd": _rev_of(m), "modality": m.get("modality", "small_molecule")}


def _persona_cliff(m, brand):
    """A cited, drug-specific tail for a role-based persona's decision_driver, so an operational persona
    names THIS molecule's cliff (not just the brand substituted into a stage template)."""
    bio = "biosimilar" if m.get("modality") == "biologic" else "ANDA"
    fc = _filer_count(m.get("competitors") or [])
    loe = m.get("loe_months")
    cliff = f"{loe}mo to LOE" if isinstance(loe, (int, float)) else "at LOE"
    return f" — {brand} faces {fc} {bio} filer(s) at {cliff}" if fc else f" — {brand} {cliff}"


def bind_use_case(use_case, m):
    """Append a CITED, drug-specific clause to a static capabilities.yaml service use_case so it differs
    drug-to-drug instead of repeating one blurb on hundreds of drugs ('Defend the franchise…' → '… —
    Eliquis vs 13 ANDA filers at the 19-mo cliff'). Shared by service_fit (SWOT) + lifecycle + capmatch."""
    if not m or not use_case:
        return use_case
    # modality-correct the static catalog text: a small-molecule pill faces GENERICS, never biosimilars
    # (capabilities.yaml says 'biosimilar entry timing' generically — wrong on an AED/anticoagulant). audit.
    if m.get("modality") != "biologic":
        use_case = re.sub(r"\bbiosimilars?\b", lambda mo: "generics" if mo.group(0).endswith("s") else "generic", use_case, flags=re.I)
    brand, loe = m.get("brand"), m.get("loe_months")
    bio = "biosimilar" if m.get("modality") == "biologic" else "ANDA"
    fc = _filer_count(m.get("competitors") or [])
    rivals = canonical_rivals(merged_comps(m))
    if fc:
        threat = f"{fc} {bio} filer(s)"
    elif rivals:
        threat = f"{_cm(rivals[0])}{(' + ' + str(len(rivals) - 1) + ' rival(s)') if len(rivals) > 1 else ''}"
    else:
        threat = None
    cliff = f"the {loe}-mo cliff" if isinstance(loe, (int, float)) else "its cliff"
    tail = f"{brand} vs {threat} at {cliff}" if threat else f"{brand} at {cliff}"
    out = f"{use_case} — {tail}"
    low = use_case.lower()
    # #G1 — name the in-house successor CONCRETELY where the service is about the successor / loyalty /
    # replacement (the static template says only 'the successor'; the pinned successor names it).
    lead = _lead_successor(m)
    if lead and re.search(r"successor|loyalty|replace|buy-vs-build|in-licens", low):
        nm = _succ_label(lead)
        out = out.replace("the successor", nm) if "the successor" in out else f"{out}; your own {nm} is the named bridge"
    # #G2 — quote the modelled erosion MAGNITUDE where the service is about erosion / defend / replace
    # economics (the template says 'the franchise's own erosion math'; erosion.json carries the number).
    if re.search(r"erosion|economics|defend|replace|rnpv|war-?game|threat", low):
        er = _an("erosion.json").get(_tid(m)) or {}
        anchor, ry = er.get("anchor_musd"), (er.get("retained_by_year") or [])
        if anchor and ry:
            out = f"{out} (${_fmt_musd(anchor)}M at risk, ~{ry[0] * 100:.0f}% retained yr1)"
    return out


def service_fit(m):
    """Top-3 fitting BL services from the capability MANIFEST (data, not code). Each service's
    declarative `fit` rule is evaluated against the target's facts; ties break by id, so the
    result is deterministic + reproducible. Add/retire a service in capabilities.yaml — no code."""
    facts = _target_facts(m)
    svcs = L.load_capabilities().get("services", [])
    fit = [s for s in svcs if L.eval_fit(s.get("fit", {"always": True}), facts)]
    fit.sort(key=lambda s: (s.get("priority", 100), s.get("id", "")))
    return [(bind_use_case(s.get("use_case", s["name"]), m), s["name"], s.get("status", "live")) for s in fit[:3]]


# ── SWOT signal loaders + date math (a cliff-defense SWOT draws on the whole per-target dossier) ───────
_AN_CACHE: dict = {}
_MON = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def _an(name):
    """Cached load of an analysis file → dict keyed by target_id (or {} if absent)."""
    if name not in _AN_CACHE:
        p = L.ROOT / "run" / "analysis" / name
        _AN_CACHE[name] = L.read_json(p) if p.exists() else {}
    return _AN_CACHE[name]


def _an_jsonl(name):
    if ("jsonl:" + name) not in _AN_CACHE:
        p = L.ROOT / "run" / "analysis" / name
        _AN_CACHE["jsonl:" + name] = {r.get("target_id"): r for r in L.read_jsonl(p)} if p.exists() else {}
    return _AN_CACHE["jsonl:" + name]


def _ob_excl():
    if "_ob" not in _AN_CACHE:
        p = L.ROOT / "run" / "enrichment" / "ob_exclusivity.json"
        _AN_CACHE["_ob"] = L.read_json(p) if p.exists() else {}
    return _AN_CACHE["_ob"]


def _parse_ym(s):
    """(year, month) from '2028-01' / 'Oct 17, 2028' / '2028'; None on failure."""
    if not s:
        return None
    s = str(s).strip()
    m = re.match(r"^(\d{4})-(\d{1,2})", s)
    if m:
        return (int(m.group(1)), int(m.group(2)))
    m = re.match(r"^([A-Za-z]{3})[a-z]*\.?\s+\d{1,2},?\s+(\d{4})", s)
    if m:
        return (int(m.group(2)), _MON.get(m.group(1).lower(), 1))
    m = re.match(r"^(\d{4})\b", s)
    return (int(m.group(1)), 1) if m else None


def _months_between(a, b):
    """Whole months from date a to date b (b − a); None if either is unparseable."""
    pa, pb = _parse_ym(a), _parse_ym(b)
    return (pb[0] - pa[0]) * 12 + (pb[1] - pa[1]) if (pa and pb) else None


def swot(cfg):
    """Per-molecule 4-quadrant SWOT — a CLIFF-DEFENSE read, not a template. Every bullet is true of THIS
    drug only and traces to a cited signal that differs drug-to-drug: the settlement runway (two dates),
    the exclusivity stack, a real named successor, the concentration share, the modelled erosion slope, the
    named rivals/filers. A quadrant emits ONLY the rules whose signal is real + cited; it never pads with a
    restatement — a thin drug-specific last-resort fills S/O/W/T solely to satisfy the non-empty gate."""
    eros, thr, traj = _an("erosion.json"), _an("threats.json"), _an("revenue_trajectory.json")
    excl, obx = _an_jsonl("exclusivity.jsonl"), _ob_excl()
    out = {}
    for m in load_universe(cfg):
        if not geo_allowed(m["hq_country"]):
            continue
        tid, tk = _tid(m), m["ticker"]
        rev, loe = _rev_of(m), m["loe_months"]
        succ = _parts(m)[0]
        has_succ = bool(succ)
        ph3 = next((s for s in succ if _is_ph3(s.get("phase"))), None)
        succ_onmkt = next((s for s in succ if re.search(r"market|approved", (s.get("phase") or ""), re.I)), None)
        bio = "biosimilar" if m.get("modality") == "biologic" else "generic"
        ex, er, th = excl.get(tid) or {}, eros.get(tid) or {}, thr.get(tid) or {}
        eff, sp = ex.get("effective_loe"), ex.get("single_patent_loe")
        src_loe = m["loe_source"]
        bench = er.get("benchmark")
        er_src = (bench.get("source") if isinstance(bench, dict) else bench) or th.get("source") or src_loe
        S, W, O, T = [], [], [], []

        # ── S — what genuinely extends/backs the runway (never the at-risk revenue number) ──────────────
        gap = _months_between(sp, eff)
        if ex.get("settlement_adjusted") and gap and gap >= 2:
            S.append({"point": f"A disclosed settlement pushes real {bio} entry to {eff} — {gap} months past the {sp} patent expiry, more protected runway than the bare patent shows",
                      "source": m.get("loe_caveat") or f"{tk} 10-K settlement disclosure"})
        layers = [(o.get("date"), o.get("label"), o.get("source")) for o in (obx.get(tid) or []) if o.get("date")]
        beyond = [(d, lab, s) for d, lab, s in layers if (_months_between(sp, d) or 0) > 0]
        if beyond:
            d, lab, s = max(beyond, key=lambda x: _parse_ym(x[0]) or (0, 0))
            S.append({"point": f"{(lab or 'Exclusivity').capitalize()} runs to {d} — {_months_between(sp, d)}mo past the composition patent; a live label-protection lever",
                      "source": s})
        lead_succ = succ_onmkt or ph3                          # name the on-market one if it exists, else the Ph3
        if lead_succ:
            S.append({"point": f"{'On-market' if succ_onmkt else 'Ph3'} in-house successor {_cm(lead_succ)} ({lead_succ.get('phase')}) — a bridge the company already owns",
                      "source": lead_succ["source"]})
        if not S:
            # #G4 — no settlement runway, exclusivity layer or in-house successor to cite, so the honest
            # Strength is the REMAINING EXCLUSIVITY RUNWAY — dated, with the filer wave + modelled retention
            # it buys time against. Binds loe/eff/filers/retention (drug-specific), never a generic moat
            # claim on a possibly-mis-tagged class.
            fc0 = th.get("filer_count") or _filer_count(m.get("competitors") or [])
            wave = f"the {fc0}-{bio}-filer wave" if fc0 else f"{bio} entry"
            ry0 = (er.get("retained_by_year") or [None])[0]
            floor = f"; modelled to retain only ~{ry0 * 100:.0f}% of year-1 revenue once they land" if ry0 else ""
            date_clause = f" (to {eff})" if eff else ""
            runway = f"{loe}mo of runway{date_clause}" if isinstance(loe, (int, float)) else f"runway to {eff}" if eff else "its remaining runway"
            S.append({"point": f"{m['brand']} is still single-source — {runway} before {wave}{floor}; the window to act, not a permanent moat",
                      "source": src_loe})

        # ── W — how exposed + how fast ──────────────────────────────────────────────────────────────────
        if not has_succ:
            _mag = f"${_fmt_musd(rev)}M of {m['brand']} revenue" if rev else f"the {m['brand']} franchise"
            W.append({"point": f"No Ph2/3 successor behind {_mag} — the post-LOE base has no internal replacement to migrate to",
                      "source": "ClinicalTrials.gov + 10-K (no same-company Ph2/3 successor on record)"})
        conc = (traj.get(tid) or {}).get("concentration_pct")
        if conc and conc >= 0.20:
            W.append({"point": f"{m['brand']} = {conc * 100:.0f}% of all {m['company']} revenue — this one cliff is company-defining, not absorbable",
                      "source": f"{tk} 10-K (product ÷ total revenue)"})
        ry = er.get("retained_by_year") or []
        if ry and er.get("filer_count"):
            anchor = er.get("anchor_musd")
            lost = f" — ${_fmt_musd(anchor * (1 - ry[0]))}M of the ${_fmt_musd(anchor)}M base gone in year one" if anchor else " — a fast slope, not a gentle fade"
            W.append({"point": f"Modelled year-1 retention only ~{ry[0] * 100:.0f}% under {er['filer_count']} {bio} filer(s){lost}",
                      "source": er_src})
        # the successor-is-pre-launch weakness is only added when W is otherwise thin — the named successor
        # already carries Strengths + Opportunities, so a 3rd mention here reads as padding (audit: dedup).
        if has_succ and not succ_onmkt and len(W) < 2:
            W.append({"point": f"{_cm(succ[0])} is {succ[0].get('phase')}, not yet on market — the base starts eroding at LOE while the replacement is still pre-launch",
                      "source": succ[0]["source"]})
        if not W:
            # don't assert 'no disclosed offset' when the Strengths already cite one (a settlement runway, a
            # beyond-patent exclusivity layer, an in-house successor) — that contradicts the same panel (audit).
            _has_offset = any(w in s.get("point", "").lower() for s in S
                              for w in ("successor", "exclusivity", "settlement", "runway", "past the", "single-source"))
            W.append({"point": (f"Single-asset cliff — {m['brand']} IS the franchise; the disclosed offsets only soften the {loe}-month slope, they don't replace the eroding base"
                                if _has_offset else
                                f"Single-asset cliff — {m['brand']} carries the franchise to LOE in {loe} months with no disclosed offset"),
                      "source": src_loe})

        # ── O — the timed, asset-named defense play (never the identical 'defend the {TA} franchise') ────
        if has_succ:
            nm = _cm(succ_onmkt) if succ_onmkt else _cm(succ[0])
            O.append({"point": f"Begin the switch to {nm} 2-4 quarters before the {eff or str(loe) + '-month'} entry — capture the migrating {m['brand']} base internally, not to a generic",
                      "source": (succ_onmkt or succ[0])["source"]})
        eu = ex.get("eu_effective_loe")
        eg = _months_between(eu, eff) if (eu and eff) else None
        if eg is not None and abs(eg) >= 3:
            O.append({"point": f"EU cliff {eu} is ~{abs(eg)}mo {'behind' if eg > 0 else 'ahead of'} the US {eff} — run the later-region franchise harder and stagger the successor switch",
                      "source": f"{tk} exclusivity (US vs EU effective LOE)"})
        mou = next(((o.get("date"), o.get("label"), o.get("source")) for o in (obx.get(tid) or [])
                    if (o.get("code") or "").startswith(("M-", "I-", "PED", "NPP", "ODE"))
                    and (_months_between(sp, o.get("date")) or 0) > 0), None)
        if mou:
            O.append({"point": f"A {mou[1]}-protected indication holds to {mou[0]} while the broad label opens to {bio}s — defend the durable floor under the erosion curve",
                      "source": mou[2]})
        if not O:                                              # honest GAP — no successor, no EU-stagger, no MoU moat cited
            _threat = f"the {th['filer_count']}-filer {bio} queue" if th.get("filer_count") else f"{bio} entry"
            O.append({"point": f"No in-house successor, EU-stagger or method-of-use moat cited for {m['brand']} — the only lever left is share-retention economics on the base eroding to {_threat}",
                      "source": src_loe})

        # ── T — who is coming + how fast (junk-filtered + NAMED, modality-correct) ───────────────────────
        rivals = canonical_rivals(merged_comps(m))
        if rivals:
            lead = rivals[0]
            extra = f" + {len(rivals) - 1} other branded rival(s)" if len(rivals) > 1 else ""
            T.append({"point": f"Branded rival {_cm(lead)} ({lead.get('sponsor')}, {lead.get('phase')}){extra} contesting the class",
                      "source": lead.get("source") or "ClinicalTrials.gov"})
        fc = th.get("filer_count")
        if fc:
            # NAME the filers when the openFDA Drugs@FDA enrichment has them (generics) or the CT.gov biosimilar
            # detail does (biologics) — a named queue ('incl. Aurobindo, Dr Reddy's, Zydus') beats a bare count.
            gf = (m.get("generic_filers") or {}).get("active") if m.get("modality") != "biologic" else None
            detail = m.get("biosimilars_in_development_detail")
            devs = ([d["applicant"] for d in gf] if gf
                    else (detail.get("developers") if isinstance(detail, dict) else None))
            dev = (" incl. " + ", ".join(devs[:4])) if devs else ""
            src = th.get("source") or f"{tk} FDA Orange/Purple Book"
            if gf:
                src += " · named: openFDA Drugs@FDA"
            T.append({"point": f"{fc} {bio} filer(s){dev} on record — the multi-source wave that drives the cliff",
                      "source": src})
        # fast-erosion threat — carry a DISTINCT signal (the filer COUNT → speed), not the year-1 retention %
        # that the W erosion-slope bullet already states (no cross-quadrant duplication).
        if (th.get("erosion_speed") == "fast" or (fc or 0) >= 4) and not (ry and er.get("filer_count")):
            T.append({"point": f"{fc or 'Multiple'} filers → fast multi-source erosion — the count, not the patent date, sets the slope and the urgency window",
                      "source": er_src})
        if not T:                                              # honest GAP — no named rival + no cited filer for this molecule
            T.append({"point": f"No same-class rival or {bio} filer cited for {m['brand']} — the only threat on record is the dated cliff ({eff or str(loe) + 'mo'})",
                      "source": src_loe})

        out[tid] = {"S": S[:4], "W": W[:4], "O": O[:4], "T": T[:4],
                    "service_fit": [{"use_case": u, "bl_service": s, "status": st} for u, s, st in service_fit(m)]}
    return out


def stage_swot(cfg):
    L.write_json(L.PROJECT / cfg["paths"]["analysis_out"] / "swot.json", swot(cfg))


# ── Stage 23 · company rollup (drug-first → companies by cliff exposure) ──────
def _archetype_facts(cfg):
    """Per-ticker evidence for the company archetype, over the FULL portfolio (not just at-risk):
    TA spread, portfolio breadth, late-stage pipeline depth, R&D intensity, and M&A posture. Every
    fact is derived from the universe so each archetype is evidence-based, never a default."""
    fb = {}
    for m in load_universe(cfg):
        if not geo_allowed(m["hq_country"]):
            continue
        f = fb.setdefault(m["ticker"], {"tas": {}, "rd": None, "ma": 0, "breadth": 0, "pipeline": 0})
        f["breadth"] += 1                                       # every marketed molecule = full-portfolio breadth
        ta = m.get("therapeutic_area") or "Unclassified"
        if ta != "Unclassified":                               # only classified TAs count toward spread
            f["tas"][ta] = f["tas"].get(ta, 0) + 1
        if m.get("rd_intensity"):
            f["rd"] = m["rd_intensity"]
        succ, _, _ = _parts(m)                                  # late-stage successors = pipeline depth signal
        f["pipeline"] += sum(1 for s in succ if _is_ph3(s.get("phase", "")))
        for s in m.get("signals", []):
            if re.search(r"acquisition|completed an acquisition|material definitive agreement", s.get("headline", ""), re.I):
                f["ma"] += 1
    return fb


def company_archetypes(cfg, rows):
    """Per-TICKER evidence-based archetype, keyed by ticker. The single source of truth used by
    BOTH `ranking` (to stamp each target row) and `companies` (the company rollup), so a target and
    its parent never disagree. `rows` = the ranked targets (carries at-risk count = cliff_exposure).
    Returns {ticker: {archetype, lead_narrative, entry_tier, archetype_facts, archetype_signals}}."""
    from . import archetype
    fb = _archetype_facts(cfg)
    at_risk = {}
    for t in rows:
        at_risk[t["ticker"]] = at_risk.get(t["ticker"], 0) + 1
    out = {}
    for tkr in sorted(set(list(fb) + list(at_risk))):
        f = fb.get(tkr, {"tas": {}, "rd": None, "ma": 0, "breadth": 0, "pipeline": 0})
        cliff = at_risk.get(tkr, 0)
        breadth = f["breadth"] or cliff or 1                    # full-portfolio molecule count
        # ta_concentration = top-TA share over the FULL portfolio (breadth), so a single-asset
        # company is 1.0 (caught first as Single-Asset Biotech), and a broad incumbent like ABBV
        # (top TA 4 of 16) reads ~0.25 — NOT a Specialist.
        ta_conc = round((max(f["tas"].values()) if f["tas"] else 0) / breadth, 3)
        distinct_tas = len(f["tas"])
        rd = f["rd"]
        facts = {"rd_intensity": rd["intensity"] if rd else 0, "ma_events": f["ma"],
                 "cliff_exposure": cliff, "ta_concentration": ta_conc,
                 "portfolio_breadth": breadth, "distinct_tas": distinct_tas,
                 "pipeline_depth": f["pipeline"]}
        signals = [{"name": "cliff_exposure", "value": cliff, "source": "dk rank (Orange Book / openFDA BLA)"},
                   {"name": "portfolio_breadth", "value": breadth, "source": "dk universe (marketed molecules)"},
                   {"name": "distinct_tas", "value": distinct_tas, "source": "openFDA TA classification"},
                   {"name": "ta_concentration", "value": ta_conc, "source": "openFDA TA classification (top-TA share of full portfolio)"}]
        if f["pipeline"]:
            signals.append({"name": "pipeline_depth", "value": f["pipeline"], "source": "ClinicalTrials.gov late-stage successors"})
        if rd:
            signals.append({"name": "rd_intensity", "value": rd["intensity"], "source": rd["source"]})
        if f["ma"]:
            signals.append({"name": "ma_events", "value": f["ma"], "source": "SEC 8-K (acquisitions/agreements)"})
        ai = archetype.assign(tkr, facts, signals)
        out[tkr] = {"archetype": ai["archetype"], "lead_narrative": ai["lead_narrative"],
                    "entry_tier": ai["entry_tier"], "archetype_facts": facts,
                    "archetype_signals": ai["signals"]}
    return out


def companies(cfg):
    """Roll the ranked molecules up to companies: #at-risk, Σ revenue-at-risk, best tier, exposure,
    and a strategic ARCHETYPE (004) from cited public signals → pitch narrative + entry tier."""
    rows, _ = ranking(cfg)
    arch = company_archetypes(cfg, rows)
    tot = company_mod.totals(cfg)                            # {ticker: company total $M} — same denominator company.py uses
    by = {}
    for t in rows:
        c = by.setdefault(t["ticker"], {
            "ticker": t["ticker"], "company": t["company"], "hq_country": t["hq_country"],
            "at_risk_molecules": 0, "revenue_at_risk_musd": 0.0, "best_tier": "E", "exposure": 0,
            "soonest_loe_months": 999, "_rev_seen": False})
        # roll up the at-risk metrics over CLIFF-segment molecules only — an already-off-patent 'retention'
        # drug (loe_months==0, biosimilars on market for years) is NOT an upcoming cliff and must not pull
        # soonest_loe to 0 or inflate the count (audit: NVO showed '0mo cliff' when its real cliff is 67mo).
        if (t.get("segment") or "cliff") != "cliff":
            continue
        c["at_risk_molecules"] += 1
        # size the at-risk $ the same way every other view does: cited 10-K worldwide revenue when we have
        # it, else the CMS US public-payer spend PROXY (ESTIMATED lower bound) — so a company whose cliff
        # drugs are proxy-only (AZN, Roche, Boehringer) isn't shown as 'GAP' while the cliff-map/list paint
        # the proxy for the very same drugs. A proxy contribution flags the roll-up basis as ESTIMATED.
        # EXCLUDE a gross-alliance line that exceeds the company's OWN total (Dupixent $17.8B > REGN $14.3B,
        # a Sanofi-collaboration figure booked only fractionally by the filer) — counting it gross made
        # cliff_share_pct > 100%. It stays on the drug card with its caveat; here it's kept off the $ roll-up
        # so this number reconciles with company.cliff_share_pct (same basis, same denominator).
        prox = (t.get("us_payer_spend") or {}).get("us_payer_spend_musd")
        rev = t["market_usd_m"]
        ctot = tot.get(t["ticker"])
        if rev and ctot and rev > ctot:
            c.setdefault("_excl_alliance", []).append(t["molecule"])
        elif rev:
            c["revenue_at_risk_musd"] += rev
            c["_rev_seen"] = True
        elif prox:
            c["revenue_at_risk_musd"] += float(prox)
            c["_rev_seen"] = True
            c["_proxy_used"] = True
        if t["tier"] < c["best_tier"]:
            c["best_tier"] = t["tier"]
        c["exposure"] += t["composite"]
        # retention drugs (biosimilars already on market) were already `continue`d above, so every row here is
        # a CLIFF-segment drug — include months==0 (a settlement-driven generic entry that has just landed,
        # e.g. Revlimid/Januvia/Entresto) so the company's 'soonest cliff' reflects the drug at cliff NOW,
        # not a later one. (The >0 guard wrongly hid these; retention-at-0 never reaches this line.)
        if isinstance(t["loe_months"], (int, float)):
            c["soonest_loe_months"] = min(c["soonest_loe_months"], t["loe_months"])
    # a company whose at-risk drugs are ALL retention (already past LOE) has no upcoming cliff — it does not
    # belong in the cliff roll-up (and would fail the >=1-molecule gate); drop it. Rank by the DISPLAYED $
    # (revenue-at-risk, highest first); companies with neither cited revenue nor a proxy (true GAP) sort last,
    # ordered among themselves by dk cliff-exposure — so the card order always tracks the number on the card.
    out = sorted((c for c in by.values() if c["at_risk_molecules"] > 0),
                 key=lambda c: (not c.get("_rev_seen"), -c["revenue_at_risk_musd"], -c["exposure"], c["ticker"]))
    for c in out:                                            # GAP (None) when no cliff molecule carried a cited revenue
        c["revenue_basis"] = ("estimated" if c.get("_proxy_used") else "cited") if c.get("_rev_seen") else None
        c["revenue_at_risk_musd"] = round(c["revenue_at_risk_musd"], 1) if c.pop("_rev_seen", False) else None
        c["revenue_at_risk_excludes"] = c.pop("_excl_alliance", None)   # gross-alliance drug(s) held off the ratio
        c.pop("_proxy_used", None)
        if c["soonest_loe_months"] == 999:
            c["soonest_loe_months"] = None
    for i, c in enumerate(out, 1):
        c["rank"] = i
        c.update(arch[c["ticker"]])
    return out


def stage_companies(cfg):
    L.write_json(L.PROJECT / cfg["paths"]["analysis_out"] / "companies.json", companies(cfg))


# 006 — commercial-intelligence depth stages (each module is self-contained; lazy `import stages`)
from . import exclusivity
from . import threats
from . import company as company_mod
from . import revtrend
from . import erosion
from . import franchise
from . import replace as replace_mod
from . import triggers as triggers_mod
from . import lineage as lineage_mod
from . import lifecycle as lifecycle_mod
from . import capmatch as capmatch_mod
from . import coverage as coverage_mod
from . import blfit as blfit_mod
from . import transcripts as transcripts_mod

STAGE_FUNCS = {"catalog": stage_catalog, "model": stage_model, "loe": stage_loe,
               "market": stage_market, "competitors": stage_competitors,
               "ranking": stage_ranking, "pitch": stage_pitch, "people": stage_people,
               "signals": stage_signals, "buyers": stage_buyers, "risk": stage_risk,
               "swot": stage_swot, "companies": stage_companies,
               # 006
               "exclusivity": exclusivity.stage_exclusivity, "threats": threats.stage_threats,
               "company": company_mod.stage_company, "revtrend": revtrend.stage_revtrend,
               "erosion": erosion.stage_erosion, "franchise": franchise.stage_franchise,
               "replace": replace_mod.stage_replace, "triggers": triggers_mod.stage_triggers,
               "lineage": lineage_mod.stage_lineage, "lifecycle": lifecycle_mod.stage_lifecycle,
               "capmatch": capmatch_mod.stage_capmatch, "coverage": coverage_mod.stage_coverage,
               "blfit": blfit_mod.stage_blfit, "earnings": transcripts_mod.stage_earnings}
