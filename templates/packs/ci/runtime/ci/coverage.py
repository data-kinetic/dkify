"""coverage.py — 007 capability coverage map + future-capability roadmap.  [CITED]

Over the FULL BL capability catalog (capabilities.yaml — live + coming + roadmap) and the 12-stage
lifecycle map, compute for each stage: how many LIVE capabilities cover it, which mapped capabilities are
still gaps (status≠live), and how many universe drugs sit in that stage. The roadmap = the gap
capabilities ranked by the count of at-risk drugs in the stages they would serve — both the customer
"full-lifecycle coverage" story AND BL's internal build priority. Data-generated, not prose.
"""
from __future__ import annotations
from collections import Counter

from . import ci_lib as L


def build(cfg) -> dict:
    caps = L.load_capabilities()
    services = {s["id"]: s for s in caps.get("services", [])}
    stages = (caps.get("lifecycle", {}) or {}).get("stages", [])
    ao = L.PROJECT / cfg["paths"]["analysis_out"]
    life = L.read_json(ao / "lifecycle.json") if (ao / "lifecycle.json").exists() else {}
    drugs_at = Counter(v.get("stage") for v in life.values())

    stage_rows, gap_stage_drugs = [], {}
    for st in stages:
        sid = st["id"]
        mapped = st.get("capabilities", [])
        live = [c for c in mapped if services.get(c, {}).get("status") == "live"]
        gaps = [c for c in mapped if services.get(c, {}).get("status") != "live"]
        dc = drugs_at.get(sid, 0)
        for g in gaps:
            gap_stage_drugs.setdefault(g, 0)
            gap_stage_drugs[g] += dc
        stage_rows.append({
            "stage": sid, "name": st.get("name"), "position": st.get("position"),
            "live_count": len(live), "capabilities_live": [services[c]["name"] for c in live],
            "gaps": [{"id": c, "name": services.get(c, {}).get("name", c),
                      "status": services.get(c, {}).get("status", "?")} for c in gaps],
            "drug_count": dc,
        })

    # roadmap: every non-live capability, the stages it covers + drugs sitting in those stages
    roadmap = []
    for cid, svc in services.items():
        if svc.get("status") == "live":
            continue
        covers = [st["id"] for st in stages if cid in st.get("capabilities", [])]
        roadmap.append({
            "capability": cid, "name": svc["name"], "status": svc.get("status"),
            "covers_stages": covers, "use_case": svc.get("use_case", ""),
            "drugs_in_gap": gap_stage_drugs.get(cid, 0),
        })
    roadmap.sort(key=lambda r: (-r["drugs_in_gap"], r["name"]))
    for i, r in enumerate(roadmap, 1):
        r["priority"] = i

    return {
        "stages": stage_rows, "roadmap": roadmap,
        "summary": {
            "stages_fully_live": sum(1 for s in stage_rows if not s["gaps"]),
            "stages_with_gaps": sum(1 for s in stage_rows if s["gaps"]),
            "live_capabilities": sum(1 for s in services.values() if s.get("status") == "live"),
            "roadmap_capabilities": len(roadmap),
        },
        "label": "ATTRIBUTED", "source": "capabilities.yaml catalog × lifecycle.json drug stages",
    }


def matrix(cfg) -> dict:
    """The capability × 12-stage catalog for the matrix viz (capabilities, statuses, stage map)."""
    caps = L.load_capabilities()
    services = caps.get("services", [])
    stages = (caps.get("lifecycle", {}) or {}).get("stages", [])
    cap_stages: dict = {}
    for st in stages:
        for cid in st.get("capabilities", []):
            cap_stages.setdefault(cid, []).append(st["id"])
    return {
        "stages": [{"id": s["id"], "name": s["name"], "position": s.get("position", "")} for s in stages],
        "capabilities": [{"id": s["id"], "name": s["name"], "status": s.get("status", "live"),
                          "stages": sorted(cap_stages.get(s["id"], []))} for s in services],
    }


def stage_coverage(cfg):
    ao = L.PROJECT / cfg["paths"]["analysis_out"]
    L.write_json(ao / "coverage.json", build(cfg))
    L.write_json(ao / "matrix.json", matrix(cfg))            # the catalog matrix for the /matrix endpoint


if __name__ == "__main__":
    cfg = L.load_config()
    cov = build(cfg)
    print("STAGE COVERAGE:")
    for s in cov["stages"]:
        gap = ", ".join(g["name"] for g in s["gaps"]) or "—"
        print(f"  S{s['stage']:<2} {s['name']:18} live={s['live_count']} drugs={s['drug_count']:<3} gaps: {gap[:60]}")
    print("\nFUTURE-CAPABILITY ROADMAP (ranked by at-risk drugs in the gap):")
    for r in cov["roadmap"][:10]:
        print(f"  #{r['priority']} {r['name']:38} [{r['status']:7}] stages {r['covers_stages']} · {r['drugs_in_gap']} drugs")
