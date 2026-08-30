"""Round options — model the financing structures against the re-based scenario ladder.

Ties raise SIZE → expansion (key-account + partner headcount) → which scenario it funds, and computes the
entry multiple (on NTM and M24 ARR) + dilution + founder retention each structure implies. The point: a
bottoms-up Base case can be a full ~10× NTM-ARR price at the current post-money but only ~4× the M24
build — so capital sizing and pricing are a real choice, not a fixed raise/dilution.

Options + cost assumptions live in `config.yaml: round`. Pure arithmetic; no external calls.
"""
from __future__ import annotations

from . import forecast
from ._ctx import config


def _scenarios_by_id() -> dict:
    return {s["id"]: s for s in forecast.scenarios()}


def _gtm_24mo_cost(scn: dict, costs: dict) -> int:
    """24-month fully-loaded GTM team cost to staff a scenario (key-account hires + partner managers)."""
    fdes = scn["fde_headcount"] or 0
    pms = -(-(scn["partners"] or 0) // costs.get("partners_per_manager", 9))  # ceil
    annual = fdes * costs["fde_loaded_usd_year"] + pms * costs["partner_mgr_loaded_usd_year"]
    return {"fdes": fdes, "partner_managers": pms, "gtm_24mo_usd": annual * 2}


def model() -> dict:
    cfg = config()
    rnd = cfg["round"]
    costs = rnd["costs"]
    scn = _scenarios_by_id()
    base = scn["base"]
    ntm = base["ramp"][4]          # M12 ARR (next twelve months)
    m24 = base["ramp"][-1]         # M24 ARR
    founder_pre = rnd["founder_pct_pre"]

    # Capital need per scenario = 24-mo GTM team + first paid demand-gen + scenario-independent platform/G&A.
    funding = {}
    for sid, s in scn.items():
        c = _gtm_24mo_cost(s, costs)
        c["demand_gen_24mo_usd"] = costs.get("demand_gen_24mo_usd", 0)
        c["non_gtm_24mo_usd"] = costs.get("non_gtm_24mo_usd", 0)
        c["capital_need_usd"] = (c["gtm_24mo_usd"] + c["demand_gen_24mo_usd"] + c["non_gtm_24mo_usd"])
        funding[sid] = c

    options = []
    for o in rnd["options"]:
        raise_ = o["raise_usd"]
        post = o["post_money_usd"]
        dilution = raise_ / post if post else None
        funds_id = o.get("funds", "base")
        need = funding.get(funds_id, {}).get("capital_need_usd")
        options.append({
            "id": o["id"], "label": o["label"], "note": o.get("note"),
            "raise_usd": raise_, "post_money_usd": post, "pre_money_usd": post - raise_,
            "dilution_pct": dilution,
            "founder_pct_after": round(founder_pre * (1 - dilution), 4) if dilution is not None else None,
            "ntm_multiple": round(post / ntm, 1) if ntm else None,
            "m24_multiple": round(post / m24, 1) if m24 else None,
            "funds_scenario": funds_id,
            "funds_scenario_arr": scn.get(funds_id, {}).get("total_arr"),
            "capital_need_usd": need,
            "covers_need": (need is not None and raise_ >= need),
        })

    return {
        "ntm_arr": ntm, "m24_arr": m24, "founder_pct_pre": founder_pre,
        "base_label": base["label"], "options": options, "funding": funding,
        "scenarios": {sid: {"label": s["label"], "total_arr": s["total_arr"],
                            "fde_headcount": s["fde_headcount"], "partners": s["partners"],
                            "key_accounts": s["key_accounts"]} for sid, s in scn.items()},
    }
