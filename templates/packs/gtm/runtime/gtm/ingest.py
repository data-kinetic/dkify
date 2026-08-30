"""Ingest a CRM deals dump into the snapshot the model reads.

Tuned for HubSpot but adaptable to any CRM with a deals/opportunities export. Accepts either:
  - JSONL (one record per line: {"id","properties":{...},...}); or
  - a JSON dict with a "results" array (the HubSpot MCP `search_crm_objects` shape).

Open/won logic uses the robust `hs_is_closed` / `hs_is_closed_won` booleans; stage/pipeline labels come
from `config.yaml: sources.hubspot.{stage_labels,pipeline_labels}`. Adapt the property names for a
non-HubSpot CRM.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from collections import defaultdict

from ._ctx import config, data_dir


def _records(path: str) -> list[dict]:
    raw = open(path).read().strip()
    if not raw:
        return []
    try:
        d = json.loads(raw)
        if isinstance(d, dict) and "results" in d:
            return d["results"]
        if isinstance(d, list):
            return d
        if isinstance(d, dict):
            return [d]
    except json.JSONDecodeError:
        pass
    # JSONL
    return [json.loads(line) for line in raw.splitlines() if line.strip()]


def _truthy(v) -> bool:
    return str(v).lower() == "true"


def _account(name: str) -> str:
    import re
    if not name:
        return "?"
    return re.split(r"\s*[-–:|]\s*", name)[0].strip()[:40]


def _is_partner(account: str, partner_terms: list[str]) -> bool:
    a = (account or "").lower()
    return any(t.lower() in a for t in partner_terms)


def ingest(path: str) -> dict:
    cfg = config()
    hs = cfg.get("sources", {}).get("hubspot", {})
    stage_labels = {str(k): v for k, v in (hs.get("stage_labels") or {}).items()}
    pipe_labels = {str(k): v for k, v in (hs.get("pipeline_labels") or {}).items()}
    partner_terms = cfg.get("forecast", {}).get("partner_accounts", [])
    today = dt.date.today()
    cutoff = (today - dt.timedelta(days=365)).isoformat()

    deals, by_stage, by_quarter = [], defaultdict(lambda: [0, 0.0]), defaultdict(int)
    open_usd = won_ttm = won_all = 0.0
    won_vals = []
    won_n = lost_n = open_n = 0
    motion = defaultdict(lambda: [0, 0.0])  # partner/direct -> [won_count, won_usd]

    for r in _records(path):
        p = r.get("properties", {}) or {}
        amt = float(p.get("amount") or 0)
        closed = _truthy(p.get("hs_is_closed"))
        won = _truthy(p.get("hs_is_closed_won"))
        cd = (p.get("closedate") or "")[:10]
        crd = (p.get("createdate") or "")[:7]
        acct = _account(p.get("dealname"))
        mtype = "partner" if _is_partner(acct, partner_terms) else "direct"
        try:
            prob = float(p.get("hs_deal_stage_probability")) if p.get("hs_deal_stage_probability") else None
        except (TypeError, ValueError):
            prob = None
        deals.append({"id": r.get("id") or p.get("hs_object_id"), "name": p.get("dealname"),
                      "account": acct, "motion": mtype,
                      "stage": stage_labels.get(str(p.get("dealstage")), p.get("dealstage")),
                      "stage_probability": prob, "amount": amt, "close_date": cd, "create_month": crd,
                      "dealtype": p.get("dealtype"),
                      "pipeline": pipe_labels.get(str(p.get("pipeline")), p.get("pipeline")),
                      "is_closed_won": won})
        by_stage[deals[-1]["stage"]][0] += 1
        by_stage[deals[-1]["stage"]][1] += amt
        if crd:
            y, m = crd.split("-")
            by_quarter[f"{y}Q{(int(m)-1)//3+1}"] += 1
        if not closed:
            open_n += 1
            open_usd += amt
        elif won:
            won_n += 1
            won_all += amt
            won_vals.append(amt)
            motion[mtype][0] += 1
            motion[mtype][1] += amt
            if cd >= cutoff:
                won_ttm += amt
        else:
            lost_n += 1

    win_rate = won_n / (won_n + lost_n) if (won_n + lost_n) else None
    won_vals.sort()
    summary = {
        "deal_count": len(deals), "won": won_n, "lost": lost_n, "open": open_n,
        "win_rate": round(win_rate, 3) if win_rate else None,
        "open_pipeline_usd": round(open_usd), "weighted_pipeline_usd": None,
        "won_ttm_usd": round(won_ttm), "won_all_usd": round(won_all),
        "avg_won_usd": round(won_all / won_n) if won_n else 0,
        "median_won_usd": round(won_vals[len(won_vals)//2]) if won_vals else 0,
        "velocity_by_quarter": dict(sorted(by_quarter.items())),
        "motion_won": {k: {"count": v[0], "usd": round(v[1])} for k, v in motion.items()},
    }
    snap = {"as_of": today.isoformat(), "portal": f"CRM {hs.get('portal_id','')}",
            "deals": deals, "companies": [], "summary": summary}
    out = data_dir() / f"hubspot-{today.isoformat()}.json"
    json.dump(snap, open(out, "w"), indent=2)
    return {"path": str(out), "deals": len(deals), "open": round(open_usd), "won_ttm": round(won_ttm),
            "win_rate": summary["win_rate"], "avg_won": summary["avg_won_usd"],
            "motion_won": summary["motion_won"]}


def main(argv=None):
    if not argv:
        print("usage: python -m gtm ingest <crm-dump.jsonl|.json>")
        return 2
    res = ingest(argv[0])
    print(f"  Ingested {res['deals']} deals → {res['path']}")
    print(f"  open ${res['open']:,.0f} · won-ttm ${res['won_ttm']:,.0f}")
    return 0
