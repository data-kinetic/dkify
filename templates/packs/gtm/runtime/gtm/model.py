"""Bottoms-up growth / ARR model.

Builds ARR from a scenario's segment mix (customers × pricing) and phases it across the horizon to
produce the `arrRampQuarterly` a downstream cap-table / forecast engine consumes. Reconciles the
modeled build against the actual CRM pipeline snapshot when one is present.
"""
from __future__ import annotations

import pandas as pd

from . import scenarios, snapshot
from ._ctx import config


def _pipeline_actuals() -> dict:
    """Summarize the CRM snapshot (actuals) if available."""
    snap = snapshot.load()
    if not snap:
        return {"have": False}
    s = snap.get("summary") or {}
    df = snapshot.deals_df()
    open_usd = s.get("open_pipeline_usd")
    won_usd = s.get("won_ttm_usd")
    if open_usd is None and not df.empty and "amount" in df:
        open_usd = float(df.loc[~df.get("is_closed_won", False).astype(bool), "amount"].fillna(0).sum())
    if won_usd is None and not df.empty and "amount" in df:
        won_usd = float(df.loc[df.get("is_closed_won", False).astype(bool), "amount"].fillna(0).sum())
    return {
        "have": True,
        "as_of": snap.get("as_of"),
        "deal_count": s.get("deal_count", len(df)),
        "open_pipeline_usd": round(open_usd or 0),
        "weighted_pipeline_usd": round(s.get("weighted_pipeline_usd") or 0),
        "won_ttm_usd": round(won_usd or 0),
    }


def build(scenario_id: str | None = None) -> dict:
    cfg = config()
    sid = scenario_id or next((s["id"] for s in cfg["scenarios"]["list"] if s.get("recommended")),
                              cfg["scenarios"]["list"][0]["id"])
    sc = scenarios.get(sid)
    actuals = _pipeline_actuals()

    # Coverage: modeled year-2 ARR vs actual open pipeline (a sanity check, not a forecast).
    coverage = None
    if actuals["have"] and actuals["open_pipeline_usd"]:
        coverage = round(actuals["open_pipeline_usd"] / sc["total_arr"], 2)

    return {
        "scenario": sid,
        "scenario_label": sc["label"],
        "total_arr": sc["total_arr"],
        "customers": sc["customers"],
        "gross_profit": sc["gross_profit"],
        "gross_margin": sc["gross_margin"],
        "segments": sc["segments"],
        "arr_ramp_quarterly": sc["ramp"],          # → cap-table forecast.arrRampQuarterly
        "m24_arr": sc["ramp"][-1],
        "pipeline": actuals,
        "pipeline_coverage_x": coverage,
        "engine_forecast_input": {
            "arrRampQuarterly": sc["ramp"],
            "monthlyBurn": cfg.get("raise", {}).get("canonical", {}).get("monthly_burn", None),
        },
    }


def segments_frame(result: dict) -> pd.DataFrame:
    return pd.DataFrame(result["segments"])
