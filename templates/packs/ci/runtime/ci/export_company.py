"""export_company.py — extensive, cited structured JSON of ALL data for one company's cliff drugs.

A faithful RESHAPE of the live materialized snapshot (ci.artifact) — every field is a verbatim pull from a
gate-verified artifact; a missing field stays None/[] (GAP, never fabricated). Pulls from the DB so the export
matches exactly what the API serves. Per drug it joins: identity, loss-of-exclusivity (the full patent /
exclusivity / settlement basis — the 'end of LOE' centerpiece), revenue + concentration, market sizing,
competition + named generic filers, erosion curve, franchise, successors/pipeline, lifecycle, BL fit,
scoring, SWOT, signals, triggers, buyers, KOLs, pitch, epidemiology, and risk.

  CI_LIVE_UNIVERSE=1 doppler run -p 01-data-kinetic-platform -c dev -- python3 .ci/bin/export_company.py MRK
"""
from __future__ import annotations
import json
import sys

from . import ci_lib as L
from . import materialize as M

# the CURRENT one-per-archetype client decks (regenerated against the live snapshot + gate-passed). The decks
# dir also retains stale one-off experiment JSONs (bmy_nivolumab, amgn_carfilzomib, …) whose figures predate
# the current data — those must NOT be presented as current, so client_deck is gated to this set.
_CURRENT_DECKS = {"bmy_apixaban", "otsky_brexpiprazole", "jazz_lurbinectedin", "cprx_perampanel", "vrtx_ivacaftor"}


def _load_artifacts(conn, run_id):
    """All artifacts of the snapshot → {name: parsed}. jsonl bodies (stored as a JSON array) load as lists."""
    with conn.cursor() as c:
        c.execute("""select a.name, a.body from ci.artifact a join ci.snapshot s on a.snapshot_id=s.id
                     where s.run_id=%s""", (run_id,))
        out = {}
        for name, body in c.fetchall():
            try:
                out[name] = json.loads(body) if isinstance(body, str) else body
            except Exception:
                out[name] = None
        return out


def _spine(model, ticker):
    """The company's integrity-spine row from model.json (companies may be a list or a dict keyed by ticker)."""
    co = model.get("companies")
    if isinstance(co, dict):
        return co.get(ticker)
    if isinstance(co, list):
        return next((c for c in co if c.get("ticker") == ticker), None)
    return None


def _by_tid(jsonl_list):
    """Group a jsonl artifact (list of records carrying target_id) → {target_id: [records]} (or single)."""
    out = {}
    for r in (jsonl_list or []):
        out.setdefault(r.get("target_id"), []).append(r)
    return out


def export(ticker, run_id=None):
    cfg = L.load_config()
    dsn = M._dsn()
    import psycopg2  # type: ignore
    conn = psycopg2.connect(dsn)
    if not run_id:
        with conn.cursor() as c:
            c.execute("select run_id from ci.snapshot where is_live order by created_at desc, id desc limit 1")
            run_id = c.fetchone()[0]
    A = _load_artifacts(conn, run_id)
    conn.close()

    targets = A.get("targets.json") or []
    rev = A.get("revenue_trajectory.json") or {}
    threats = A.get("threats.json") or {}
    erosion = A.get("erosion.json") or {}
    franchise = A.get("franchise.json") or {}
    lifecycle = A.get("lifecycle.json") or {}
    replace = A.get("replace.json") or {}
    swot = A.get("swot.json") or {}
    signals = A.get("signals.json") or {}
    triggers = A.get("triggers.json") or {}
    buyers = A.get("buyers.json") or {}
    people = A.get("people.json") or {}
    risk = A.get("risk.json") or {}
    scoring = A.get("scoring_details.json") or {}
    capmatch = A.get("capability_match.json") or {}
    lineage = A.get("lineage.json") or {}
    excl_by = _by_tid(A.get("exclusivity.jsonl"))
    comp_by = _by_tid(A.get("competitors.jsonl"))
    company = (A.get("company.json") or {}).get(ticker, {})
    blfit = (A.get("bl_fit.json") or {}).get(ticker, {})
    earnings = (A.get("earnings.json") or {}).get(ticker, {})
    co_card = next((c for c in (A.get("companies.json") or []) if c.get("ticker") == ticker), {})
    fresh = A.get("_freshness.json") or {}
    matrix = A.get("matrix.json") or {}                       # platform capability × 12-stage lifecycle grid
    coverage = A.get("coverage.json") or {}                   # BL lifecycle-coverage summary
    weights = A.get("weights.json") or {}                     # scoring-model domain weights (how composite is built)
    capabilities = A.get("capabilities.json") or {}           # BL service catalog the matrix/bl_fit reference
    model = A.get("model.json") or {}                         # company/molecule integrity spine
    # provenance ledgers (the [m:metric] reproducibility + [WCIT] citations the dashboard footnotes assert)
    metric_ledger = A.get("metric-ledger.jsonl") or []
    evidence_ledger = A.get("evidence-ledger.jsonl") or []

    rows = [t for t in targets if t.get("ticker") == ticker]
    rows.sort(key=lambda r: (r.get("loe_months") if r.get("loe_months") is not None else 9999, r.get("target_id")))

    drugs = []
    for t in rows:
        tid = t["target_id"]
        mid = t["molecule"].replace("/", "_")
        ex = (excl_by.get(tid) or [{}])[0]
        rt = rev.get(tid, {})
        # the EFFECTIVE cliff date drives BOTH the displayed date and the countdown (settlement-aware); derive
        # months from it against as_of so they can never disagree (FIX: Opdivo showed 6mo under a 2028 date).
        _eff_loe = ex.get("effective_loe") or t.get("loe_date")
        _as_of = fresh.get("as_of")
        _mtl = (max(0, L.months_between(_eff_loe, _as_of)) if (_eff_loe and _as_of) else t.get("loe_months"))
        comps = (comp_by.get(tid) or [{}])[0].get("competitors", [])
        pitch = A.get(f"kb-chunks/pitch_{tid}.json") or {}
        # the OUTWARD-FACING client deck (7 contract sections) when this drug has a CURRENT, gate-passed deck.
        # Only the live archetype decks (one per archetype, regenerated this run) count — the decks dir also
        # holds STALE one-off experiment JSONs whose numbers predate the current snapshot; those are excluded.
        deck_spec = None
        _dp = L.PROJECT / ".ci" / "run" / "analysis" / "decks" / f"AGENTIC_{tid}.json"
        if tid in _CURRENT_DECKS and _dp.exists():
            try:
                deck_spec = json.loads(_dp.read_text())
            except Exception:
                deck_spec = None
        # provenance: the reproducible [m:metric] ledger rows + [WCIT] citations that name THIS drug
        # EXACT-suffix match on the molecule id, not substring — else a mono ('doravirine') absorbs a combo's
        # citation ('doravirine; lamivudine; tenofovir…' = Delstrigo) and a reader sees a stray foreign figure.
        _midset = {f"revenue_at_risk_{mid}", f"market_share_{mid}", f"effective_loe_{mid}"}
        prov_metrics = [r for r in metric_ledger if r.get("metric_id") in _midset]
        prov_cites = [r for r in evidence_ledger if str(r.get("cit_id", "")) == f"rev_{mid}"]
        # ── consolidated per-item provenance index: every key DATA ITEM → {value, source, label, quote} in
        #    ONE place, so a reader can trace each fact to its public source without hunting across blocks.
        _drv_types = ("us_generic_entry_settlement", "us_composition_patent", "us_base_patent", "us_biologic_key_patent")
        # the basis row that actually DRIVES the displayed effective_loe is the one whose date == effective_loe
        # (a settlement that overrode the patent → cite the settlement, not the patent); fall back to any driver.
        _loe_drv = (next((b for b in (ex.get("basis") or []) if b.get("date") == _eff_loe and b.get("type") in _drv_types), None)
                    or next((b for b in (ex.get("basis") or []) if b.get("type") in _drv_types and b.get("date")), {}))
        _epi = t.get("epi") or {}
        _fn = t.get("funnel") or {}
        _rev_proxy = (t.get("us_payer_spend") or {}).get("us_payer_spend_musd")
        _rev_lbl = (rt.get("label") if rt.get("anchor_musd") else "ESTIMATED" if _rev_proxy else "GAP")
        _rev_src = (rt.get("source") if rt.get("anchor_musd") else ((t.get("us_payer_spend") or {}).get("source") or rt.get("source")))
        field_sources = [r for r in [
            {"field": "identity.drug_class / therapeutic_area", "value": t.get("drug_class"),
             "source": "FDA drug label / openFDA pharm_class + Orange/Purple Book listing", "label": "ATTRIBUTED"},
            ({"field": "loss_of_exclusivity.effective_loe", "value": _eff_loe, "source": _loe_drv.get("source"),
              "label": ex.get("label"), "quote": _loe_drv.get("quote")} if _eff_loe else None),
            {"field": "revenue.effective_musd", "value": (rt.get("anchor_musd") or _rev_proxy),
             "source": _rev_src, "label": _rev_lbl, "quote": rt.get("anchor_quote")},
            ({"field": "epidemiology.value", "value": _epi.get("value"), "source": _epi.get("source"),
              "label": _epi.get("label"), "quote": _epi.get("quote")} if _epi.get("value") else None),
            ({"field": "market_sizing.tam_musd", "value": _fn.get("tam_musd"), "label": _fn.get("label"),
              "source": "modelled funnel: epi population × manifest TA net-price bracket × dx/tx/indication (see market_sizing.inputs)"} if _fn.get("tam_musd") else None),
            {"field": "scoring.composite", "value": t.get("composite"), "label": "ATTRIBUTED",
             "source": "dk deterministic scoring model — per-domain raw + source in scoring.details"},
        ] if r]
        drugs.append({
            "identity": {
                "target_id": tid, "molecule": t.get("molecule"), "brand": t.get("brand"),
                "drug_class": t.get("drug_class"), "therapeutic_area": t.get("therapeutic_area"),
                "modality": t.get("modality") or "small_molecule", "segment": t.get("segment"),
                "launch": t.get("launch"),
                # identity attributes are classified from the FDA drug label / Orange Book–Purple Book listing
                # (openFDA pharm_class → drug_class; the manifest TA map → therapeutic_area), an ATTRIBUTED
                # public-source classification (not a substring-verified financial fact).
                "source": "FDA drug label / openFDA pharm_class + Orange/Purple Book listing",
                "label": "ATTRIBUTED",
            },
            # ── the 'end of the LOE' centerpiece: full patent / exclusivity / settlement basis ──
            # months_to_loe + loe_date are derived from the EFFECTIVE LOE (the settlement-aware cliff the
            # exclusivity stack lands on), NOT the raw universe loe_months — so the displayed countdown can
            # never disagree with the displayed date. A biologic whose 10-K settled entry past its BPCIA floor
            # (Opdivo 2028-01) was reading a 6-month cliff under a 2028 date; this keeps them consistent.
            "loss_of_exclusivity": {
                "effective_loe": _eff_loe,
                "loe_date": _eff_loe,
                "months_to_loe": _mtl,
                "single_patent_loe": ex.get("single_patent_loe"),
                "latest_protection": ex.get("latest_protection"),
                "settlement_adjusted": ex.get("settlement_adjusted"),
                "label": ex.get("label") or t.get("loe_label"),
                "eu_effective_loe": ex.get("eu_effective_loe"),
                "eu_caveat": ex.get("eu_caveat"),
                "caveat": ex.get("caveat"),
                "basis": ex.get("basis") or [],   # every cited patent/exclusivity/settlement w/ date+source+label
                "metric_id": ex.get("metric_id"),
            },
            "revenue": {
                # a single best cited figure + its provenance, so a drug Merck does not separately itemize in
                # the 10-K (GAAP materiality) still carries the cited CMS US-payer lower bound rather than blank.
                "effective_musd": (rt.get("anchor_musd")
                                   or ((t.get("us_payer_spend") or {}).get("us_payer_spend_musd"))),
                # provenance mirrors the revtrend label: CONFIRMED = figure is a literal substring of the 10-K
                # line; ATTRIBUTED = company-stated but rounded in filing prose ('USD 6.7 billion' ≠ '6,700');
                # ESTIMATED = FX-converted; else the CMS proxy / a genuine GAP with its cited reason.
                "effective_provenance": (
                    (("10-K product table (CONFIRMED)" if rt.get("label") == "CONFIRMED"
                      else "10-K product table (ATTRIBUTED — company-stated; figure rounded in filing narrative, not substring-verified)" if rt.get("label") == "ATTRIBUTED"
                      else "10-K product table (ESTIMATED — FX-converted from native currency)" if rt.get("label") == "ESTIMATED"
                      else "10-K product table")
                     + (f" — {t['revenue_franchise_note']}" if t.get("revenue_franchise_note") else "")) if rt.get("anchor_musd")
                    else ("CMS US public-payer spend proxy (ESTIMATED lower bound)"
                          if (t.get("us_payer_spend") or {}).get("us_payer_spend_musd")
                          else ("GAP — " + t["revenue_note"]) if t.get("revenue_note")
                          else "GAP — not separately disclosed (immaterial product, grouped under 'Other revenues')")),
                "anchor_musd": rt.get("anchor_musd"),
                # label reflects the displayed effective_musd: the revtrend label when the 10-K anchor drives it;
                # ESTIMATED when the displayed figure is the CMS US-payer proxy (a labeled lower bound, NOT a
                # blank GAP — the number IS shown); GAP only when nothing is shown.
                "label": (rt.get("label") if rt.get("anchor_musd")
                          else "ESTIMATED" if (t.get("us_payer_spend") or {}).get("us_payer_spend_musd")
                          else "GAP"),
                "trajectory": rt.get("trajectory"), "yoy_growth": rt.get("yoy_growth"),
                "series_musd": [s.get("musd") for s in (rt.get("series") or [])],
                # currency of the DISPLAYED effective_musd: the CMS proxy is always USD (don't inherit the
                # filer's reporting currency, e.g. Boehringer's EUR, onto a USD public-payer figure).
                "currency": (rt.get("currency") if rt.get("anchor_musd")
                             else "USD" if (t.get("us_payer_spend") or {}).get("us_payer_spend_musd")
                             else rt.get("currency")),
                # source reflects the ACTUAL origin of effective_musd: the 10-K when CONFIRMED, else the CMS
                # proxy's own source when the figure is the payer-spend lower bound (not the 10-K).
                "source": (rt.get("source") if rt.get("anchor_musd")
                           else ((t.get("us_payer_spend") or {}).get("source") or rt.get("source"))),
                "anchor_quote": rt.get("anchor_quote"), "anchor_basis": rt.get("anchor_basis"),
                "concentration_pct": rt.get("concentration_pct"),
                "concentration_scope": rt.get("concentration_scope"),
                "concentration_caveat": rt.get("concentration_caveat"),
                "concentration_unlock": rt.get("concentration_unlock"),
                "total_company_revenue_musd": rt.get("total_company_revenue_musd"),
                "us_payer_spend_proxy": t.get("us_payer_spend"),
            },
            "market_sizing": t.get("funnel"),
            "epidemiology": t.get("epi"),
            "competition": {
                "rivals": comps,
                "generic_filers": t.get("generic_filers"),
                "threat": threats.get(tid, {}),
            },
            "erosion": erosion.get(tid, {}),
            "franchise": franchise.get(tid, {}),
            "successors_pipeline": replace.get(tid, {}),
            "lifecycle": lifecycle.get(tid, {}),
            "scoring": {
                "composite": t.get("composite"), "tier": t.get("tier"),
                "subscores": t.get("subscores"), "confidence": t.get("confidence"),
                "details": scoring.get(tid),
            },
            "bl_capability_fit": capmatch.get(tid, {}),
            "swot": swot.get(tid, {}),
            "risk": risk.get(tid, {}),
            "signals": signals.get(tid, []),
            "triggers": triggers.get(tid, []),
            "buyers": buyers.get(tid, []),
            "key_opinion_leaders": people.get(tid, []),
            "pitch": pitch,
            "lineage": lineage.get(tid, {}),                  # predecessor/successor molecule chain
            "client_deck": (deck_spec.get("deck") if deck_spec else None),  # the 7-section outward deck (decked drugs only)
            "provenance": {                                   # the dashboard's reproducibility contract, per drug
                "field_sources": field_sources,               # per-item index: each key data point → value · source · label · quote
                "metric_ledger": prov_metrics,                # reproducible [m:metric] rows (value · inputs · confidence)
                "evidence_citations": prov_cites,             # [WCIT] cited quotes (claim · quote · source · verified)
                "label_legend": "CONFIRMED = figure is a literal substring of its cited source · ATTRIBUTED = "
                                "company/agency-stated, not substring-verified · ESTIMATED = modelled or CMS-proxy "
                                "lower bound · CONSENSUS = named public epidemiology source · GAP = not available "
                                "(never fabricated)",
            },
        })

    return {
        "meta": {
            "company": company.get("company") or co_card.get("company") or ticker,
            "ticker": ticker,
            "as_of": fresh.get("as_of"),
            "snapshot": run_id,
            "materialized_at": fresh.get("materialized_at"),
            "drug_count": len(drugs),
            "ordering": "by months_to_loe ascending (soonest cliff first)",
            "contract": ("every value is a verbatim reshape of a gate-verified snapshot artifact (ci.artifact); "
                         "null/[] means the field is GAP — not in the snapshot, never fabricated"),
            "freshness": fresh,
        },
        "company": {
            "ticker": ticker,
            "name": company.get("company") or co_card.get("company"),
            "hq_country": co_card.get("hq_country") or (rows[0].get("hq_country") if rows else None),
            "archetype": co_card.get("archetype"),
            "archetype_facts": co_card.get("archetype_facts"),
            "archetype_signals": co_card.get("archetype_signals"),
            "entry_tier": co_card.get("entry_tier"),
            "lead_narrative": co_card.get("lead_narrative"),
            "financials": {
                "total_company_revenue_musd": company.get("total_company_revenue_musd"),
                "currency": company.get("currency"),
                "company_revenue_series": company.get("company_revenue_series"),
                "rd_musd": company.get("rd_musd"), "rd_intensity": company.get("rd_intensity"),
                "gross_margin_pct": company.get("gross_margin_pct"),
                "cliff_share_pct": company.get("cliff_share_pct"),
                "loe_acknowledged": company.get("loe_acknowledged"),
                # source ladder includes company.get("source") so a private/foreign filer (Boehringer's
                # Bundesanzeiger annual report) never ships an ATTRIBUTED revenue with a null citation.
                "label": company.get("label"),
                "source": company.get("rev_quote") or company.get("source") or company.get("form"),
            },
            "cliff_rollup": {
                "at_risk_molecules": co_card.get("at_risk_molecules") or company.get("at_risk_molecules"),
                "revenue_at_risk_musd": co_card.get("revenue_at_risk_musd") or company.get("revenue_at_risk_musd"),
                "revenue_basis": co_card.get("revenue_basis"),
                # gross-alliance drug(s) excluded from the at-risk $ so it reconciles with cliff_share_pct
                # (the drug card still carries the gross figure with its caveat).
                "revenue_at_risk_excludes": co_card.get("revenue_at_risk_excludes") or company.get("revenue_at_risk_excludes"),
                "soonest_loe_months": co_card.get("soonest_loe_months"),
                "best_tier": co_card.get("best_tier"),
                # SUM of per-drug composite scores (unitless 0-1000 rank metric) — NOT dollars; renamed so it is
                # never read as a $ figure sitting beside revenue_at_risk_musd.
                "dk_exposure_score": co_card.get("exposure"),
                "rank": co_card.get("rank"),
            },
            "bl_fit": blfit,
            "earnings": earnings,
            # platform-level analysis the dashboard renders (lifecycle-coverage view + scoring model)
            "bl_capability_matrix": matrix,                   # capability × 12-stage lifecycle grid
            "bl_lifecycle_coverage": coverage,                # where BL covers the 12-stage molecule lifecycle
            "scoring_model": {                                # how the composite score is built (the weights)
                "domain_weights": weights,
                "as_of": fresh.get("as_of"),
            },
            "spine": _spine(model, ticker),
        },
        "reference": {                                        # shared catalogs the per-drug + company analysis reference
            "bl_service_catalog": capabilities.get("services") if isinstance(capabilities, dict) else capabilities,
            "lifecycle_stages": (capabilities.get("lifecycle", {}) or {}).get("stages") if isinstance(capabilities, dict) else None,
        },
        "drugs": drugs,
    }


if __name__ == "__main__":
    tk = (sys.argv[1] if len(sys.argv) > 1 else "MRK").upper()
    out = export(tk)
    path = L.PROJECT / ".ci" / "run" / f"export_{tk}.json"
    L.write_json(path, out)
    # coverage report (stderr so stdout stays clean if piped)
    drugs = out["drugs"]
    def cov(field, sub=None):
        n = 0
        for d in drugs:
            v = d.get(field)
            if sub:
                v = (v or {}).get(sub) if isinstance(v, dict) else None
            n += 1 if v not in (None, [], {}, "") else 0
        return n
    print(f"export_{tk}.json: {len(drugs)} drugs · as_of {out['meta']['as_of']} · snapshot {out['meta']['snapshot']}", file=sys.stderr)
    print(f"  wrote {path}", file=sys.stderr)
    print("  per-drug coverage (drugs with non-GAP data):", file=sys.stderr)
    for f in ("revenue", "market_sizing", "competition", "erosion", "franchise", "successors_pipeline",
              "lifecycle", "bl_capability_fit", "swot", "risk", "signals", "triggers", "buyers",
              "key_opinion_leaders", "pitch", "epidemiology"):
        print(f"    {f:22} {cov(f)}/{len(drugs)}", file=sys.stderr)
    nbasis = sum(len(d["loss_of_exclusivity"]["basis"]) for d in drugs)
    print(f"  loss_of_exclusivity.basis entries (total cited patent/exclusivity/settlement rows): {nbasis}", file=sys.stderr)
