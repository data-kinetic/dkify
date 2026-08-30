"""Bottoms-up, motion-driven revenue forecast — the realistic Base case.

Grounded in CRM actuals (win rate, motion split, confirmed ARR) and the go-forward `pricing` matrix.
Two motions drive net-new ARR on top of the confirmed base:

  - Partner-led (Tier-2 SaaS): partners × logos/quarter × use-cases/logo × Tier-2 price.
  - Key-account / land-and-expand (Tier-1 private): key accounts × expansion-units × use-cases/unit ×
    Tier-1 price (expansion depth ramps over the horizon; bounded by team capacity).

Also decomposes the scenario targets into the partner logos + key accounts each requires, and flags
feasibility vs current win rate / velocity. When a target universe is configured (see ci.py), the
key-account motion's account count and per-account depth are grounded in that universe.
"""
from __future__ import annotations

from ._ctx import config
from . import snapshot, ci


def _tier_avg(tier_key: str) -> float:
    ucs = config()["pricing"]["use_cases"]
    field = "tier1_arr" if tier_key == "tier1" else "tier2_arr"
    return sum(u[field] for u in ucs) / len(ucs)


def _ease(t: float, shape: str) -> float:
    """Map ramp progress t∈[0,1] → [0,1]. `s-curve` = smoothstep (3t²−2t³): slow start, fast middle,
    slow finish — the real shape of a funded GTM ramp. Endpoint-exact (0→0, 1→1), so the M24 endpoint is
    UNCHANGED vs linear; only the intra-ramp phasing differs (kills an artificial Q1 jump and reconciles
    the code with config `assumptions.arr_ramp_shape`)."""
    if shape == "s-curve":
        return t * t * (3 - 2 * t)
    return t  # linear


def _interp(a: float, b: float, q: int, h: int, shape: str = "linear") -> float:
    return a + (b - a) * _ease(q / h, shape)


def compute(overrides: dict | None = None) -> dict:
    """Bottoms-up M24 forecast. `overrides` lets a scenario vary the raise-funded growth levers
    (`key_accounts_m24`, `modeled_molecules_per_account`, `partners_m24`) on the same engine — key
    accounts stay bounded by the target universe's addressable count, so expansion can't exceed reality.
    """
    overrides = overrides or {}
    cfg = config()
    f = cfg["forecast"]
    H = f.get("horizon_quarters", 8)
    base = f.get("base_arr_usd", 0)
    nrr = cfg["assumptions"].get("net_revenue_retention", 1.15)
    shape = cfg["assumptions"].get("arr_ramp_shape", "linear")
    # Key-account land-probability: not every modeled expansion-unit × use-case lands. Default 1.0
    # (neutral — the config Base is unchanged) but exposed as an honest sensitivity lever, symmetric
    # with the partner motion's win rate. Set forecast.motions.fde.land_probability < 1 to haircut it.
    fde_lp = f["motions"]["fde"].get("land_probability", 1.0)

    pm = dict(f["motions"]["partner"])
    fde = dict(f["motions"]["fde"])
    arr_per_logo = pm["use_cases_per_logo"] * _tier_avg(pm["tier"])
    t1 = _tier_avg(fde["tier"])

    # Ground the key-account motion in the configured target universe when available: the addressable
    # accounts cap key_accounts_m24, and their real expansion-unit counts set molecules_per_account_m24
    # — replacing the config guesses with cited data.
    ci_drivers = ci.drivers() if fde.get("ci_grounded") else None
    addressable = (ci_drivers or {}).get("addressable_accounts") or 0
    runway = (ci_drivers or {}).get("runway_molecules_per_account")
    if ci_drivers:
        if addressable:
            fde["key_accounts_m24"] = min(fde["key_accounts_m24"], addressable)
            fde["key_accounts_start"] = min(fde["key_accounts_start"], addressable)
        med = ci_drivers.get("median_molecules_per_account")
        if med:
            fde["molecules_per_account_m24"] = med

    # Scenario overrides win — but key-account expansion is still bounded by the addressable universe,
    # and depth by each account's real expansion runway.
    if "key_accounts_m24" in overrides:
        ka = overrides["key_accounts_m24"]
        fde["key_accounts_m24"] = min(ka, addressable) if addressable else ka
        fde["key_accounts_start"] = min(fde["key_accounts_start"], fde["key_accounts_m24"])
    if "modeled_molecules_per_account" in overrides:
        mm = overrides["modeled_molecules_per_account"]
        fde["molecules_per_account_m24"] = min(mm, runway) if runway else mm
    if "partners_m24" in overrides:
        pm["partners_m24"] = overrides["partners_m24"]

    # Motion series are NET-NEW on top of the confirmed base (subtract the q0 level so the base's
    # current partner/key-account production isn't double-counted).
    raw_partner, raw_fde, cum_logos = [], [], 0.0
    for q in range(H + 1):
        partners_q = _interp(pm["partners_start"], pm["partners_m24"], q, H, shape)
        cum_logos += partners_q * pm["logos_per_partner_per_quarter"] * pm.get("ramp_win_rate", f["win_rate"])
        raw_partner.append(cum_logos * arr_per_logo)
        key_q = _interp(fde["key_accounts_start"], fde["key_accounts_m24"], q, H, shape)
        mol_q = _interp(fde["molecules_per_account_start"], fde["molecules_per_account_m24"], q, H, shape)
        raw_fde.append(key_q * mol_q * fde["use_cases_per_molecule"] * t1 * fde_lp)

    p0, f0 = raw_partner[0], raw_fde[0]
    ramp, partner_series, fde_series, base_series = [], [], [], []
    for q in range(H + 1):
        base_q = base * (nrr ** (q / 4.0))
        pn = raw_partner[q] - p0
        fn = raw_fde[q] - f0
        base_series.append(round(base_q)); partner_series.append(round(pn)); fde_series.append(round(fn))
        ramp.append(round(base_q + pn + fn))

    m24 = ramp[-1]
    arr_per_account_m24 = fde["molecules_per_account_m24"] * fde["use_cases_per_molecule"] * t1
    fde_capacity = fde.get("fde_capacity_accounts", 3)
    key_accounts = round(fde["key_accounts_m24"])
    partner_logos = round(cum_logos)

    return {
        "confirmed_base_usd": base, "win_rate": f["win_rate"],
        "arr_per_logo": round(arr_per_logo), "arr_per_account_m24": round(arr_per_account_m24),
        "tier1_avg_uc_price": round(t1), "tier2_avg_uc_price": round(_tier_avg("tier2")),
        "m24_realistic_arr": m24,
        "ramp": ramp, "partner_series": partner_series, "fde_series": fde_series, "base_series": base_series,
        "motion_won_actuals": (snapshot.load() or {}).get("summary", {}).get("motion_won"),
        "velocity": (snapshot.load() or {}).get("summary", {}).get("velocity_by_quarter"),
        "ci_drivers": ci_drivers,
        "addressable_accounts": addressable,
        "fde_key_accounts_m24": key_accounts,
        "fde_headcount": -(-key_accounts // fde_capacity),  # ceil
        "fde_molecules_per_account_m24": fde["molecules_per_account_m24"],
        "partner_logos_m24": partner_logos,
        "partners_m24": pm["partners_m24"],
    }


def scenarios() -> list[dict]:
    """Re-based Conservative/Base/Aggressive ladder — each computed bottoms-up on the same engine,
    differing by raise-funded key-account expansion (`fde_headcount` → key accounts), partner ramp, and
    expansion depth. Driver sets live in `config.yaml: scenarios.list[*].drivers`.
    """
    cfg = config()
    cap = cfg["forecast"]["motions"]["fde"].get("fde_capacity_accounts", 3)
    gm = cfg["scenarios"].get("blended_gross_margin", 0.72)
    out = []
    for sc in cfg["scenarios"]["list"]:
        dr = sc.get("drivers", {}) or {}
        ov = {}
        hc = dr.get("fde_headcount")
        if hc is not None:
            ov["key_accounts_m24"] = hc * cap
        if "modeled_molecules_per_account" in dr:
            ov["modeled_molecules_per_account"] = dr["modeled_molecules_per_account"]
        if "partners_m24" in dr:
            ov["partners_m24"] = dr["partners_m24"]
        r = compute(ov)
        total = r["m24_realistic_arr"]
        out.append({
            "id": sc["id"], "label": sc["label"], "recommended": sc.get("recommended", False),
            "confidence": sc.get("confidence"), "risk": sc.get("risk"),
            "total_arr": total, "gross_profit": round(total * gm), "gross_margin": gm,
            "ramp": r["ramp"],
            "fde_headcount": hc, "key_accounts": r["fde_key_accounts_m24"],
            "molecules_per_account": r["fde_molecules_per_account_m24"],
            "partners": r["partners_m24"], "partner_logos": r["partner_logos_m24"],
            "customers": r["fde_key_accounts_m24"] + r["partner_logos_m24"],
            "addressable_accounts": r["addressable_accounts"],
            "split": {"base": r["base_series"][-1], "partner": r["partner_series"][-1], "fde": r["fde_series"][-1]},
        })
    return out
