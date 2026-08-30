"""lineage.py — 006 data-lineage layer (C9).  [CITED]

The product's whole credibility is "every number is traceable." This assembles, per target, a lineage
record for every number the drug page displays — each carrying EITHER a source citation (raw fact) OR a
reproducible-metric id (derived value), plus its provenance label. A GAP field displays "GAP" (with its
unlock), not a number, so it needs no citation. The `check_lineage` gate fails on any non-GAP number
that has neither, or a modelled (erosion) value labelled CONFIRMED. lineage.py runs last; it reads the
targets read-model + every capability artifact.
"""
from __future__ import annotations

from . import ci_lib as L


def _LR(source_id, evidence, label, unlock=None):
    r = L.lineage_record(source_id=source_id, evidence=evidence, label=label)
    if unlock:
        r["unlock"] = unlock
    return r


def build(cfg) -> dict:
    ao = L.PROJECT / cfg["paths"]["analysis_out"]
    J = lambda f: L.read_json(ao / f) if (ao / f).exists() else {}
    targets = J("targets.json")
    excl = {r["target_id"]: r for r in L.read_jsonl(ao / "exclusivity.jsonl")} if (ao / "exclusivity.jsonl").exists() else {}
    threats, erosion = J("threats.json"), J("erosion.json")
    rev, company, franchise, replace, triggers = (J("revenue_trajectory.json"), J("company.json"),
                                                  J("franchise.json"), J("replace.json"), J("triggers.json"))
    out = {}
    for t in targets:
        tid = t["target_id"]
        mid = t["molecule"].replace("/", "_")
        rec = {
            "composite": _LR("scoring domains (timing+market+competition+propensity)",
                             f"[m:composite_{mid}]", "ATTRIBUTED"),
        }
        for d in ("timing", "market", "competition", "propensity"):
            rec[f"subscore_{d}"] = _LR("scoring domain", f"[m:{d}_{mid}]", "ATTRIBUTED")
        # revenue at risk (anchor)
        if t.get("market_usd_m"):
            rec["market_usd_m"] = _LR(f"{t['ticker']} 10-K", f"[cit:rev_{mid}]", "CONFIRMED")
        else:
            rec["market_usd_m"] = _LR("revenue not extracted", "", "GAP",
                                      unlock="10-K product-revenue MD&A table parse")
        # effective LOE
        e = excl.get(tid)
        if e:
            rec["effective_loe"] = _LR(e["basis"][0]["source"], f"[m:effective_loe_{mid}]", "CONFIRMED")
            if e.get("eu_effective_loe"):
                rec["eu_effective_loe"] = _LR("EPO OPS", f"[m:effective_loe_{mid}]", "CONFIRMED")
        # threats
        th = threats.get(tid)
        if th:
            rec["filer_count"] = (_LR(th["source"], f"[m:filer_count_{mid}]", "CONFIRMED")
                                  if th["filer_count"] else _LR(th["source"], "", "GAP",
                                  unlock=th.get("paragraph_iv_unlock")))
        # erosion — MUST be ESTIMATED (never CONFIRMED)
        er = erosion.get(tid)
        if er:
            if er.get("label") == "ESTIMATED":
                rec["erosion_y1"] = _LR(er["benchmark"]["ref"], f"[m:erosion_{mid}]", "ESTIMATED")
            else:
                rec["erosion_y1"] = _LR("no filer/anchor signal", "", "GAP", unlock=er.get("unlock"))
        # trajectory + concentration
        rt = rev.get(tid)
        if rt:
            rec["yoy_growth"] = (_LR(f"{rt['source']} — {rt.get('anchor_quote') or ''}".strip(" —"),
                                     f"[cit:rev_{mid}]", "CONFIRMED")
                                 if rt.get("yoy_growth") is not None
                                 else _LR("single year only", "", "GAP", unlock="multi-year MD&A table"))
            rec["concentration_pct"] = (_LR("company.json total revenue", f"[m:concentration_{mid}]", "CONFIRMED")
                                        if rt.get("concentration_pct") is not None
                                        else _LR("no total revenue", "", "GAP", unlock=rt.get("concentration_unlock")))
        # company financials
        co = company.get(t["ticker"])
        if co:
            if co.get("total_company_revenue_musd"):
                rec["total_company_revenue_musd"] = _LR(co["source"], "[cit:co_total_rev]", "CONFIRMED")
                rec["rd_intensity"] = _LR(co["source"], "[cit:co_rd]", "CONFIRMED")
                rec["cliff_share_pct"] = _LR(co["source"], f"[m:cliff_share_{t['ticker'].lower()}]", "CONFIRMED")
            else:
                rec["total_company_revenue_musd"] = _LR("not extracted", "", "GAP",
                                                        unlock="10-K income statement")
        # franchise
        fr = franchise.get(tid)
        if fr:
            rec["prescriber_type"] = (_LR(fr["prescriber_basis"], "rule-table", "ATTRIBUTED")
                                      if fr["prescriber_type"] != "GAP"
                                      else _LR("no class/TA match", "", "GAP"))
            rec["drug_age_years"] = (_LR(fr.get("approval_source") or "openFDA Drugs@FDA", "drugsfda", "CONFIRMED")
                                     if fr.get("drug_age_years") is not None
                                     else _LR("not fetched", "", "GAP", unlock=fr.get("indications_unlock")))
        # replace
        rp = replace.get(tid)
        if rp:
            rec["has_replacement"] = (_LR(rp["source"], "ct.gov", "CONFIRMED") if rp["has_replacement"]
                                      else _LR(rp["source"], "", "GAP", unlock=rp.get("unlock")))
        # triggers (events, cited by accession)
        tg = triggers.get(tid) or []
        if tg:
            rec["triggers"] = _LR(tg[0]["source"], "8-K accession", "CONFIRMED")
        # 007 — lifecycle stage + capability fit + BL-fit (reproducible metrics / ATTRIBUTED canon)
        lc = J("lifecycle.json").get(tid) if (ao / "lifecycle.json").exists() else None
        if lc:
            rec["lifecycle_stage"] = _LR(f"BL canon — {lc.get('basis', '')}", f"[m:lifecycle_stage_{mid}]", "ATTRIBUTED")
        cmj = J("capability_match.json").get(tid) if (ao / "capability_match.json").exists() else None
        if cmj and cmj.get("matches"):
            rec["capability_fit"] = _LR("stage × situation × availability", f"[m:capfit_{mid}]", "ATTRIBUTED")
        bf = J("bl_fit.json").get(t["ticker"]) if (ao / "bl_fit.json").exists() else None
        if bf:
            rec["bl_fit"] = _LR("BL 10-dimension scoring model", f"[m:bl_fit_{t['ticker'].lower()}]", "ATTRIBUTED")
        out[tid] = rec
    return out


def stage_lineage(cfg):
    L.write_json(L.PROJECT / cfg["paths"]["analysis_out"] / "lineage.json", build(cfg))


if __name__ == "__main__":
    cfg = L.load_config()
    lin = build(cfg)
    tid = next(iter(lin))
    print(f"  {tid}: {len(lin[tid])} fields tracked")
    for k, v in list(lin[tid].items())[:8]:
        print(f"    {k:26} [{v['label']:9}] {v['evidence'] or v.get('unlock') or ''}")
