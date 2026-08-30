"""Persist computed key values to the database for the dashboard.

Each compute command can call store.* to upsert its run; `gtm publish` writes everything at once.
Tables are flat and dashboard-friendly. The DB itself is the shared dk_runtime Database (central
Postgres with a SQLite fallback), reached through the thin `db` adapter.
"""
from __future__ import annotations

import datetime as dt

import pandas as pd

from . import ci, db, forecast, model, round as roundmod, scenarios, unit_econ, usefunds, valuation


def _today() -> str:
    return dt.date.today().isoformat()


def publish_all(scenario_id: str | None = None) -> dict:
    run = _today()
    counts = {}

    scs = scenarios.build()
    counts["scenarios"] = db.write_table("scenarios", pd.DataFrame([
        {"id": s["id"], "label": s["label"], "recommended": s["recommended"],
         "confidence": s["confidence"], "total_arr": s["total_arr"], "customers": s["customers"],
         "fde_headcount": s["fde_headcount"], "key_accounts": s["key_accounts"],
         "molecules_per_account": s["molecules_per_account"], "partners": s["partners"],
         "gross_profit": s["gross_profit"]} for s in scs]), run)

    # ARR ramp (long form: scenario × quarter)
    ramp_rows = []
    for s in scs:
        for q, lvl in enumerate(s["ramp"]):
            ramp_rows.append({"scenario": s["id"], "quarter": q, "arr": lvl})
    counts["arr_model"] = db.write_table("arr_model", pd.DataFrame(ramp_rows), run)

    m = model.build(scenario_id)
    counts["pipeline_snapshot"] = db.write_table("pipeline_snapshot", pd.DataFrame([{
        **{k: v for k, v in m["pipeline"].items() if k != "have"},
        "pipeline_coverage_x": m["pipeline_coverage_x"], "scenario": m["scenario"]}]), run) if m["pipeline"].get("have") else 0

    ue = unit_econ.compute(scenario_id)
    counts["unit_economics"] = db.write_table("unit_economics", pd.DataFrame([{
        k: v for k, v in ue.items() if not isinstance(v, (list, dict))}]), run)

    val = valuation.value()
    counts["valuation"] = db.write_table("valuation", pd.DataFrame([{
        k: v for k, v in val.items() if not isinstance(v, (list, dict))}]), run)

    uf = usefunds.build()
    counts["use_of_funds"] = db.write_table("use_of_funds", pd.DataFrame(uf["allocations"]), run)

    # Realistic Base-case forecast (one row) + its quarterly ramp (long form).
    fc = forecast.compute()
    counts["forecast"] = db.write_table("forecast", pd.DataFrame([{
        "confirmed_base_usd": fc["confirmed_base_usd"], "win_rate": fc["win_rate"],
        "m24_realistic_arr": fc["m24_realistic_arr"],
        "fde_key_accounts_m24": fc["fde_key_accounts_m24"],
        "fde_molecules_per_account_m24": fc["fde_molecules_per_account_m24"],
        "ci_grounded": bool(fc.get("ci_drivers"))}]), run)
    fr_rows = [{"quarter": q, "base": fc["base_series"][q], "partner": fc["partner_series"][q],
                "fde": fc["fde_series"][q], "total": fc["ramp"][q]} for q in range(len(fc["ramp"]))]
    counts["forecast_ramp"] = db.write_table("forecast_ramp", pd.DataFrame(fr_rows), run)

    # Target universe from the intelligence backend (key accounts behind the key-account motion).
    uni = ci.load()
    if uni and uni.get("accounts"):
        counts["target_universe"] = db.write_table("target_universe", pd.DataFrame([{
            "company": a["company"], "ticker": a.get("ticker"), "best_tier": a.get("best_tier"),
            "exposure": a.get("exposure"), "at_risk_molecules": a.get("at_risk_molecules"),
            "revenue_at_risk_musd": a.get("revenue_at_risk_musd"),
            "revenue_est_musd": a.get("revenue_est_musd"),   # company revenue → addressable-revenue scorecard
            "soonest_loe_months": a.get("soonest_loe_months"), "archetype": a.get("archetype"),
            "gtm_tier": a.get("gtm_tier")} for a in uni["accounts"]]), run)

    # Round financing options (raise → expansion → dilution/multiples).
    ro = roundmod.model()
    counts["round_options"] = db.write_table("round_options", pd.DataFrame([{
        "id": o["id"], "label": o["label"], "raise_usd": o["raise_usd"],
        "post_money_usd": o["post_money_usd"], "dilution_pct": o["dilution_pct"],
        "founder_pct_after": o["founder_pct_after"], "ntm_multiple": o["ntm_multiple"],
        "m24_multiple": o["m24_multiple"], "funds_scenario": o["funds_scenario"],
        "covers_need": o["covers_need"]} for o in ro["options"]]), run)

    return {"run_date": run, "engine": db.kind(), "rows": counts}
