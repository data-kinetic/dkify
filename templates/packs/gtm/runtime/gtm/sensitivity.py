"""Sensitivity / tornado analysis — how the load-bearing drivers move M24 ARR and the implied valuation.

Diligence-proofing: each driver is perturbed to a plausible down/up value on the LIVE engine (the same
`forecast.compute()` + `valuation.value()` the rest of the harness uses) and the resulting M24 ARR and
implied valuation are recomputed. The Base case is never changed — we mutate the cached config in place,
measure, and restore — so this only probes the neighbourhood of the committed numbers and shows a reader
exactly which assumptions the case rests on, and by how much.

Confidence is attached per driver (the provenance discipline): CONFIRMED (anchored in CRM/cited data),
MODELED (a modeling choice), or ASSUMPTION (a market/pricing input).
"""
from __future__ import annotations

import copy

# `_ctx`, not `config`: this pack's plumbing is the shim over `dk_runtime.PackContext`
# and there is no local `config.py`. These two modules were missed when the rest of the
# pack moved, so `python -m gtm <anything>` died at import — `__main__` imports every
# module up front, so a single stale import takes the whole CLI down, not one command.
from ._ctx import config
from . import forecast, valuation


# ── config path helpers (mutate the lru-cached dict in place, then restore) ───
def _get(cfg, path):
    o = cfg
    for k in path.split("."):
        o = o[k]
    return o


def _set(cfg, path, val):
    o = cfg
    ks = path.split(".")
    for k in ks[:-1]:
        o = o[k]
    o[ks[-1]] = val


def _measure() -> dict:
    f = forecast.compute()
    v = valuation.value()
    return {"m24": f["m24_realistic_arr"], "ntm": v["ntm_arr"], "val": v["implied_valuation"]}


# ── driver registry ──────────────────────────────────────────────────────────
def _drivers(cfg) -> list[dict]:
    """Each driver: a config path (or a custom perturber), a down/up value, and a confidence tag.
    Down/up are derived from the current Base value so the analysis tracks config, not hard-codes."""
    fde = cfg["forecast"]["motions"]["fde"]
    fde.setdefault("land_probability", 1.0)
    # Effective base depth = whatever the engine actually used (the universe median when grounded, else
    # the config `molecules_per_account_m24`), so the ±1 perturbation centres on the real Base value.
    depth = forecast.compute()["fde_molecules_per_account_m24"]
    keyacc = _get(cfg, "forecast.motions.fde.key_accounts_m24")
    partners = _get(cfg, "forecast.motions.partner.partners_m24")
    # The partner motion converts at `ramp_win_rate` when set, else the blended win_rate — perturb
    # whichever actually drives the ramp so the row isn't inert.
    win_path = ("forecast.motions.partner.ramp_win_rate"
                if "ramp_win_rate" in cfg["forecast"]["motions"]["partner"] else "forecast.win_rate")
    win = _get(cfg, win_path)
    mult = _get(cfg, "assumptions.ntm_multiple")

    def _price_scale(factor):
        for u in cfg["pricing"]["use_cases"]:
            for k in ("tier1_arr", "tier2_arr"):
                if k in u:
                    u[k] = round(u[k] * factor)

    return [
        {"key": "depth", "label": "Expansion depth (use-cases/account)",
         # Set BOTH keys: `molecules_per_account_m24` is the lever the bare engine reads, while
         # `modeled_molecules_per_account` is the cap `ci.drivers()` applies when the motion is grounded
         # in a live universe (which overwrites `_m24`). Perturbing both makes the row effective whether
         # or not a target universe is loaded.
         "path": ["forecast.motions.fde.molecules_per_account_m24",
                  "forecast.motions.fde.modeled_molecules_per_account"],
         "down": depth - 1, "up": depth + 1, "down_disp": f"{depth - 1}", "up_disp": f"{depth + 1}",
         "confidence": "MODELED", "note": "portfolio-avg adoption, capped by each account's real runway"},
        {"key": "key_accounts", "label": "Key accounts landed (M24)",
         "path": "forecast.motions.fde.key_accounts_m24",
         "down": keyacc - 3, "up": keyacc + 3, "down_disp": f"{keyacc - 3}", "up_disp": f"{keyacc + 3}",
         "confidence": "MODELED", "note": "±1 key-account pod; bounded by the addressable universe"},
        {"key": "partners", "label": "Active partners (M24)",
         "path": "forecast.motions.partner.partners_m24",
         "down": partners - 4, "up": partners + 4, "down_disp": f"{partners - 4}", "up_disp": f"{partners + 4}",
         "confidence": "MODELED", "note": "proven channel; ramp from the current base"},
        {"key": "land_prob", "label": "Key-account land probability",
         "path": "forecast.motions.fde.land_probability",
         "down": 0.85, "up": 1.0, "down_disp": "85%", "up_disp": "100%",
         "confidence": "ASSUMPTION", "note": "haircut on modeled unit×use-case landings (downside only)"},
        {"key": "win_rate", "label": "Partner conversion rate",
         "path": win_path,
         "down": round(win - 0.05, 4), "up": round(win + 0.05, 4),
         "down_disp": f"{(win-0.05)*100:.0f}%", "up_disp": f"{(win+0.05)*100:.0f}%",
         "confidence": "ASSUMPTION", "note": "partner-sourced conversion ±5pts"},
        {"key": "multiple", "label": "NTM entry multiple (valuation only)",
         "path": "assumptions.ntm_multiple",
         "down": mult - 2, "up": mult + 5, "down_disp": f"{mult-2}×", "up_disp": f"{mult+5}× (band median)",
         "confidence": "ASSUMPTION", "note": "vertical-AI Series A comp band"},
        {"key": "pricing", "label": "Use-case pricing (all tiers)",
         "custom": _price_scale, "down": 0.90, "up": 1.10, "down_disp": "−10%", "up_disp": "+10%",
         "confidence": "ASSUMPTION", "note": "go-forward pricing matrix ±10%"},
    ]


def compute() -> dict:
    cfg = config()
    base = _measure()
    rows = []
    for spec in _drivers(cfg):
        if "custom" in spec:                      # pricing: snapshot + restore the use-case list
            saved = copy.deepcopy(cfg["pricing"]["use_cases"])
            try:
                spec["custom"](spec["down"]); down = _measure()
                cfg["pricing"]["use_cases"] = copy.deepcopy(saved)
                spec["custom"](spec["up"]); up = _measure()
            finally:                               # never leave the cached config mutated
                cfg["pricing"]["use_cases"] = saved
        else:
            paths = spec["path"] if isinstance(spec["path"], list) else [spec["path"]]
            olds = {p: _get(cfg, p) for p in paths}
            try:
                for p in paths:
                    _set(cfg, p, spec["down"])
                down = _measure()
                for p in paths:
                    _set(cfg, p, spec["up"])
                up = _measure()
            finally:
                for p, v in olds.items():
                    _set(cfg, p, v)
        rows.append({
            "key": spec["key"], "label": spec["label"], "confidence": spec["confidence"], "note": spec["note"],
            "down_disp": spec["down_disp"], "up_disp": spec["up_disp"],
            "m24_down": down["m24"], "m24_up": up["m24"],
            "val_down": down["val"], "val_up": up["val"],
            "m24_swing": abs(up["m24"] - down["m24"]),
        })
    rows.sort(key=lambda r: r["m24_swing"], reverse=True)
    after = _measure()
    return {"base": base, "rows": rows, "restored_ok": after == base}
