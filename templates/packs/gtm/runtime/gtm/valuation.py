"""Valuation — ARR × forward multiple + sensitivity, reconciled to the round.

Mirrors a cap-table engine's valueByArr + reconcile (ARR×multiple; ±15% band vs the round post-money).
The external engine remains canonical for the cap-table math; this layer ties the growth model's M24 ARR
to the round's post-money so the story is internally consistent.
"""
from __future__ import annotations

from ._ctx import config


def _arr_points() -> dict:
    """NTM (M12) and M24 ARR of the anchor (recommended) scenario, from the bottoms-up forecast."""
    from . import forecast
    ramp = forecast.compute().get("ramp") or []
    ntm = ramp[len(ramp) // 2] if ramp else None    # M12 = mid of the 8-quarter ramp
    m24 = ramp[-1] if ramp else None
    return {"ntm": ntm, "m24": m24}


def value(arr_point: float | None = None, multiple: float | None = None) -> dict:
    """Value on NTM forward-ARR by default (small trailing base; M24×10× breaks the reconcile band).
    The multiple comes from the configured comp band (`valuation_comps`); lead with the floor, discounted
    for unproven paid-GTM, and report the M24 multiple as the cheap forward check."""
    cfg = config()
    a = cfg["assumptions"]
    comps = cfg.get("valuation_comps", {})
    pts = _arr_points()
    basis = a.get("valuation_basis", "ntm")
    ntm, m24 = pts["ntm"], pts["m24"]

    arr = arr_point if arr_point is not None else (ntm if basis == "ntm" else m24)
    mult = multiple if multiple is not None else a.get(
        "ntm_multiple" if basis == "ntm" else "m24_multiple", a.get("forward_multiple", 10))
    implied = arr * mult if arr else None

    raise_ = cfg["raise"]["canonical"]
    post = raise_["post_money_usd"]
    delta = (post - implied) / implied if implied else None

    entry = {
        "ntm_multiple": round(post / ntm, 1) if ntm else None,
        "m24_multiple": round(post / m24, 1) if m24 else None,
    }
    band = comps.get("ntm_multiple_band", {}) if basis == "ntm" else comps.get("m24_multiple_band", {})
    sens_arr = [arr * 0.8, arr, arr * 1.2] if arr else []
    grid = [{"arr": round(x), "multiple": mult, "valuation": round(x * mult)} for x in sens_arr]

    return {
        "basis": basis,
        "ntm_arr": round(ntm) if ntm else None,
        "m24_arr": round(m24) if m24 else None,
        "arr_point": round(arr) if arr else None,
        "forward_multiple": mult,
        "implied_valuation": round(implied) if implied else None,
        "round_post_money": post,
        "delta_pct": delta,
        "consistent": (delta is not None and abs(delta) <= 0.15),
        "entry_multiples": entry,
        "comp_band": band,
        "at_or_below_band_floor": (entry["ntm_multiple"] is not None and band.get("low") is not None
                                   and (entry["ntm_multiple"] if basis == "ntm" else entry["m24_multiple"]) <= band["low"]),
        "median_series_a_post_usd": comps.get("median_series_a_post_usd"),
        "sensitivity": grid,
        "raise_amount": raise_["amount_usd"],
        "dilution_pct": raise_["dilution_pct"],
        "entity": raise_["entity"],
    }
