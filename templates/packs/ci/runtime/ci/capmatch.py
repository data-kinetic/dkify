"""capmatch.py — 007 situation detection + the scored capability×lifecycle matching algorithm.  [CITED][EVAL]

For each drug: (1) detect its commercial SITUATION flags from cited data (patent_cliff, biosimilar_threat,
generic_threat, growth, launch, high_competition, declining) and map them to the BL engagement categories
(`engagement_categories.json`); (2) rank the BL capabilities by a transparent, reproducible fit score:

    fit = 0.5·stage_fit + 0.35·situation_fit + 0.15·availability
      stage_fit     = 1.0 if the capability serves the drug's current stage, 0.5 if adjacent (±1), 0.2 else
      situation_fit = max over the drug's situations of (1 if the capability is in that engagement playbook)
      availability  = 1.0 live · 0.5 coming · 0.0 roadmap

Every match carries a cited rationale (the stage and/or situation that drove it) and a reproducible
`[m:capfit_…]`. A situation flag is only asserted with its cited signal. Weights live in config (tunable).
"""
from __future__ import annotations

import re

from . import ci_lib as L

W_STAGE, W_SIT, W_AVAIL = 0.5, 0.35, 0.15
AVAIL = {"live": 1.0, "coming": 0.5, "roadmap": 0.0}
_C = None


def _cat():
    global _C
    if _C is None:
        caps = L.load_capabilities()
        services = {s["id"]: s for s in caps.get("services", [])}
        stages = {s["id"]: s for s in (caps.get("lifecycle", {}) or {}).get("stages", [])}
        # invert the stage→capability map → capability→stages
        cap_stages: dict = {}
        for sid, st in stages.items():
            for cid in st.get("capabilities", []):
                cap_stages.setdefault(cid, set()).add(sid)
        eng = L.read_json(L.PROJECT / ".ci" / "data" / "engagement_categories.json").get("categories", {})
        _C = {"services": services, "stages": stages, "cap_stages": cap_stages, "eng": eng}
    return _C


def situations(m, ctx) -> list:
    """Cited situation flags → engagement categories. GAP-safe (no signal → no flag)."""
    from . import stages as S
    tid = S._tid(m)
    loe = m.get("loe_months")
    fc = (ctx.get("filers") or {}).get(tid) or 0
    traj = (ctx.get("traj") or {}).get(tid)
    stg = (ctx.get("stage") or {}).get(tid)
    biologic = m.get("modality") == "biologic"
    rivals = sum(1 for c in m.get("competitors", []) if (c.get("threat") in ("H", "M")))
    eng = _cat()["eng"]
    out = []

    def add(flag, signal):
        cats = [cid for cid, c in eng.items() if flag in c.get("situation_flags", [])]
        out.append({"flag": flag, "signal": signal, "categories": cats})

    if loe is not None and loe <= 24:
        add("patent_cliff", f"LOE {loe}mo")
    if biologic and (fc >= 1 or (loe is not None and loe <= 36)):
        add("biosimilar_threat", f"biologic · {fc} filers · LOE {loe}mo")
    if fc >= 1 and not biologic:
        add("generic_threat", f"{fc} ANDA filers")
    if traj == "growing":
        add("growth", "revenue growing")
    if stg == 6:
        add("launch", "Stage 6 Launch")
    if rivals >= 4:
        add("high_competition", f"{rivals} active rivals")
    if traj == "declining":
        add("declining", "revenue declining")
    return out


def match(m, ctx) -> dict:
    from . import stages as S
    tid = S._tid(m)
    mid = m["molecule"].replace("/", "_")
    stg = (ctx.get("stage") or {}).get(tid)
    sits = situations(m, ctx)
    sit_caps = set()                                          # capabilities reachable via the drug's situations
    for s in sits:
        for cid in s["categories"]:
            sit_caps |= set(_cat()["eng"][cid].get("capabilities", []))
    C = _cat()
    rows = []
    for cid, svc in C["services"].items():
        serves = C["cap_stages"].get(cid, set())
        if stg is None:
            stage_fit = 0.2
        elif stg in serves:
            stage_fit = 1.0
        elif (stg - 1) in serves or (stg + 1) in serves:
            stage_fit = 0.5
        else:
            stage_fit = 0.2
        situation_fit = 1.0 if cid in sit_caps else 0.0
        availability = AVAIL.get(svc.get("status", "live"), 1.0)
        fit = round(W_STAGE * stage_fit + W_SIT * situation_fit + W_AVAIL * availability, 4)
        why = []
        if stage_fit == 1.0:
            why.append(f"Stage {stg}")
        elif stage_fit == 0.5:
            why.append(f"adjacent to Stage {stg}")
        if situation_fit:
            cat = next((C["eng"][c]["name"] for s in sits for c in s["categories"]
                        if cid in C["eng"][c].get("capabilities", [])), None)
            # carry the situation's CITED signal too (it was computed in situations() then dropped) so the
            # rationale is drug-specific — 'Stage 10 · patent cliff · 15 ANDA filers' not a bare 'Stage 10'.
            sig = next((s.get("signal") for s in sits for c in s["categories"]
                        if cid in C["eng"][c].get("capabilities", [])), None)
            if cat:
                why.append(cat)
            if sig:
                why.append(sig)
        if svc.get("status") != "live":
            why.append(svc["status"])
        # modality-correct the display NAME for a small molecule (a 'Biosimilar Monitoring' service reads
        # wrong on an AED/small-molecule cliff — it faces generics); the capability id stays the stable key.
        _name = svc["name"]
        if m.get("modality") != "biologic":
            _name = re.sub(r"\bbiosimilars?\b", lambda mo: "Generics" if mo.group(0)[0].isupper() and mo.group(0).endswith("s") else ("Generic" if mo.group(0)[0].isupper() else ("generics" if mo.group(0).endswith("s") else "generic")), _name, flags=re.I)
            # a template like 'Biosimilar/Generic Monitoring' becomes 'Generic/Generic …' after the swap — collapse the dupe
            _name = re.sub(r"\b(Generics?)/\1\b", r"\1", _name, flags=re.I)
        rows.append({"capability": cid, "name": _name, "status": svc.get("status", "live"),
                     "fit_score": fit, "stage_fit": stage_fit, "situation_fit": situation_fit,
                     "availability": availability, "rationale": " · ".join(why) or "off-stage",
                     "metric_id": f"capfit_{mid}_{cid}", "buyer_tier": svc.get("buyer_tier", "operational"),
                     "use_case": S.bind_use_case(svc.get("use_case", svc["name"]), m)})
    rows.sort(key=lambda r: (-r["fit_score"], r["capability"]))
    return {"target_id": tid, "molecule": m["molecule"], "ticker": m["ticker"],
            "stage": stg, "situations": sits, "matches": rows, "label": "ATTRIBUTED"}


def _ctx(cfg):
    from . import stages as S
    ao = L.PROJECT / cfg["paths"]["analysis_out"]
    J = lambda f: L.read_json(ao / f) if (ao / f).exists() else {}
    life, rt, th = J("lifecycle.json"), J("revenue_trajectory.json"), J("threats.json")
    return {"stage": {k: v.get("stage") for k, v in life.items()},
            "traj": {k: v.get("trajectory") for k, v in rt.items()},
            "filers": {k: v.get("filer_count") for k, v in th.items()}}


def by_target(cfg) -> dict:
    from . import stages as S
    ctx = _ctx(cfg)
    return {S._tid(m): match(m, ctx) for m in S.load_universe(cfg) if S.geo_allowed(m["hq_country"])}


def stage_capmatch(cfg):
    L.write_json(L.PROJECT / cfg["paths"]["analysis_out"] / "capability_match.json", by_target(cfg))


if __name__ == "__main__":
    import sys
    cfg = L.load_config()
    rows = by_target(cfg)
    keys = [a for a in sys.argv[1:] if not a.startswith("-")] or list(rows)[:4]
    for k in keys:
        r = rows.get(k)
        if not r:
            continue
        print(f"{k} → Stage {r['stage']} · situations: {[s['flag'] for s in r['situations']]}")
        for mt in r["matches"][:5]:
            print(f"  {mt['fit_score']:.2f} {mt['name']:38} [{mt['status']:7}] {mt['rationale']}")
