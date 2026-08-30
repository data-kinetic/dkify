"""propensity.py — real propensity-to-need-BL (005, T020-T022).

The old propensity was a linear combo of timing/market/competition — zero independent signal. This
rebuilds it as three CITED components, none of which the other domains carry:
  - need          : cliff urgency (months-to-LOE)                          [loe_source]
  - capability_gap: the company's at-risk-portfolio BREADTH — a broad set of brands to defend/segment
                    means more need for customer-intelligence (cited: the dk universe rollup)
  - service_fit   : fraction of the recommended BL services that are LIVE  [SWOT service-fit]
Blended via manifest weights (config.scoring.propensity_weights). GAP-safe; reproducible.
"""
from __future__ import annotations


_DATA_ROLE = ("data", "digital", "analytic", "insight", "information officer", "informatics")


def _need(m):
    return max(0.0, min(1.0, (36 - m["loe_months"]) / 36.0))


def data_officer(m):
    """006 — is there a named data/digital/analytics officer among the cited proxy executives?
    Absent ⇒ a real (cited) in-house-analytics capability gap. GAP-safe over the snapshot's buyer roles."""
    roles = [b.get("role", "") for b in (m.get("buyers_real") or [])] + \
            [(m.get("buyer_profile") or {}).get("role", "")]
    for r in roles:
        if any(k in (r or "").lower() for k in _DATA_ROLE):
            return True, r
    return False, None


def _capability_gap(m, breadth):
    # broad at-risk portfolio → higher need for segmentation/CI. breadth = #at-risk molecules for
    # the company (the dk universe count, a cited derived metric). Saturates at ~6 brands.
    # 006: blend with the org signal — no named data/digital officer in the cited proxy ⇒ higher gap.
    portfolio = max(0.0, min(1.0, breadth / 6.0))
    present, _ = data_officer(m)
    org = 0.3 if present else 1.0                          # present ⇒ they have capability ⇒ lower gap
    return max(0.0, min(1.0, 0.7 * portfolio + 0.3 * org))


def _service_fit(m):
    from . import stages
    fits = stages.service_fit(m)                          # [(use_case, service, status)] x3
    live = sum(1 for _, _, st in fits if st == "live")
    return live / max(1, len(fits))


def components(m, ctx):
    breadth = (ctx.get("breadth") or {}).get(m["ticker"], 1)
    return {"need": _need(m), "capability_gap": _capability_gap(m, breadth), "service_fit": _service_fit(m)}


def score(m, ctx, maxpts=250):
    """0..maxpts from the manifest-weighted blend of the three cited components."""
    cfg = ctx.get("cfg") or {}
    w = (cfg.get("scoring") or {}).get("propensity_weights") or {"need": 0.30, "capability_gap": 0.40, "service_fit": 0.30}
    c = components(m, ctx)
    val = w.get("need", 0.3) * c["need"] + w.get("capability_gap", 0.4) * c["capability_gap"] + w.get("service_fit", 0.3) * c["service_fit"]
    return int(round(maxpts * val))


def detail(m, ctx):
    """The cited provenance row pieces for the propensity factor."""
    breadth = (ctx.get("breadth") or {}).get(m["ticker"], 1)
    c = components(m, ctx)
    present, who = data_officer(m)
    org = f"data officer: {who}" if present else "no named data/digital officer in proxy"
    return (f"need {c['need']:.2f} · gap {c['capability_gap']:.2f} ({breadth} at-risk brands; {org}) · fit {c['service_fit']:.2f}",
            "dk universe (portfolio breadth) + SEC DEF 14A leadership + SWOT service-fit + loe_source")
