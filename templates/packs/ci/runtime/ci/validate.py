"""validate.py — the gate engine.  Exit 0 = all pass · 1 = ≥1 failure · 2 = usage.

Each gate = schema-validate + the domain invariants that matter. The anti-hallucination
gates: substring-verification (market) and byte-equal reproducibility (market, ranking).
"""
from __future__ import annotations
import json
import sys

from . import ci_lib as L
from . import stages


def _data(cfg):
    return L.PROJECT / cfg["paths"]["data_out"]


def _an(cfg):
    return L.PROJECT / cfg["paths"]["analysis_out"]


def _fmt(v):
    return f"{int(v):,}"


def check_catalog(cfg) -> list:
    f = []
    man = L.read_json(_data(cfg) / "manifest.json")
    f += L.schema_validate(man, L.load_schema("manifest"))
    if man["count"] != len(man["files"]):
        f.append("count != len(files)")
    root = L.PROJECT / cfg["paths"]["input_root"]
    on_disk = {str(p.relative_to(L.PROJECT)) for p in root.rglob("*") if p.is_file()}
    if on_disk - {x["path"] for x in man["files"]}:
        f.append(f"unindexed: {sorted(on_disk - {x['path'] for x in man['files']})[:3]}")
    return f


def check_model(cfg) -> list:
    f = []
    m = L.read_json(_an(cfg) / "model.json")
    tickers = {c["ticker"] for c in m["companies"]}
    for mol in m["molecules"]:                      # 0 orphans: every molecule → a company
        if mol["ticker"] not in tickers:
            f.append(f"orphan molecule {mol['molecule']} (ticker {mol['ticker']})")
    if not m["molecules"]:
        f.append("no molecules")
    return f


def check_loe(cfg) -> list:
    f = []
    rows = L.read_jsonl(_an(cfg) / "loe-matrix.jsonl")
    uni = {x["molecule"] for x in stages.load_universe(cfg)}
    seen = {r["molecule"] for r in rows}
    if uni - seen:
        f.append(f"unclassified molecules: {sorted(uni - seen)}")
    for r in rows:
        if not r.get("window") or not r.get("source"):
            f.append(f"{r['molecule']}: missing window/source")
    return f


def check_market(cfg) -> list:
    f = []
    ao = _an(cfg)
    ev = L.read_jsonl(ao / "evidence-ledger.jsonl")
    ml = L.read_jsonl(ao / "metric-ledger.jsonl")
    evs, ms = L.load_schema("evidence-ledger"), L.load_schema("metric-ledger")
    for e in ev:
        f += L.schema_validate(e, evs)
    for m in ml:
        f += L.schema_validate(m, ms)

    # Anti-hallucination: a CONFIRMED revenue figure must be a LITERAL substring of its own cited quote
    # (thousands separators — comma OR the European space — normalized). The quote+source come from the
    # verified drug_revenue.json pin (substring-checked against the 10-K/20-F at acquisition) rather than the
    # raw universe filing excerpt, so the in-snapshot reproducible check is figure-in-quote (a value that
    # disagrees with its quote, the milestone/intangible bug, is caught here). A figure NOT in its quote is
    # ATTRIBUTED (company-stated, rounded prose) — never CONFIRMED.
    def _qn(s):
        return _re.sub(r"(?<=\d)[ ,](?=\d)", "", str(s or ""))
    for e in ev:
        if e["label"] == "CONFIRMED":
            if not e.get("quote"):
                f.append(f"{e['cit_id']}: CONFIRMED with no quote")
            elif e.get("value") is None or str(int(round(float(e["value"])))) not in _qn(e["quote"]):
                f.append(f"{e['cit_id']}: value {e.get('value')} not a substring of its quote (must be ATTRIBUTED, not CONFIRMED)")
            if not e["verified"]:
                f.append(f"{e['cit_id']}: CONFIRMED but verified=false")

    # reproducibility — re-derive metrics, compare byte-equal
    fresh = {m["metric_id"]: m for m in stages.market_metrics(cfg)}
    for m in ml:
        if m["query_ref"] != m["metric_id"]:
            f.append(f"{m['metric_id']}: query_ref != metric_id")
        fr = fresh.get(m["metric_id"])
        if fr is None:
            f.append(f"{m['metric_id']}: not reproducible (absent)")
        elif json.dumps(fr["value"], sort_keys=True) != json.dumps(m["value"], sort_keys=True):
            f.append(f"{m['metric_id']}: not reproducible ({m['value']} != {fr['value']})")
        c = m["confidence"]
        if c["headline"] != sum(c["dims"].values()) * 4:
            f.append(f"{m['metric_id']}: confidence headline != sum*4")
    return f


def check_competitors(cfg) -> list:
    f = []
    rows = L.read_jsonl(_an(cfg) / "competitors.jsonl")
    csch, ssch = L.load_schema("competitor"), L.load_schema("successor")
    for r in rows:
        for c in r["competitors"]:
            f += L.schema_validate(c, ssch if c.get("kind") == "successor" else csch,
                                   f"{r['molecule']}/{c.get('comp_molecule') or c.get('molecule')}")
            if not c.get("source"):                  # 0 uncited competitor claims
                f.append(f"{r['molecule']}: uncited competitor {c.get('molecule')}")
            if c.get("threat") not in ("H", "M", "L"):
                f.append(f"{r['molecule']}: bad threat {c.get('threat')}")
    return f


def check_ranking(cfg) -> list:
    f = []
    ao = _an(cfg)
    targets = L.read_json(ao / "targets.json")
    details = L.read_json(ao / "scoring_details.json")
    fresh, fdet = stages.ranking(cfg)                # reproducibility
    by_id = {t["target_id"]: t for t in targets}
    for fr in fresh:
        t = by_id.get(fr["target_id"])
        if not t:
            f.append(f"{fr['target_id']}: missing from targets.json")
            continue
        if t["composite"] != fr["composite"] or t["tier"] != fr["tier"]:
            f.append(f"{fr['target_id']}: ranking not reproducible")
    # geo filter: 0 excluded-country items
    for t in targets:
        if not stages.geo_allowed(t["hq_country"]):
            f.append(f"{t['target_id']}: excluded geo {t['hq_country']} present in ranking")
    # per-factor provenance present (one row per enabled scoring domain — config-driven)
    n_dom = len(stages.scoring_domains(cfg))
    for t in targets:
        d = details.get(t["target_id"], [])
        if len(d) != n_dom:
            f.append(f"{t['ticker']}: expected {n_dom} factor rows, got {len(d)}")
        for row in d:
            for k in ("domain", "raw", "points", "max", "confidence", "source", "metric_id"):
                if k not in row:
                    f.append(f"{t['ticker']}: factor row missing {k}")
        if t["composite"] != sum(t["subscores"].values()):
            f.append(f"{t['ticker']}: composite != sum(subscores)")
    return f


def check_pitch(cfg) -> list:
    f = []
    live = {s["name"] for s in L.load_capabilities().get("services", [])}   # the manifest IS the catalog
    metric_ids = {m["metric_id"] for m in L.read_jsonl(_an(cfg) / "metric-ledger.jsonl")}
    chunks = list((_an(cfg) / "kb-chunks").glob("pitch_*.json"))
    if not chunks:
        f.append("no pitch chunks")
    for cp in chunks:
        ch = L.read_json(cp)
        uc = ch.get("use_cases", [])
        if len(uc) != 3:                              # exactly 3 use-cases
            f.append(f"{ch['chunk_id']}: expected 3 use-cases, got {len(uc)}")
        for u in uc:
            if u["bl_service"] not in live:           # mapped to a real BL service
                f.append(f"{ch['chunk_id']}: unknown bl_service {u['bl_service']}")
            if u["status"] not in ("live", "coming"):
                f.append(f"{ch['chunk_id']}: bad status {u['status']}")
        mrefs, _ = L.find_citations(ch["headline"])   # citations resolve
        for r in mrefs:
            if r not in metric_ids:
                f.append(f"{ch['chunk_id']}: unresolved [m:{r}]")
    return f


def check_people(cfg) -> list:
    f = []
    by_t = L.read_json(_an(cfg) / "people.json")
    for tk, ppl in by_t.items():
        for p in ppl:
            if not p.get("source"):                  # 0 uncited people
                f.append(f"{tk}: uncited person {p.get('name')}")
            # synthetic profile must be citation-grounded (carry a [source] tag)
            if "[" not in p.get("profile", ""):
                f.append(f"{tk}: profile for {p.get('name')} not citation-grounded")
    return f


def check_signals(cfg) -> list:
    f = []
    by_t = L.read_json(_an(cfg) / "signals.json")
    for tk, sigs in by_t.items():
        for s in sigs:
            if not s.get("source"):
                f.append(f"{tk}: uncited signal")
    return f


def check_buyers(cfg) -> list:
    f = []
    by_t = L.read_json(_an(cfg) / "buyers.json")
    for tk, bs in by_t.items():
        if not bs:
            f.append(f"{tk}: no buyer personas")
        for b in bs:
            if not b.get("role") or not b.get("decision_driver"):
                f.append(f"{tk}: buyer persona missing role/decision_driver")
    return f


def check_risk(cfg) -> list:
    f = []
    by_t = L.read_json(_an(cfg) / "risk.json")
    rsch = L.load_schema("risk")
    for tid, r in by_t.items():
        f += L.schema_validate(r, rsch, tid)
    fresh = stages.risk(cfg)
    for tid, r in fresh.items():                       # reproducible
        if tid not in by_t:
            f.append(f"{tid}: missing risk")
        elif by_t[tid]["verdict"] != r["verdict"]:
            f.append(f"{tid}: risk verdict not reproducible")
    for tid, r in by_t.items():
        if r["verdict"] not in ("Defensible", "At-risk", "Likely-lost", "Eroding"):
            f.append(f"{tid}: bad verdict {r['verdict']}")
        if r["severity"] not in ("H", "M", "L") or r["probability"] not in ("H", "M", "L"):
            f.append(f"{tid}: bad severity/probability")
        for fct in r["factors"]:                       # 0 uncited risk factors
            if not fct.get("source"):
                f.append(f"{tid}: uncited risk factor {fct.get('factor')}")
    return f


def check_swot(cfg) -> list:
    f = []
    by_t = L.read_json(_an(cfg) / "swot.json")
    swsch, sfsch = L.load_schema("swot"), L.load_schema("service_fit")
    for tid, sw in by_t.items():
        f += L.schema_validate(sw, swsch, tid)
        for u in sw.get("service_fit", []):
            f += L.schema_validate(u, sfsch, f"{tid}/service_fit")
    for tid, sw in by_t.items():
        for q in ("S", "W", "O", "T"):                 # 4 quadrants, each non-empty + cited
            if not sw.get(q):
                f.append(f"{tid}: empty SWOT quadrant {q}")
            for b in sw.get(q, []):
                if not b.get("source"):
                    f.append(f"{tid}: uncited SWOT bullet in {q}")
        sf = sw.get("service_fit", [])
        if len(sf) != 3:
            f.append(f"{tid}: expected 3 service-fits, got {len(sf)}")
        for u in sf:
            if not u.get("bl_service"):
                f.append(f"{tid}: service-fit missing bl_service")
    return f


def check_companies(cfg) -> list:
    f = []
    rows = L.read_json(_an(cfg) / "companies.json")
    fresh = stages.companies(cfg)                      # reproducible
    if len(rows) != len(fresh):
        f.append(f"companies count not reproducible ({len(rows)} != {len(fresh)})")
    for c in rows:
        if c["at_risk_molecules"] < 1:
            f.append(f"{c['ticker']}: 0 at-risk molecules")
        if not stages.geo_allowed(c["hq_country"]):
            f.append(f"{c['ticker']}: excluded geo present")
    return f


def check_propensity(cfg) -> list:
    """005 — propensity must be cited AND independent of the other 3 domains (not the old tautology)."""
    f = []
    targets = {t["target_id"]: t for t in L.read_json(_an(cfg) / "targets.json")}
    details = L.read_json(_an(cfg) / "scoring_details.json")
    tautology_hits = 0
    checked = 0
    for tid, rows in details.items():
        pr = next((r for r in rows if str(r.get("metric_id", "")).startswith("propensity_")), None)
        if not pr:
            continue
        checked += 1
        if not pr.get("source") or "0.3·timing" in pr.get("source", ""):
            f.append(f"{tid}: propensity uncited or still the linear tautology")
        t = targets.get(tid, {})
        sub = t.get("subscores", {})
        if "propensity" in sub and all(k in sub for k in ("timing", "market", "competition")):
            old = round(0.30 * sub["timing"] + 0.40 * sub["market"] + 0.30 * sub["competition"])
            if sub["propensity"] == old:
                tautology_hits += 1
    if checked and tautology_hits == checked:
        f.append("propensity reproduces the old 0.3·t+0.4·m+0.3·c for EVERY target — still a tautology")
    return f


def check_market_funnel(cfg) -> list:
    """005 — TAM/SAM/SOM: every input cited or labelled ESTIMATED; GAP-safe; SOM=anchor; reproducible."""
    f = []
    from . import market_funnel
    targets = L.read_json(_an(cfg) / "targets.json")
    by_id = {}
    for m in stages.load_universe(cfg):
        if stages.geo_allowed(m["hq_country"]):
            by_id[stages._tid(m)] = m
    LABELS = {"CONFIRMED", "CONSENSUS", "ATTRIBUTED", "ESTIMATED", "UNVERIFIED", "GAP"}
    for t in targets:
        fn = t.get("funnel")
        if not fn:
            f.append(f"{t['target_id']}: no funnel")
            continue
        for inp in fn.get("inputs", []):
            if inp.get("label") not in LABELS or not inp.get("source"):
                f.append(f"{t['target_id']}: funnel input {inp.get('name')} unlabelled/uncited")
        if fn.get("label") == "GAP":
            if fn.get("tam_musd") is not None or fn.get("sam_musd") is not None:
                f.append(f"{t['target_id']}: GAP funnel must not carry a TAM/SAM (no fabrication)")
        # SOM is the cited revenue anchor
        if t.get("market_usd_m") and fn.get("som_musd") not in (round(t["market_usd_m"], 1), t["market_usd_m"]):
            f.append(f"{t['target_id']}: SOM != revenue-at-risk anchor")
        # reproducible
        m = by_id.get(t["target_id"])
        if m is not None:
            fresh = market_funnel.funnel(m, stages._rev_of(m))
            if fresh.get("tam_musd") != fn.get("tam_musd") or fresh.get("sam_musd") != fn.get("sam_musd"):
                f.append(f"{t['target_id']}: funnel not reproducible")
    return f


def check_capabilities(cfg) -> list:
    """Validate the platform manifest (capabilities.yaml) so a bad config fails loudly, not silently."""
    f = []
    caps = L.load_capabilities()
    svcs = caps.get("services", [])
    if len(svcs) < 3:
        f.append("manifest: need >=3 services (service_fit returns a top-3)")
    ids, _ops = set(), set(L._PREDS) | {"any", "all"}

    def _rule_ok(r):
        return all((k in ("any", "all") and all(_rule_ok(x) for x in v)) or k in L._PREDS
                   for k, v in (r or {}).items())
    for s in svcs:
        for k in ("id", "name", "status", "fit"):
            if k not in s:
                f.append(f"service {s.get('id', s.get('name', '?'))}: missing '{k}'")
        if s.get("status") not in ("live", "coming", "roadmap"):   # 007 — roadmap = not-yet-built canon capability
            f.append(f"service {s.get('id')}: bad status {s.get('status')}")
        if s.get("buyer_tier") and s["buyer_tier"] not in ("operational", "strategic", "economic"):
            f.append(f"service {s.get('id')}: bad buyer_tier {s['buyer_tier']}")
        if not _rule_ok(s.get("fit", {})):
            f.append(f"service {s.get('id')}: fit rule uses an unknown operator")
        if s.get("id") in ids:
            f.append(f"duplicate service id {s.get('id')}")
        ids.add(s.get("id"))
    for mod in caps.get("modalities", []):
        if not mod.get("id") or not mod.get("source"):
            f.append(f"modality {mod}: needs id + source")
        if mod.get("basis") == "approval_plus_years" and not isinstance(mod.get("exclusivity_years"), int):
            f.append(f"modality {mod.get('id')}: approval_plus_years needs integer exclusivity_years")
    sids = set()
    for s in caps.get("sources", []):                  # the acquisition registry
        for k in ("id", "host", "provides"):
            if k not in s:
                f.append(f"source {s.get('id', '?')}: missing '{k}'")
        if s.get("direction") and s["direction"] not in ("ingress", "egress"):
            f.append(f"source {s.get('id')}: bad direction {s['direction']}")
        if s.get("id") in sids:
            f.append(f"duplicate source id {s.get('id')}")
        sids.add(s.get("id"))
    if not caps.get("geo", {}).get("in_scope"):
        f.append("manifest: geo.in_scope is empty")
    # buyer engagement angles + archetypes (004)
    prios = {"revenue-growth", "margin-efficiency", "innovation-pipeline", "shareholder-TSR", "access-equity", "GAP"}
    for be in caps.get("buyer_engagement", []):
        if be.get("priority") not in prios or not be.get("angle"):
            f.append(f"buyer_engagement {be.get('priority')}: bad priority/angle")
    arch_ids = {"Single-Asset Biotech", "Innovator", "Acquirer", "Defender", "Specialist", "Diversified Major"}
    for a in caps.get("archetypes", []):
        if a.get("id") not in arch_ids or not a.get("lead_narrative") or not a.get("rule"):
            f.append(f"archetype {a.get('id')}: bad id/narrative/rule")
        if a.get("entry_tier") not in ("operational", "strategic", "economic"):
            f.append(f"archetype {a.get('id')}: bad entry_tier")
    return f


def check_buyer_profile(cfg) -> list:
    """004 — every non-GAP buyer trait is enum-valid + cited (0 fabricated traits)."""
    f = []
    by_t = L.read_json(_an(cfg) / "buyers.json")
    angles = {be.get("angle") for be in L.load_capabilities().get("buyer_engagement", [])}
    PR = {"revenue-growth", "margin-efficiency", "innovation-pipeline", "shareholder-TSR", "access-equity", "GAP"}
    BG = {"commercial", "scientific", "financial", "operations", "GAP"}
    ST = {"data-driven", "visionary", "cautious", "operator", "GAP"}
    for tid, buyers in by_t.items():
        for b in buyers:
            if "primary_priority" not in b:               # not enriched (fixture / no proxy) → skip
                continue
            if b["primary_priority"] not in PR:
                f.append(f"{tid}: bad primary_priority {b['primary_priority']}")
            if b.get("background") not in BG:
                f.append(f"{tid}: bad background {b.get('background')}")
            if b.get("communication_style") not in ST:
                f.append(f"{tid}: bad communication_style {b.get('communication_style')}")
            if b.get("engagement_angle") not in angles:
                f.append(f"{tid}: engagement_angle not in the manifest")
            if b["primary_priority"] != "GAP" and not b.get("profile_sources"):
                f.append(f"{tid}: non-GAP priority but uncited (no profile_sources)")
            for q in b.get("quotes", []):
                if not q.get("source"):
                    f.append(f"{tid}: uncited buyer quote")
    return f


def check_archetype(cfg) -> list:
    """004 — every company has a reproducible archetype from >=2 cited signals."""
    f = []
    rows = L.read_json(_an(cfg) / "companies.json")
    fresh = {c["ticker"]: c for c in stages.companies(cfg)}
    ARCH = {"Single-Asset Biotech", "Innovator", "Acquirer", "Defender", "Specialist", "Diversified Major"}
    for c in rows:
        if c.get("archetype") not in ARCH:
            f.append(f"{c['ticker']}: bad archetype {c.get('archetype')}")
        if len(c.get("archetype_signals", [])) < 2:
            f.append(f"{c['ticker']}: <2 archetype signals")
        for s in c.get("archetype_signals", []):
            if not s.get("source"):
                f.append(f"{c['ticker']}: uncited archetype signal {s.get('name')}")
        if not c.get("lead_narrative") or c.get("entry_tier") not in ("operational", "strategic", "economic"):
            f.append(f"{c['ticker']}: missing lead_narrative/entry_tier")
        fr = fresh.get(c["ticker"])
        if fr and fr["archetype"] != c.get("archetype"):     # reproducible
            f.append(f"{c['ticker']}: archetype not reproducible")
    return f


# ── 006 commercial-intelligence depth gates ([CITED][EVAL]) ──────────────────
def check_exclusivity(cfg) -> list:
    """C1 — effective_loe >= single_patent_loe UNLESS a disclosed settlement brought generic entry earlier
    (settlement_adjusted), >=1 cited basis row, reproducible. A disclosed Paragraph-IV settled generic-entry
    date can legitimately PRECEDE the composition patent (the originator licensed earlier entry — Ibrance
    2027 vs patent 2034; Revlimid 2026-01 vs 2026-06), so the cliff is then earlier than the bare patent by
    design; the invariant only holds for a NON-settlement effective_loe."""
    f = []
    from . import exclusivity
    rows = {r["target_id"]: r for r in L.read_jsonl(_an(cfg) / "exclusivity.jsonl")}
    fresh = exclusivity.by_target(cfg)
    for tid, r in rows.items():
        if not [b for b in r["basis"] if b.get("label") != "GAP" and b.get("date")]:
            f.append(f"{tid}: effective_loe has no cited basis row")
        if r["effective_loe"] < r["single_patent_loe"] and not r.get("settlement_adjusted"):
            f.append(f"{tid}: effective_loe {r['effective_loe']} < single {r['single_patent_loe']} (no settlement)")
        if tid in fresh and fresh[tid]["effective_loe"] != r["effective_loe"]:
            f.append(f"{tid}: effective_loe not reproducible")
    return f


def check_threats(cfg) -> list:
    """C3 — filer count is an int, cited; CONFIRMED iff count>0; reproducible."""
    f = []
    from . import threats
    rows = L.read_json(_an(cfg) / "threats.json")
    fresh = threats.by_target(cfg)
    for tid, t in rows.items():
        if not isinstance(t.get("filer_count"), int):
            f.append(f"{tid}: filer_count not an int")
        if t["filer_count"] and t["label"] != "CONFIRMED":
            f.append(f"{tid}: filers present but not CONFIRMED")
        if not t.get("source"):
            f.append(f"{tid}: filer count uncited")
        if tid in fresh and fresh[tid]["filer_count"] != t["filer_count"]:
            f.append(f"{tid}: filer_count not reproducible")
    return f


def check_company(cfg) -> list:
    """C5 — a cited (CONFIRMED/ATTRIBUTED/CONSENSUS) profile carries a sourced total + reproducible
    cliff_share; a GAP profile must carry NO total-revenue number (no fabrication)."""
    f = []
    rows = L.read_json(_an(cfg) / "company.json")
    cited = {"CONFIRMED", "ATTRIBUTED", "CONSENSUS"}
    for tkr, c in rows.items():
        if c["label"] in cited:
            if not c.get("total_company_revenue_musd") or not c.get("source"):
                f.append(f"{tkr}: cited company profile missing sourced total revenue")
            tot, ar = c.get("total_company_revenue_musd"), c.get("revenue_at_risk_musd")
            if tot and ar is not None and c.get("cliff_share_pct") != round(ar / tot, 4):
                f.append(f"{tkr}: cliff_share not reproducible")
        elif c.get("total_company_revenue_musd") is not None:
            f.append(f"{tkr}: GAP company profile must not carry a total-revenue number")
    return f


def check_revtrend(cfg) -> list:
    """C2 — anchor cited; <=3 years (no invented years); concentration reproducible; yoy⇒trajectory."""
    f = []
    from . import revtrend
    rows = L.read_json(_an(cfg) / "revenue_trajectory.json")
    fresh = revtrend.trajectories(cfg)
    for tid, r in rows.items():
        if r["label"] == "CONFIRMED" and not r.get("anchor_cit"):
            f.append(f"{tid}: revenue anchor uncited")
        if len(r.get("series", [])) > 3:
            f.append(f"{tid}: more than 3 revenue years (possible fabrication)")
        if r.get("yoy_growth") is not None and r["trajectory"] == "GAP":
            f.append(f"{tid}: yoy present but trajectory GAP")
        if tid in fresh and fresh[tid].get("concentration_pct") != r.get("concentration_pct"):
            f.append(f"{tid}: concentration not reproducible")
    return f


def check_erosion(cfg) -> list:
    """C2/C3 [EVAL] — a curve MUST be ESTIMATED (never CONFIRMED), benchmark-cited, reproducible."""
    f = []
    from . import erosion
    rows = L.read_json(_an(cfg) / "erosion.json")
    fresh = erosion.projections(cfg)
    for tid, r in rows.items():
        if r.get("curve"):
            if r["label"] != "ESTIMATED":
                f.append(f"{tid}: erosion curve labelled {r['label']} (must be ESTIMATED)")
            if not (r.get("benchmark") or {}).get("ref"):
                f.append(f"{tid}: erosion benchmark uncited")
        if tid in fresh and fresh[tid].get("curve") != r.get("curve"):
            f.append(f"{tid}: erosion not reproducible")
    return f


def check_franchise(cfg) -> list:
    """C4 — prescriber type ATTRIBUTED (cited basis) or GAP; valid labels."""
    f = []
    rows = L.read_json(_an(cfg) / "franchise.json")
    for tid, r in rows.items():
        if r["prescriber_label"] not in ("ATTRIBUTED", "GAP"):
            f.append(f"{tid}: bad prescriber label {r['prescriber_label']}")
        if r["prescriber_type"] != "GAP" and not r.get("prescriber_basis"):
            f.append(f"{tid}: prescriber type uncited")
    return f


def check_replace(cfg) -> list:
    """C6 — has_replacement bool, pitch_framing set, cited (incl. cited absence)."""
    f = []
    rows = L.read_json(_an(cfg) / "replace.json")
    for tid, r in rows.items():
        if not isinstance(r.get("has_replacement"), bool):
            f.append(f"{tid}: has_replacement not a bool")
        if not r.get("pitch_framing") or not r.get("source"):
            f.append(f"{tid}: replace missing framing/source")
    return f


def check_triggers(cfg) -> list:
    """C8 — every trigger is dated + cited."""
    f = []
    rows = L.read_json(_an(cfg) / "triggers.json")
    for tid, ts in rows.items():
        for t in ts:
            if not t.get("date") or not t.get("source"):
                f.append(f"{tid}: trigger undated/uncited")
    return f


def check_lineage(cfg) -> list:
    """C9 [CITED] — every displayed non-GAP number has a citation OR a reproducible-metric id; no
    modelled (erosion) value is CONFIRMED. Fails with the offending target+field (the lynchpin gate)."""
    f = []
    lin = L.read_json(_an(cfg) / "lineage.json")
    for tid, fields in lin.items():
        for name, r in fields.items():
            lab = r.get("label")
            if lab not in L.PROV_LABELS:
                f.append(f"{tid}.{name}: bad provenance label {lab}")
                continue
            if lab != "GAP" and not (r.get("evidence") or "").strip():
                f.append(f"{tid}.{name}: displayed number with neither citation nor metric id (orphan)")
            if name == "erosion_y1" and lab == "CONFIRMED":
                f.append(f"{tid}.{name}: modelled erosion labelled CONFIRMED (must be ESTIMATED)")
    return f


def check_lifecycle(cfg) -> list:
    """007 — every target has a valid stage 0-11, cited basis, stage-mapped capabilities, reproducible."""
    f = []
    from . import lifecycle
    rows = L.read_json(_an(cfg) / "lifecycle.json")
    fresh = lifecycle.by_target(cfg)
    for tid, r in rows.items():
        if not isinstance(r.get("stage"), int) or not (0 <= r["stage"] <= 11):
            f.append(f"{tid}: stage {r.get('stage')} out of range 0-11")
        if not r.get("stage_name") or not r.get("basis"):
            f.append(f"{tid}: stage uncited (no name/basis)")
        if not (0 < r.get("confidence", 0) <= 1):
            f.append(f"{tid}: confidence {r.get('confidence')} invalid")
        if tid in fresh and fresh[tid]["stage"] != r["stage"]:
            f.append(f"{tid}: stage not reproducible")
    return f


def check_capability_match(cfg) -> list:
    """007 — fit reproducible, ranking monotonic in fit, rationale cites stage/situation, situations cited."""
    f = []
    from . import capmatch
    rows = L.read_json(_an(cfg) / "capability_match.json")
    fresh = capmatch.by_target(cfg)
    for tid, r in rows.items():
        for s in r.get("situations", []):
            if not s.get("signal"):
                f.append(f"{tid}: situation {s.get('flag')} asserted without a cited signal")
        ms = r.get("matches", [])
        for a, b in zip(ms, ms[1:]):
            if a["fit_score"] < b["fit_score"]:
                f.append(f"{tid}: matches not ranked by fit")
                break
        for mt in ms[:5]:
            if not (0 <= mt["fit_score"] <= 1) or not mt.get("rationale"):
                f.append(f"{tid}: {mt['capability']} bad fit/rationale")
        if tid in fresh:
            fm = {x["capability"]: x["fit_score"] for x in fresh[tid]["matches"]}
            if any(abs(fm.get(x["capability"], -9) - x["fit_score"]) > 1e-9 for x in ms):
                f.append(f"{tid}: capability fit not reproducible")
    return f


def check_coverage(cfg) -> list:
    """007 — all 12 stages labelled; gaps consistent with catalog status; roadmap ranked by drugs_in_gap."""
    f = []
    cov = L.read_json(_an(cfg) / "coverage.json")
    stages = cov.get("stages", [])
    if {s["stage"] for s in stages} != set(range(12)):
        f.append("coverage: not all 12 stages present")
    rm = cov.get("roadmap", [])
    for a, b in zip(rm, rm[1:]):
        if a["drugs_in_gap"] < b["drugs_in_gap"]:
            f.append("coverage: roadmap not ranked by drugs_in_gap")
            break
    for s in stages:
        if not s.get("name"):
            f.append(f"coverage: stage {s.get('stage')} unlabelled")
    return f


def check_blfit(cfg) -> list:
    """007 — the LIVE dims (the 10-dim model minus the dead-signal dimensions blfit drops) cited-or-GAP;
    total = Σ(score×weight); tier reproducible."""
    f = []
    from . import blfit
    # the gate expects exactly the dimensions blfit actually scores — the model's dimensions minus the ones
    # whose signal is never derivable (_DEAD_SIGNALS), which blfit drops so dead weight never inflates a score.
    n_live = len([d for d in blfit._model()["dimensions"] if d["signal"] not in blfit._DEAD_SIGNALS])
    rows = L.read_json(_an(cfg) / "bl_fit.json")
    for tk, r in rows.items():
        dims = r.get("dimensions", [])
        if len(dims) != n_live:
            f.append(f"{tk}: expected {n_live} live dimensions, got {len(dims)}")
        tot = sum(d["score"] * d["weight"] for d in dims)
        if tot != r.get("total"):
            f.append(f"{tk}: total {r.get('total')} != Σ(score×weight) {tot}")
        for d in dims:
            if d.get("label") not in ("CONFIRMED", "GAP"):
                f.append(f"{tk}: dimension {d['name']} bad label")
    return f


def check_earnings(cfg) -> list:
    """008 — agentic earnings analysis: every entry sourced; every extracted item carries a quote."""
    f = []
    rows = L.read_json(_an(cfg) / "earnings.json")
    for tk, r in rows.items():
        if not r.get("source"):
            f.append(f"{tk}: earnings entry uncited")
        for lst in ("strategic_priorities", "challenges", "strategic_moves", "management_quotes"):
            for it in (r.get(lst) or []):
                if not (it.get("quote") or "").strip():
                    f.append(f"{tk}: {lst} item without a verbatim quote")
                    break
    return f


# ── the add-target admission gate (011 — [CITED][IDMPT]) ─────────────────────
def check_target(cfg) -> list:
    """011 — the MANDATORY deterministic pre-promotion check for add-target. For every entry that target_add
    ADMITTED (carries an `admission` field; legacy rows are untouched), assert: schema-valid; cited-or-GAP
    (ranked ⇒ a substring-verified revenue extraction whose figure appears in its quote; gap_unranked ⇒ a
    gap_reason and NO revenue figure — never fabricated); and idempotent admission (no duplicate (ticker,
    molecule) among admitted rows). The 'exactly one live snapshot' invariant is DB-state and is asserted by
    the orchestrator via materialize.count_live (this gate is pure-file: no network, no model API)."""
    f = []
    sch = L.load_schema("universe-entry")
    mols = stages.load_universe(cfg)
    admitted = [m for m in mols if "admission" in m]
    seen = {}
    for m in admitted:
        tid = f"{m.get('ticker') or '∅'}/{m.get('molecule')}"
        f += L.schema_validate(m, sch, tid)
        adm = m.get("admission")
        extraction = (m.get("filing") or {}).get("extraction") or {}
        if adm == "ranked":
            val, quote = extraction.get("value_musd"), extraction.get("quote") or ""
            if not val:
                f.append(f"{tid}: admission=ranked but no substring-verified revenue extraction")
            elif str(int(round(float(val)))) not in _re.sub(r"(?<=\d)[ ,](?=\d)", "", str(quote)):
                f.append(f"{tid}: revenue {val} is not a substring of its quote (must be gap_unranked, not ranked)")
        elif adm == "gap_unranked":
            if extraction.get("value_musd"):
                f.append(f"{tid}: gap_unranked but carries a revenue figure (no fabrication / mislabel)")
            if not (m.get("gap_reason") or "").strip():
                f.append(f"{tid}: gap_unranked with no recorded gap_reason")
        else:
            f.append(f"{tid}: bad admission value {adm!r}")
        k = (str(m.get("ticker") or "").upper(), _re.sub(r"\s+", " ", str(m.get("molecule") or "").strip().lower()))
        if k in seen:
            f.append(f"{tid}: duplicate admitted target key {k} (admission must be idempotent)")
        seen[k] = True
    return f


# ── the DECK gate (008 deck-redesign) ────────────────────────────────────────
# These tokens/phrases must NEVER survive in client-facing deck TEXT. Mirrors the render sanitizer's
# KILL_LIST: if the sanitizer ever misses one (a new build, a code path it doesn't touch), THIS gate
# catches it and FAILS the deck so it is regenerated rather than shipped. Word-boundary'd, case-insensitive
# where the token is a normal word; case-SENSITIVE for the all-caps provenance labels (GAP/CONFIRMED/
# ESTIMATED) so we don't flag the ordinary words 'gap'/'estimated' inside legitimate prose.
import re as _re
_DECK_KILL = [
    ("GAP", _re.compile(r"\bGAP\b")),
    ("CONFIRMED", _re.compile(r"\bCONFIRMED\b")),
    ("ESTIMATED", _re.compile(r"\bESTIMATED\b")),
    ("confidence", _re.compile(r"\bconfidence\b", _re.I)),
    ("/100", _re.compile(r"\b\d{1,3}\s*/\s*100\b")),
    ("source-tier", _re.compile(r"\bsource[- ]tier\b", _re.I)),
    ("tier 5", _re.compile(r"\btier\s*5\b", _re.I)),
    ("substring-verified", _re.compile(r"\bsubstring[- ]verified\b", _re.I)),
    ("composite", _re.compile(r"\bcomposite\b", _re.I)),
    ("subscore", _re.compile(r"\bsub-?scores?\b", _re.I)),
    ("entry tier", _re.compile(r"\bentry\s+tier\b", _re.I)),
    ("archetype", _re.compile(r"\barchetypes?\b", _re.I)),
    ("playbook", _re.compile(r"\bplaybooks?\b", _re.I)),
    ("dossier", _re.compile(r"\bdossiers?\b", _re.I)),
    ("contrarian loop", _re.compile(r"\bcontrarian\s+loop\b", _re.I)),
    ("agent loop", _re.compile(r"\bagent\s+loop\b", _re.I)),
    ("rule sets", _re.compile(r"\brule\s+sets\b", _re.I)),
    ("buying committee", _re.compile(r"\bbuying\s+committee\b", _re.I)),
    ("who to call", _re.compile(r"\bwho\s+to\s+call\b", _re.I)),
    ("call first", _re.compile(r"\bcall\s+first\b", _re.I)),
    ("enter via", _re.compile(r"\benter\s+via\b", _re.I)),
    ("the cliff is coming", _re.compile(r"\b(?:patent\s+)?cliff\s+is\s+coming\b", _re.I)),
    ("inevitable decline", _re.compile(r"\binevitable\s+decline\b", _re.I)),
    ("Para IV", _re.compile(r"\b(?:Para(?:graph)?\s*IV|P\s*IV)\b", _re.I)),
    ("raw [m:...] id", _re.compile(r"\[m:[^\]]*\]")),
    # raw machine field dump leaked into client copy — a snake_case identifier as key=value (e.g.
    # 'single_patent_loe=2026-11', 'filer_count=12'). The render sanitizer strips these; the gate FAILS any survivor.
    ("raw field=value dump", _re.compile(r"\b[a-z0-9]+(?:_[a-z0-9]+)+\s*=\s*\S")),
]

# Boilerplate a bullet must not be — copy that would read identically for ANY drug (the anti-generic bar).
_DECK_GENERIC = [
    _re.compile(r"^\W*the patent cliff is coming\W*$", _re.I),
    _re.compile(r"^\W*revenue (?:is )?at risk\W*$", _re.I),
    _re.compile(r"^\W*we can help\W*$", _re.I),
    _re.compile(r"^\W*our (?:platform|solution) (?:can|will) help\W*$", _re.I),
    _re.compile(r"^\W*data[- ]driven (?:insights?|decisions?)\W*$", _re.I),
    _re.compile(r"^\W*defend (?:the|your) franchise\W*$", _re.I),
    _re.compile(r"^\W*loss of exclusivity (?:is )?(?:looming|approaching|coming)\W*$", _re.I),
    _re.compile(r"^\W*time to act (?:is )?now\W*$", _re.I),
    _re.compile(r"^\W*let'?s talk\W*$", _re.I),
]

# Unsubstantiable PRIOR/COMPARABLE-engagement dollar claims — a fabricated case study (the '~$340M preserved'
# leak was actually a TARGET drug's CMS proxy, conflated into a fake BehaviorLabs result). The deck's only
# honest proof is the cited rigor + the client's OWN per-point economics, never an unnamed prior win. These
# patterns target the case-study framing, not legitimate 'each retained point is worth $X' economics.
_DECK_FABRICATED = [
    _re.compile(r"\b(?:a |our |prior |comparable )(?:biosimilar[- ]?defense |franchise[- ]?defense |"
                r"messaging[- ]?\w* )?(?:engagement|defense|work|rebuild)\b[^.]*\b(?:preserved|saved|recovered)\b", _re.I),
    _re.compile(r"\bengagement (?:preserved|saved|recovered)\b", _re.I),
    _re.compile(r"\b12[- ]week messaging\b", _re.I),
    _re.compile(r"\bpreserved (?:roughly |about |~|approximately )?\$?\s*340\b", _re.I),
]

# The shared contract — the only sections the synthesis may emit / the render may show (mirror of
# render_agentic_deck.CONTRACT_SECTIONS, duplicated so the gate has no import-time dependency on the renderer).
_CONTRACT_SECTIONS = ("wow", "economics", "competitive", "decision", "platform", "programs", "reality")
_STRIP_TAGS = _re.compile(r"<[^>]+>")


def check_deck(html_or_spec) -> list:
    """008 deck gate — FAIL a client deck if any KILL_LIST token survived the render sanitizer, if a literal
    'GAP' (or other provenance/machinery label) appears, if a generic boilerplate bullet shows, or if the
    sections deviate from the shared CONTRACT. Accepts either rendered HTML (str) or a deck spec (dict/JSON
    str) so it gates both the materialized output and the synthesis. Returns a list of failures (empty=pass)."""
    f = []
    spec = None
    if isinstance(html_or_spec, dict):
        spec = html_or_spec
    elif isinstance(html_or_spec, str) and html_or_spec.lstrip()[:1] in ("{", "["):
        try:
            spec = json.loads(html_or_spec)
        except Exception:
            spec = None

    # collect the client-VISIBLE text and the section tags ---------------------------------------------
    if spec is not None:
        deck = spec.get("deck", spec) if isinstance(spec, dict) else {}
        texts, sections = [], []
        intro = deck.get("intro") or {}
        texts += [deck.get("deck_title", ""), intro.get("headline", ""),
                  deck.get("bottom_line", ""), deck.get("closing_ask", ""),
                  deck.get("credibility_line", "")]
        texts += [k.get("value", "") for k in (intro.get("key_stats") or [])]
        texts += [k.get("label", "") for k in (intro.get("key_stats") or [])]
        oq = deck.get("opening_quote") or {}
        texts += [oq.get("quote", ""), oq.get("attribution", "")]
        wow = deck.get("wow") or {}
        texts += [wow.get("insight", ""), wow.get("text", ""), wow.get("data_basis", ""), wow.get("mechanism", "")]
        for sl in deck.get("slides", []):
            sec = (sl.get("section") or "").lower()
            sections.append(sec)
            texts += [sl.get("title", ""), sl.get("kicker", ""), sl.get("headline_metric", "")]
            for b in sl.get("bullets", []):
                texts.append(b.get("text", ""))
        # contract: every emitted section must be in the whitelist; retired sections must be gone
        for sec in sections:
            if sec and sec not in _CONTRACT_SECTIONS:
                f.append(f"deck: section '{sec}' is not in the contract whitelist (must be one of {list(_CONTRACT_SECTIONS)})")
        if "wow" not in sections:
            f.append("deck: missing the 'wow' hook section (the exclusive insight)")
        bullets_text = [b.get("text", "") for sl in deck.get("slides", []) for b in sl.get("bullets", [])]
    else:
        # rendered HTML — strip tags, scan the visible text. Whatever the render emits as a 'section' must
        # already be whitelisted to the contract, so here we only scan tokens + generic copy.
        html = str(html_or_spec or "")
        visible = _STRIP_TAGS.sub(" ", html)
        texts = [visible]
        # Each bullet is rendered as <div class='tx'>…</div> (deckkit.points); the bullet glyph is a CSS dot,
        # so there is NO literal '•' / newline to split on. Extract the .tx divs from the RAW html (before tag
        # stripping) and strip inner tags per-bullet, so the anti-generic-bullet check actually isolates a bullet.
        bullets_text = [_STRIP_TAGS.sub(" ", seg).strip()
                        for seg in _re.findall(r"<div class=['\"]tx['\"]>(.*?)</div>", html, _re.S)]
        if not bullets_text:                              # fallback for any other bullet shape
            bullets_text = [seg for seg in _re.split(r"[•\n]", visible) if seg.strip()]

    blob = "  ".join(t for t in texts if t)

    # 1 · no KILL_LIST token survives ------------------------------------------------------------------
    for label, rx in _DECK_KILL:
        if rx.search(blob):
            f.append(f"deck: KILL_LIST token survived render — '{label}'")

    # 2 · no generic / boilerplate bullet --------------------------------------------------------------
    for b in bullets_text:
        bs = _re.sub(r"\s+", " ", (b or "").strip())
        for rx in _DECK_GENERIC:
            if rx.match(bs):
                f.append(f"deck: generic boilerplate bullet — '{bs[:60]}'")
                break

    # 3 · no fabricated prior-engagement dollar claim --------------------------------------------------
    for rx in _DECK_FABRICATED:
        m = rx.search(blob)
        if m:
            f.append(f"deck: unsubstantiable prior-engagement proof claim — '{m.group(0)[:70]}'")
            break
    return f


def gate_deck_once(read_html, regenerate):
    """Re-run-once protocol for a single client deck, EXPOSED for decks_to_db / agentic_deck so every caller
    gates identically (mirrors run.py: render → gate → on fail regenerate the owning step ONCE → re-gate).
      read_html  : 0-arg callable returning the current rendered HTML (re-read after a regenerate).
      regenerate : 0-arg callable that re-runs deck generation; returns falsy if it produced no deck.
    Returns (ok: bool, html: str|None, fails: list)."""
    html = read_html()
    fails = check_deck(html)
    if not fails:
        return True, html, []
    if not regenerate():                                    # one regeneration attempt
        return False, html, fails + ["regeneration produced no deck"]
    html = read_html()
    fails = check_deck(html)
    return (len(fails) == 0), html, fails


def check_deck_file(cfg) -> list:
    """Gate every materialized client deck on disk (analysis_out/decks/AGENTIC_*.html) through check_deck."""
    f = []
    deck_dir = _an(cfg) / "decks"
    if not deck_dir.exists():
        return f
    for p in sorted(deck_dir.glob("AGENTIC_*.html")):
        for x in check_deck(p.read_text()):
            f.append(f"{p.name}: {x}")
    return f


GATES = {"00": [check_catalog], "model": [check_model], "loe": [check_loe],
         "capabilities": [check_capabilities],
         "buyer_profile": [check_buyer_profile], "archetype": [check_archetype],
         "propensity": [check_propensity], "market_funnel": [check_market_funnel],
         "market": [check_market], "competitors": [check_competitors],
         "ranking": [check_ranking], "people": [check_people], "pitch": [check_pitch],
         "signals": [check_signals], "buyers": [check_buyers], "risk": [check_risk],
         "swot": [check_swot], "companies": [check_companies],
         # 006 commercial-intelligence depth
         "exclusivity": [check_exclusivity], "threats": [check_threats], "company": [check_company],
         "revtrend": [check_revtrend], "erosion": [check_erosion], "franchise": [check_franchise],
         "replace": [check_replace], "triggers": [check_triggers], "lineage": [check_lineage],
         "lifecycle": [check_lifecycle], "capability_match": [check_capability_match],
         "coverage": [check_coverage], "blfit": [check_blfit], "earnings": [check_earnings],
         # 011 — add-target admission gate (cited-or-GAP + idempotent admission)
         "target": [check_target],
         # 008 — client deck gate (KILL_LIST + contract + anti-generic)
         "deck": [check_deck_file]}


def run_gate(gate: str, cfg) -> tuple[bool, list]:
    fails = []
    for fn in GATES.get(gate, []):
        fails += fn(cfg)
    return (len(fails) == 0, fails)


def main(argv) -> int:
    cfg = L.load_config()
    if len(argv) >= 2 and argv[0] == "--gate":
        ok, fails = run_gate(argv[1], cfg)
        if ok:
            print(f"gate {argv[1]}: PASS")
            return 0
        print(f"gate {argv[1]}: FAIL")
        for x in fails:
            print("  -", x)
        return 1
    print("usage: validate.py --gate <id>")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
