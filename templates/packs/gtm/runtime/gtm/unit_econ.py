"""Unit economics — gross margin, LTV, CAC, payback.

Gross margins are sourced (config, from the pricing model). LTV uses the gross-retention assumption. CAC
is derived from actual trailing operating spend (a bank/spend store, e.g. the cf Plaid harness) over
modeled new customers when the store is available — otherwise an explicit [ASSUMPTION]. All assumptions
are labeled. The spend store path is config-driven (`sources.cf_spend.path`).
"""
from __future__ import annotations

import datetime as dt
import sqlite3

from . import scenarios, snapshot
from ._ctx import config, resolve


def _trailing_opex_usd(months: int = 12) -> float | None:
    """Sum of operating outflows from the configured spend store over the trailing window (best-effort)."""
    cfg = config()
    src = cfg.get("sources", {}).get("cf_spend", {})
    if not src.get("enabled"):
        return None
    path = resolve(src.get("path", ".dk/packs/cf/data/store.db"))
    if not path.exists():
        return None
    try:
        since = (dt.date.today() - dt.timedelta(days=30 * months)).isoformat()
        con = sqlite3.connect(path)
        row = con.execute(
            "SELECT COALESCE(SUM(amount),0) FROM transactions WHERE amount>0 AND pending=0 AND date>=?",
            (since,)).fetchone()
        con.close()
        return float(row[0] or 0)
    except Exception:
        return None


def compute(scenario_id: str | None = None) -> dict:
    cfg = config()
    a = cfg["assumptions"]
    pricing = cfg["pricing"]
    gm_t1 = pricing["tiers"]["tier1"]["gross_margin"]
    gm_t2 = pricing["tiers"]["tier2"]["gross_margin"]
    retention = a.get("gross_retention", 0.90)
    nrr = a.get("net_revenue_retention", 1.15)
    lifetime_years = 1.0 / max(1e-6, (1 - retention))

    # Representative ARR per tier = average use-case price.
    ucs = pricing["use_cases"]
    avg_t1 = sum(u["tier1_arr"] for u in ucs) / len(ucs)
    avg_t2 = sum(u["tier2_arr"] for u in ucs) / len(ucs)
    ltv_t1 = avg_t1 * gm_t1 * lifetime_years
    ltv_t2 = avg_t2 * gm_t2 * lifetime_years

    sid = scenario_id or next((s["id"] for s in cfg["scenarios"]["list"] if s.get("recommended")),
                              cfg["scenarios"]["list"][0]["id"])
    sc = scenarios.get(sid)

    blended_ltv = (ltv_t1 + ltv_t2) / 2

    # CAC three ways — same trailing-opex numerator, different customer denominators. Lead with the
    # actuals-based figure (defensible in diligence) and keep the modeled figure visible as upside
    # ("show both, lead defensible"). Opex is total operating spend, so these CACs are conservative
    # (overstated) until sales+marketing is tagged separately in the spend store.
    opex = _trailing_opex_usd()
    summ = (snapshot.load() or {}).get("summary", {}) or {}
    won_actual = summ.get("won")                 # actual won customers to date (CRM)
    modeled = sc["customers"]                     # modeled customers at M24 for this scenario
    blended_n = round((won_actual + modeled) / 2) if (won_actual and modeled) else None

    def _variant(label, n, lead, note):
        if not (opex and n):
            return None
        cac = round(opex / n)
        return {
            "label": label, "customers": n, "cac": cac,
            "ltv_cac": round(blended_ltv / cac, 1) if cac else None,
            "payback_months_tier2": round(cac / max(1, avg_t2 * gm_t2 / 12), 1) if cac else None,
            "lead": lead, "note": note,
        }

    variants = [v for v in [
        _variant("On actuals (won to date)", won_actual, True,
                 f"trailing-12mo opex ${opex:,.0f} ÷ {won_actual} won customers — conservative (opex incl. R&D/G&A)" if opex and won_actual else ""),
        _variant("Blended forward", blended_n, False, "midpoint of actuals + modeled"),
        _variant("On modeled customers (M24)", modeled, False,
                 f"opex ÷ {modeled} modeled customers — upside as the funded motions ramp" if modeled else ""),
    ] if v]

    lead = next((v for v in variants if v["lead"]), variants[0] if variants else None)
    if lead:
        cac, cac_basis = lead["cac"], lead["note"]
        ltv_cac, payback = lead["ltv_cac"], lead["payback_months_tier2"]
    else:
        cac = a.get("assumed_cac_usd", 25000)
        cac_basis = "[ASSUMPTION] — no spend store; set a real sales+marketing CAC"
        ltv_cac = round(blended_ltv / cac, 1) if cac else None
        payback = round(cac / max(1, avg_t2 * gm_t2 / 12), 1) if cac else None

    return {
        "scenario": sid,
        "gross_margin_tier1": gm_t1,
        "gross_margin_tier2": gm_t2,
        "gross_margin_blended": cfg["scenarios"]["blended_gross_margin"],
        "retention": retention,
        "nrr": nrr,
        "lifetime_years": round(lifetime_years, 1),
        "avg_arr_tier1": round(avg_t1),
        "avg_arr_tier2": round(avg_t2),
        "ltv_tier1": round(ltv_t1),
        "ltv_tier2": round(ltv_t2),
        "ltv_blended": round(blended_ltv),
        "cac": cac,                       # the DEFENSIBLE (actuals-based) CAC — what the memo leads with
        "cac_basis": cac_basis,
        "ltv_cac_ratio": ltv_cac,
        "payback_months_tier2": payback,
        "cac_variants": variants,         # all three, for the unit-economics table
        "opex_ttm_usd": round(opex) if opex else None,
        "won_customers_actual": won_actual,
    }
