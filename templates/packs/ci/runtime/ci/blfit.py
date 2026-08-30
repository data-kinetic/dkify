"""blfit.py — 007 BL 10-dimension company fit score.  [CITED][EVAL]

The BL target-scoring model (ATTRIBUTED to BEHAVIOR-LABS-SCORING.md): 10 weighted dimensions scored 1-10
from each dimension's CITED signal (or a labelled GAP default of 5 where our data has no signal), × weight,
summed (max 170), tiered. A BL-canonical company prioritization alongside propensity. Reproducible.
"""
from __future__ import annotations

from . import ci_lib as L

# Dimension signals with NO per-company derivation — they map to a constant GAP 5 on every company, so they
# add dead weight + a fake 'signal' to the breakdown. Excluded from the score/max/tiering (see score_company).
_DEAD_SIGNALS = {"pipeline_complexity", "gap"}


def _model():
    return L.read_json(L.PROJECT / ".ci" / "data" / "bl_fit_dimensions.json")


def _scale(v, lo, hi):
    """Map a value in [lo,hi] → an integer 1..10 (clamped)."""
    if v is None:
        return None
    f = (float(v) - lo) / (hi - lo) if hi > lo else 0
    return max(1, min(10, int(round(1 + 9 * max(0.0, min(1.0, f))))))


def signals(cfg) -> dict:
    """Per-ticker cited signals the dimensions derive from. GAP-safe."""
    from . import stages as S
    ao = L.PROJECT / cfg["paths"]["analysis_out"]
    J = lambda f: L.read_json(ao / f) if (ao / f).exists() else {}
    companies = {c["ticker"]: c for c in (J("companies.json") or [])} if (ao / "companies.json").exists() else {}
    company = J("company.json")
    triggers, threats = J("triggers.json"), J("threats.json")
    uni = [m for m in S.load_universe(cfg) if S.geo_allowed(m["hq_country"])]
    from . import propensity
    sig = {}
    for m in uni:
        tk = m["ticker"]
        d = sig.setdefault(tk, {"at_risk": 0, "filers": [], "triggers": 0, "data_officer": False,
                                "oncology": False})
        d["at_risk"] += 1
        tid = S._tid(m)
        th = threats.get(tid) or {}
        d["filers"].append(th.get("filer_count") or 0)
        d["triggers"] += len(triggers.get(tid) or [])
        present, _ = propensity.data_officer(m)
        d["data_officer"] = d["data_officer"] or present
        if "oncolog" in (m.get("therapeutic_area", "") or "").lower():
            d["oncology"] = True
    for tk, d in sig.items():
        co = company.get(tk) or {}
        d["total_rev"] = co.get("total_company_revenue_musd")
        d["rev_at_risk"] = co.get("revenue_at_risk_musd")
        d["cap_gap"] = (co.get("cliff_share_pct"))      # proxy: at-risk share of company → decision-intel gap
    return sig


def score_company(tk, s, model) -> dict:
    """Score each of the 10 dimensions from its mapped signal (or GAP default 5)."""
    fc_max = max(s.get("filers") or [0]) if s.get("filers") else 0
    derive = {
        "cliff_exposure":        _scale(s.get("at_risk"), 1, 6),
        "pipeline_complexity":   None,                                  # no per-company pipeline signal → GAP
        "competitive_pressure":  _scale(fc_max, 0, 20),
        "revenue_at_risk":       _scale(s.get("rev_at_risk"), 0, 15000),
        "data_officer_present":  8 if s.get("data_officer") else 4,
        "trigger_count":         _scale(s.get("triggers"), 0, 6),
        "total_company_revenue": _scale(s.get("total_rev"), 0, 90000),
        "oncology_ta":           8 if s.get("oncology") else None,      # GAP where not oncology-derivable
        "gap":                   None,                                  # Origin CV Fit — no signal
        "capability_gap":        _scale(s.get("cap_gap"), 0, 1),
    }
    # Drop the dimensions whose signal is NEVER derivable (a constant GAP 5 on all 176 companies adds dead
    # weight + a fake 'signal' to the breakdown). Score + max + tiering reflect only the dimensions that vary.
    live = [d for d in model["dimensions"] if d["signal"] not in _DEAD_SIGNALS]
    dims, total = [], 0
    for d in live:
        raw = derive.get(d["signal"])
        if raw is None:
            sc, src = 5, "GAP"                                          # labelled neutral default
        else:
            sc, src = raw, d["signal"]
        total += sc * d["weight"]
        dims.append({"name": d["name"], "weight": d["weight"], "score": sc,
                     "source": src, "label": "GAP" if src == "GAP" else "CONFIRMED"})
    new_max = sum(10 * d["weight"] for d in live)                       # max over the LIVE dimensions only
    ratio = new_max / model["max"] if model.get("max") else 1          # rescale the tier thresholds to the new max
    tier = next(t["tier"] for t in model["tiers"] if total >= t["min"] * ratio)
    return {"ticker": tk, "dimensions": dims, "total": total, "max": new_max,
            "tier": tier, "metric_id": f"bl_fit_{tk.lower()}", "label": "ATTRIBUTED"}


def by_company(cfg) -> dict:
    model = _model()
    sig = signals(cfg)
    return {tk: score_company(tk, s, model) for tk, s in sig.items()}


def stage_blfit(cfg):
    L.write_json(L.PROJECT / cfg["paths"]["analysis_out"] / "bl_fit.json", by_company(cfg))


if __name__ == "__main__":
    import sys
    cfg = L.load_config()
    rows = by_company(cfg)
    keys = [a for a in sys.argv[1:] if not a.startswith("-")] or \
        [r["ticker"] for r in sorted(rows.values(), key=lambda x: -x["total"])[:8]]
    for k in keys:
        r = rows.get(k)
        if r:
            print(f"  {k:6} {r['total']:>3}/{r['max']}  {r['tier']}")
