"""Use of funds — the canonical raise allocated across categories, tied to the growth plan.

Prefers an explicit, bottoms-up `use_of_funds.allocations` list (category → amount, e.g. adopted from
`/gtm.allocate`) that sums to the raise. Falls back to a top-down bridge/seed split applied to the round
categories + named hires when no explicit allocations are configured.
"""
from __future__ import annotations

from ._ctx import config

# Legacy fallback: map the 3-way bridge split onto the round categories.
_BRIDGE_TO_CATEGORY = {
    "tier1_growth": "sales_acceleration",
    "tier2_growth": "partner_ecosystem",
    "shared_platform": "engineering_platform",
}


def _from_bridge(uf: dict, total: int) -> list[dict]:
    split = uf.get("legacy_bridge_split", uf.get("bridge_split", {}))
    alloc, allocated = [], 0
    for bridge_key, pct in split.items():
        amt = round(total * pct)
        allocated += amt
        alloc.append({"category": _BRIDGE_TO_CATEGORY.get(bridge_key, bridge_key), "pct": pct,
                      "amount_usd": amt, "basis": f"bridge split {bridge_key}"})
    remainder = total - allocated
    for cat, share in (("geographic_expansion", 0.4), ("key_hires", 0.4), ("runway_gna", 0.2)):
        amt = round(remainder * share)
        alloc.append({"category": cat, "pct": round(amt / total, 3) if total else 0,
                      "amount_usd": amt, "basis": "remainder allocation"})
    return alloc


def build() -> dict:
    cfg = config()
    uf = cfg["use_of_funds"]
    raise_ = cfg["raise"]["canonical"]
    total = raise_["amount_usd"]

    explicit = uf.get("allocations")
    if explicit:
        alloc = [{"category": a["category"], "amount_usd": a["amount_usd"],
                  "pct": (a["amount_usd"] / total if total else 0), "basis": a.get("basis", "")}
                 for a in explicit]
    else:
        alloc = _from_bridge(uf, total)

    return {
        "raise_amount_usd": total,
        "entity": raise_["entity"],
        "dilution_pct": raise_["dilution_pct"],
        "allocations": alloc,
        "hires": uf.get("hires", []),
        "total_allocated": sum(a["amount_usd"] for a in alloc),
    }
