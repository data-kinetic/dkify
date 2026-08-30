"""Growth scenarios — Conservative / Base / Aggressive, RE-BASED bottoms-up.

Each scenario is the same two-motion forecast engine (`forecast.compute`) run with growth levers funded
by the raise (e.g. key-account headcount, expansion depth, partner ramp). `total_arr` and the quarterly
ramp are computed by the engine — never hardcoded — and key-account expansion is bounded by the target
universe's addressable count. Driver sets live in `config.yaml: scenarios.list[*].drivers`.
"""
from __future__ import annotations

from . import forecast
from ._ctx import config


def _segments(s: dict) -> list[dict]:
    """Motion-level build (base / partner / key-account) — the segment table model.py reads."""
    split = s["split"]
    logos = s["partner_logos"] or 0
    accts = s["key_accounts"] or 0
    return [
        {"segment": "Confirmed base", "customers": "", "avg_arr": "", "arr": split["base"]},
        {"segment": "Partner-led (Tier-2)", "customers": logos,
         "avg_arr": round(split["partner"] / logos) if logos else 0, "arr": split["partner"]},
        {"segment": "Key accounts (Tier-1)", "customers": accts,
         "avg_arr": round(split["fde"] / accts) if accts else 0, "arr": split["fde"]},
    ]


def build() -> list[dict]:
    gm = config()["scenarios"]["blended_gross_margin"]
    rows = []
    for s in forecast.scenarios():
        rows.append({
            "id": s["id"], "label": s["label"], "recommended": s["recommended"],
            "confidence": s["confidence"], "risk": s["risk"],
            "total_arr": s["total_arr"], "customers": s["customers"],
            "gross_profit": s["gross_profit"], "gross_margin": gm,
            "ramp": s["ramp"], "segments": _segments(s),
            # raise-funded expansion levers (the re-basing story)
            "fde_headcount": s["fde_headcount"], "key_accounts": s["key_accounts"],
            "molecules_per_account": s["molecules_per_account"], "partners": s["partners"],
            "partner_logos": s["partner_logos"],
            "addressable_accounts": s["addressable_accounts"], "split": s["split"],
        })
    return rows


def get(scenario_id: str) -> dict:
    for s in build():
        if s["id"] == scenario_id:
            return s
    raise SystemExit(f"unknown scenario: {scenario_id}")
