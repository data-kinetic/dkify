"""Capital-allocation harness — evaluate SPEND PATTERNS against the model, not a top-down split.

Challenges the legacy `use_of_funds` bridge split (65.7% to "partner", $0 to key hires) by mapping each
dollar to capacity and running it through the SAME forecast engine the rest of the harness uses:

    $ direct GTM  → N FDE-equivalent heads → key accounts → forecast.compute() → ARR
    $ partner     → programmatic enablement (fixed) OR managers (headcount-scaled, the real legacy cost)
    $ key hires   → leadership funded explicitly
    $ platform / G&A / demand-gen → fixed lines

For each allocation archetype it sizes the 24-month capital need bottoms-up, FLEXES the raise to it,
prices the round off the scenario's NTM ARR, and reports capital efficiency (net-new M24 ARR ÷ raise). An
optimizer sweeps the direct-head count for the efficiency frontier and picks a recommendation, surfacing
the saturation point where the addressable universe caps direct ARR. Inputs live in
`config.yaml: capital_planning`. Report-only: nothing here mutates `use_of_funds` or `raise.canonical`.
"""
from __future__ import annotations

from . import forecast
# `_ctx`, not `config`: this pack's plumbing is the shim over `dk_runtime.PackContext`
# and there is no local `config.py`. These two modules were missed when the rest of the
# pack moved, so `python -m gtm <anything>` died at import — `__main__` imports every
# module up front, so a single stale import takes the whole CLI down, not one command.
from ._ctx import config


def _ceil_div(a: int, b: int) -> int:
    return -(-int(a) // int(b))


def _round_to(x: float, step: int) -> int:
    return int(round(x / step) * step) if step and step > 1 else int(round(x))


def _key_hires_total(cp: dict) -> int:
    """Leadership funded as an explicit 24-month line (loaded annual × 2)."""
    return sum(h.get("count", 1) * h["loaded_usd_year"] for h in cp.get("key_hires", [])) * 2


def _capacity(cfg: dict) -> int:
    return cfg["forecast"]["motions"]["fde"].get("fde_capacity_accounts", 3)


# ── evaluate one allocation policy: dollars → drivers → ARR → flexed round ─────
def _evaluate(policy: dict) -> dict:
    cfg = config()
    cp = cfg["capital_planning"]
    rc = cfg["round"]["costs"]
    cap = _capacity(cfg)
    direct_heads = policy["direct_heads"]
    partners = policy.get("partners_m24")

    overrides = {"key_accounts_m24": direct_heads * cap, "partners_m24": partners,
                 "modeled_molecules_per_account": policy.get("modeled_molecules_per_account")}
    overrides = {k: v for k, v in overrides.items() if v is not None}
    f = forecast.compute(overrides)
    ramp = f["ramp"]
    m24 = f["m24_realistic_arr"]
    ntm = ramp[len(ramp) // 2] if ramp else 0
    net_new = m24 - f["confirmed_base_usd"]

    # ── capital lines (24-month) ─────────────────────────────────────────────
    direct_gtm = direct_heads * cp["direct_head_loaded_usd_year"] * 2
    if policy.get("partner_mode") == "programmatic":
        partner_cost = cp["partner_programmatic_24mo_usd"]
    else:  # managers — the real headcount-scaled cost (round.costs), what today's plan actually costs
        mgrs = _ceil_div(partners or 0, rc.get("partners_per_manager", 9))
        partner_cost = mgrs * rc["partner_mgr_loaded_usd_year"] * 2
    key_hires = _key_hires_total(cp) if policy.get("fund_key_hires") else 0
    platform = cp["platform_rnd_24mo_usd"]
    gna = cp["gna_runway_24mo_usd"]
    demand_gen = cp.get("demand_gen_24mo_usd", rc.get("demand_gen_24mo_usd", 0))
    subtotal = direct_gtm + partner_cost + key_hires + platform + gna + demand_gen
    buffer = round(subtotal * cp.get("buffer_pct", 0.0))
    raise_ = _round_to(subtotal + buffer, cp.get("raise_round_to_usd", 1))

    # ── flexed valuation/dilution (priced off THIS scenario's NTM) ───────────
    mult = cfg["assumptions"].get("ntm_multiple", 12)
    founder_pre = cfg["round"]["founder_pct_pre"]
    post = round(ntm * mult) if ntm else None
    dilution = (raise_ / post) if post else None
    founder_after = round(founder_pre * (1 - dilution), 4) if dilution is not None else None
    efficiency = (net_new / raise_) if raise_ else None   # net-new M24 ARR per $1 raised

    return {
        "id": policy["id"], "label": policy["label"],
        "direct_heads": direct_heads, "key_accounts": f["fde_key_accounts_m24"],
        "partners": f["partners_m24"], "partner_mode": policy.get("partner_mode", "managers"),
        "depth": f["fde_molecules_per_account_m24"],
        "m24_arr": m24, "ntm_arr": ntm, "net_new_arr": net_new,
        "mix": {"base": f["base_series"][-1], "partner": f["partner_series"][-1], "fde": f["fde_series"][-1]},
        "lines": {"direct_gtm": direct_gtm, "partner": partner_cost, "key_hires": key_hires,
                  "platform_rnd": platform, "gna_runway": gna, "demand_gen": demand_gen, "buffer": buffer},
        "raise_usd": raise_, "post_money_usd": post, "dilution_pct": dilution,
        "founder_pct_after": founder_after, "efficiency": efficiency,
        "fund_key_hires": bool(policy.get("fund_key_hires")),
        "addressable_cap": f["addressable_accounts"],
    }


def _archetypes() -> list[dict]:
    return [_evaluate(p) for p in config()["capital_planning"]["archetypes"]]


# ── optimizer: sweep direct-head count for the efficiency frontier ────────────
def _optimize() -> dict:
    cfg = config()
    cp = cfg["capital_planning"]
    opt = cp.get("optimizer", {})
    cap = _capacity(cfg)
    addressable = forecast.compute({}).get("addressable_accounts") or 0
    lo = opt.get("direct_heads_min", 2)
    saturate = _ceil_div(addressable, cap) if addressable else lo + 6
    hi = max(saturate + 2, lo)   # +2 past saturation to show diminishing returns
    floor = opt.get("arr_floor_usd", 0)
    ceiling = opt.get("raise_ceiling_usd")   # realistic Series-A envelope for the HEADLINE pick
    # Hold partner + depth at the thesis (programmatic) settings; vary only the direct-head count.
    thesis = next((a for a in cp["archetypes"] if a["id"] == "thesis"), cp["archetypes"][-1])
    frontier = []
    for n in range(lo, hi + 1):
        frontier.append(_evaluate({
            "id": f"opt{n}", "label": f"{n} direct heads",
            "direct_heads": n, "partners_m24": thesis.get("partners_m24"),
            "partner_mode": "programmatic",
            "modeled_molecules_per_account": thesis.get("modeled_molecules_per_account"),
            "fund_key_hires": True}))
    # Headline recommendation: most capital-efficient point that clears the ARR floor AND fits the raise
    # ceiling. The unconstrained optimum (full saturation) is reported separately as the frontier's end.
    eligible = [e for e in frontier if (e["m24_arr"] or 0) >= floor
                and (ceiling is None or (e["raise_usd"] or 0) <= ceiling)]
    best = max(eligible or frontier, key=lambda e: e["efficiency"] or 0)
    best = {**best, "label": "Optimizer recommendation"}
    unconstrained = max(frontier, key=lambda e: e["efficiency"] or 0)
    return {"frontier": frontier, "best": best, "unconstrained": unconstrained,
            "arr_floor_usd": floor, "raise_ceiling_usd": ceiling,
            "addressable": addressable, "saturation_heads": saturate}


def compute() -> dict:
    cfg = config()
    archs = _archetypes()
    opt = _optimize()
    current = next((a for a in archs if a["id"] == "legacy"), archs[0])
    canonical_raise = cfg["raise"]["canonical"]["amount_usd"]
    # The published bridge-split allocation — the thing being challenged. Anchored to the PRE-ADOPTION
    # raise so the before/after holds even after the bottoms-up plan is adopted.
    legacy_raise = cfg["capital_planning"].get("legacy_raise_usd", canonical_raise)
    uf = cfg["use_of_funds"]
    bs = uf.get("legacy_bridge_split", uf.get("bridge_split", {}))
    published = {
        "partner_ecosystem": round(bs.get("tier2_growth", 0) * legacy_raise),
        "sales_acceleration": round(bs.get("tier1_growth", 0) * legacy_raise),
        "engineering_platform": round(bs.get("shared_platform", 0) * legacy_raise),
        "key_hires": 0, "raise_usd": legacy_raise,
    }
    return {"archetypes": archs, "current": current, "recommendation": opt["best"],
            "frontier": opt["frontier"], "optimizer": opt, "published": published,
            "base_facts": {"addressable": opt["addressable"], "capacity": _capacity(cfg),
                           "saturation_heads": opt["saturation_heads"], "canonical_raise": canonical_raise}}
