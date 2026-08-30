"""lifecycle.py — 007 drug-lifecycle stage detection + stage-appropriate capability pitch.  [CITED]

BL canon: every molecule sits in one of 12 lifecycle stages (0-11), DERIVED from regulatory milestones
(FDA approval date + patent/SPC expiry) plus commercial signals (revenue trajectory, generic/biosimilar
filings) — never user-entered, always confidence-scored. The stage gates WHICH BL capabilities to pitch
(canon: capability.applicableStages). This turns the product from "cliff-defense only" into stage-
appropriate targeting across the whole portfolio: a Growth-stage drug gets LCM/CI; a Harvest-stage drug
gets loyalty segmentation; etc.

Our universe (marketed drugs across the LOE window) spans stages 6-11. The mapping lives in
capabilities.yaml `lifecycle:` — add/retune a stage→capability rule there, no code change.
"""
from __future__ import annotations

import re

from . import ci_lib as L


def detect(loe_months, drug_age_years, trajectory, filer_count):
    """Return (stage_id, basis_str, confidence). Marketed drugs → stages 6-11, derived from milestones."""
    have = sum(x is not None for x in (drug_age_years, trajectory, filer_count))
    conf = round(min(0.95, 0.5 + 0.15 * have), 2)            # more cited signals → higher confidence
    fc = filer_count or 0
    bits = [f"LOE {loe_months}mo"]
    if drug_age_years is not None:
        bits.append(f"{drug_age_years}y on market")
    if trajectory and trajectory != "GAP":
        bits.append(trajectory)
    if fc:
        bits.append(f"{fc} generic filers")
    basis = " · ".join(bits)
    # ordered, dominant-signal classification
    if loe_months is None:
        return 8, basis + " (LOE GAP)", 0.3
    if loe_months <= 0:
        return 11, basis, conf                               # LoE & Beyond — exclusivity expired
    if loe_months <= 18 and fc >= 1:
        return 10, basis, conf                               # Harvest — cliff imminent, generics filed
    if loe_months <= 42 or (loe_months <= 60 and fc >= 1):
        return 9, basis, conf                                # Defend & Extend — pre-LOE defense window
    # LOE still years out → the drug's commercial maturity decides Launch / Growth / Peak
    if drug_age_years is not None and drug_age_years <= 2:
        return 6, basis, conf                                # Launch — recently approved
    if trajectory == "growing" and (drug_age_years is None or drug_age_years <= 10):
        return 7, basis, conf                                # Growth — still expanding, LOE far out
    return 8, basis, conf                                    # Peak Performance — mature, LOE far out


_ANALYSIS = None


def _analysis():
    """007 — per-stage analysis (dynamics/ceremonies/decisions/ai_value), ATTRIBUTED to the BL canon."""
    global _ANALYSIS
    if _ANALYSIS is None:
        p = L.PROJECT / ".ci" / "data" / "lifecycle_analysis.json"
        d = L.read_json(p) if p.exists() else {}
        _ANALYSIS = (d.get("stages", {}), d.get("source", "BL lifecycle canon"))
    return _ANALYSIS


def _cfg_lifecycle():
    caps = L.load_capabilities()
    stages = {s["id"]: s for s in (caps.get("lifecycle", {}) or {}).get("stages", [])}
    svc = {s["id"]: s for s in caps.get("services", [])}
    return stages, svc


def _drug_analysis(an, m, loe, fc, traj):
    """Bind THIS drug's cited signals into the stage-keyed canned analysis so two drugs at the same stage
    no longer read byte-identical. Leads the dynamics AND the decisions panel with a drug-specific, cited
    line carrying the erosion STAKE ($-at-risk, year-1 retention) + the named in-house successor; keeps the
    canon below. (Audit: decisions/ceremonies/ai_value previously read as pure archetype boilerplate.)"""
    if not an or not isinstance(an, dict):
        return an
    from . import stages as S
    brand = m.get("brand")
    bio = "biosimilar" if m.get("modality") == "biologic" else "generic"
    conc = (traj or {}).get("concentration_pct") if isinstance(traj, dict) else None
    threat = f"{fc} {bio} filer(s)" if fc else f"{bio} entry"
    cliff = f"{loe}mo to LOE" if isinstance(loe, (int, float)) else "at LOE"
    er = S._an("erosion.json").get(S._tid(m)) or {}
    anchor, ry = er.get("anchor_musd"), (er.get("retained_by_year") or [])
    stake = f" · ${S._fmt_musd(anchor)}M at risk, ~{ry[0] * 100:.0f}% retained yr1" if (anchor and ry) else ""
    succ = S._lead_successor(m)
    bridge = f" · successor bridge {S._succ_label(succ)}" if succ else ""
    base = f"${S._fmt_musd(anchor)}M " if anchor else ""
    lead = f"{brand}: {threat}, {cliff}" + (f" · {conc * 100:.0f}% of company revenue" if conc else "") + stake + bridge
    # Modality-correct the canned canon: a small-molecule PILL faces GENERICS (ANDAs / Orange Book), a
    # biologic faces BIOSIMILARS (Purple Book / BPCIA). The shared canon says 'biosimilar' generically —
    # never let 'War-gaming biosimilar entry' sit on an apixaban (small-molecule) panel (audit finding).
    is_bio = m.get("modality") == "biologic"

    def _mod(s):
        if not isinstance(s, str):
            return s
        if is_bio:
            return re.sub(r"(?<![/\w])generics?\b", lambda mo: "biosimilars" if mo.group(0).endswith("s") else "biosimilar", s, flags=re.I)
        return re.sub(r"\bbiosimilars?\b", lambda mo: "generics" if mo.group(0).endswith("s") else "generic", s, flags=re.I)

    out = {k: ([_mod(x) for x in v] if isinstance(v, list) else _mod(v)) for k, v in an.items()}
    if isinstance(out.get("dynamics"), list):
        out["dynamics"] = [lead] + out["dynamics"]
    if isinstance(out.get("decisions"), list):
        dlead = (f"{brand}: hold the {base}base — migrate to {S._succ_label(succ)} before the {cliff}"
                 if succ else f"{brand}: defend the {base}base down the {cliff} slope vs {threat}")
        out["decisions"] = [dlead] + out["decisions"]
    out["ai_value"] = f"For {brand} ({threat}, {cliff}{stake}): {_mod(an.get('ai_value', ''))}"
    return out


def stage_record(m, ctx) -> dict:
    from . import stages as S
    tid = S._tid(m)
    loe = m.get("loe_months")
    age = (ctx.get("age") or {}).get(tid)
    traj = (ctx.get("traj") or {}).get(tid)
    fc = (ctx.get("filers") or {}).get(tid)
    if m.get("segment") == "retention":                       # biosimilars already on market → post-LOE
        n = m.get("biosimilars_on_market")
        sid, basis, conf = 11, f"retention segment — {n} biosimilar(s) on market (BPCIA exclusivity lapsed)", 0.9
    else:
        sid, basis, conf = detect(loe, age, traj, fc)
    lstages, svc = _cfg_lifecycle()
    st = lstages.get(sid, {})
    caps = []
    for cid in st.get("capabilities", []):
        s = svc.get(cid)
        if s:
            caps.append({"id": cid, "name": s["name"], "status": s.get("status", "live"),
                         "use_case": S.bind_use_case(s.get("use_case", s["name"]), m), "buyer_tier": s.get("buyer_tier", "operational")})
    adict, asrc = _analysis()
    an = adict.get(str(sid))
    # The canned per-stage analysis is keyed ONLY by stage_id (≈5 distinct narratives across 430 drugs, so
    # $20B adalimumab and a rare-disease drug at the same stage read byte-identical). Bind THIS drug's cited
    # signals into each panel so the lifecycle read names this molecule's situation, not the stage template.
    analysis = ({**_drug_analysis(an, m, loe, fc, traj), "source": f"{asrc} Stage {sid}"} if an else None)
    return {
        "target_id": tid, "molecule": m["molecule"], "ticker": m["ticker"],
        "stage": sid, "stage_name": st.get("name", "—"), "position": st.get("position", ""),
        "confidence": conf, "basis": basis, "label": "ATTRIBUTED",
        "capabilities": caps, "analysis": analysis,
    }


def _ctx(cfg):
    """Pull the cited signals the stage derives from, keyed by target_id (GAP-safe)."""
    ao = L.PROJECT / cfg["paths"]["analysis_out"]
    J = lambda f: L.read_json(ao / f) if (ao / f).exists() else {}
    fr, rt, th = J("franchise.json"), J("revenue_trajectory.json"), J("threats.json")
    return {
        "age": {k: v.get("drug_age_years") for k, v in fr.items()},
        "traj": {k: v.get("trajectory") for k, v in rt.items()},
        "filers": {k: v.get("filer_count") for k, v in th.items()},
    }


def by_target(cfg) -> dict:
    from . import stages as S
    ctx = _ctx(cfg)
    return {S._tid(m): stage_record(m, ctx) for m in S.load_universe(cfg) if S.geo_allowed(m["hq_country"])}


def stage_lifecycle(cfg):
    L.write_json(L.PROJECT / cfg["paths"]["analysis_out"] / "lifecycle.json", by_target(cfg))


if __name__ == "__main__":
    cfg = L.load_config()
    from collections import Counter
    rows = by_target(cfg)
    dist = Counter((r["stage"], r["stage_name"]) for r in rows.values())
    print("stage distribution:")
    for (sid, name), n in sorted(dist.items()):
        print(f"  {sid:2} {name:18} {n:3}")
    for r in list(rows.values())[:5]:
        print(f"  {r['target_id']:24} → S{r['stage']} {r['stage_name']:16} ({r['basis']}) "
              f"→ pitch: {', '.join(c['name'] for c in r['capabilities'][:3])}")
