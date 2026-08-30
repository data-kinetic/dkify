"""reimburse.py — market-access / HTA reimbursement signal per drug, via the cowork runner.

The FIRST enrichment born on `bin/cowork.py` (D017): it carries NO hand-rolled `claude -p` — the judgment
lives in `.ci/agents/reimbursement-researcher.md`. Fills the ex-US "payers" gap (NICE/G-BA/HAS/ICER/PBAC/
CADTH) the US-CMS proxy can't, cited-or-GAP. Writes `.ci/run/enrichment/reimbursement.json` keyed by
target_id, consumed at the analysis layer (`stages._inject_reimbursement`).

  CI_LIVE_UNIVERSE=1 doppler run -p dk-data-applications -c dev -- python3 .ci/bin/reimburse.py --all --workers 6
  …                                                                       python3 .ci/bin/reimburse.py --top 60
"""
from __future__ import annotations
import json
import sys

from . import ci_lib as L
from . import cowork


def for_target(t: dict) -> dict | None:
    """The HTA market-access read for one target, via the reimbursement-researcher agent. None = GAP."""
    return cowork.run("reimbursement-researcher",
                      {"brand": t.get("brand"), "molecule": t.get("molecule"),
                       "company": t.get("company"), "therapeutic_area": t.get("therapeutic_area")},
                      schema="reimbursement.schema.json", timeout=200)


def enrich(workers=6, top=None, only=None):
    ao = L.PROJECT / L.load_config()["paths"]["analysis_out"]
    T = L.read_json(ao / "targets.json")
    if top:
        T = sorted(T, key=lambda t: -(t.get("composite") or 0))[:top]
    pin_path = L.ROOT / "run" / "enrichment" / "reimbursement.json"
    pin = L.read_json(pin_path) if pin_path.exists() else {}
    todo = [t for t in T if t["target_id"] not in pin and (only is None or t["target_id"] in only)]
    print(f"reimburse: HTA market-access for {len(todo)} targets via cowork (·{workers}).", flush=True)
    done = 0
    results = cowork.run_many("reimbursement-researcher",
                              [{"brand": t.get("brand"), "molecule": t.get("molecule"),
                                "company": t.get("company"), "therapeutic_area": t.get("therapeutic_area")}
                               for t in todo],
                              schema="reimbursement.schema.json", timeout=200, max_workers=workers)
    for t, r in zip(todo, results):
        if r and r.get("markets"):
            pin[t["target_id"]] = r
            done += 1
            print(f"  {t['target_id']}: {len(r['markets'])} HTA markets ({', '.join(m['body'] for m in r['markets'][:4])})", flush=True)
    L.write_json(pin_path, pin)
    print(f"reimburse: +{done} targets now carry a cited HTA read → {len(pin)} total.")
    return pin


if __name__ == "__main__":
    if "--all" in sys.argv or "--top" in sys.argv:
        w = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 6
        top = int(sys.argv[sys.argv.index("--top") + 1]) if "--top" in sys.argv else None
        enrich(workers=w, top=top)
    else:
        ao = L.PROJECT / L.load_config()["paths"]["analysis_out"]
        T = L.read_json(ao / "targets.json")
        t = next(x for x in T if x["target_id"] == sys.argv[1])
        print(json.dumps(for_target(t), indent=1))
