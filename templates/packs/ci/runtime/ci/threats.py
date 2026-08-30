"""threats.py — 006 generic/biosimilar threat maturity (C3).  [CITED]

More and closer filers ⇒ faster, deeper post-LOE erosion. The filer count is already cited in the
universe: a competitor row like "19 ANDA generics filed" sourced to "FDA Orange Book ANDA count".
We surface that count + status as `erosion_speed`, feeding erosion.py and the competition score. Zero
filers is a cited absence ("none on record"), never an implied zero-threat.
"""
from __future__ import annotations
import re

from . import ci_lib as L

_COUNT = re.compile(r"(\d+)\s*(ANDA|generic|biosimilar)", re.I)


def maturity(m: dict) -> dict:
    from . import stages
    mid = m["molecule"].replace("/", "_")
    kind = "biosimilar" if m.get("modality") == "biologic" else "generic"
    count, source, statuses = 0, "FDA Orange Book / openFDA (none on record)", []
    for c in m.get("competitors", []):
        text = c.get("comp_molecule") or c.get("molecule") or ""
        src = c.get("source", "")
        mobj = _COUNT.search(text)
        if mobj and ("ANDA count" in src or "generic" in text.lower() or "biosimilar" in text.lower()):
            count = int(mobj.group(1))
            source = src or "FDA Orange Book ANDA count"
            statuses = ["filed"] + (["approved"] if (c.get("phase") or "").lower() in ("filed", "approved") else [])
            break
    speed = ("fast" if count >= 4 else "moderate" if count >= 2 else "slow" if count == 1 else "none")
    return {
        "target_id": stages._tid(m),                          # canonical id (matches targets.json / API)
        "molecule": m["molecule"], "ticker": m["ticker"],
        "filer_count": count, "kind": kind, "statuses": statuses,
        "paragraph_iv_count": None,                         # GAP — not in snapshot (unlock: FDA PIV list)
        "paragraph_iv_unlock": "FDA Paragraph IV certifications list",
        "erosion_speed": speed,
        "source": source,
        "label": "CONFIRMED" if count else "GAP",
        "metric_id": f"filer_count_{mid}",
    }


def by_target(cfg) -> dict:
    from . import stages
    return {t["target_id"]: t for t in (maturity(m) for m in stages.load_universe(cfg)
                                        if stages.geo_allowed(m["hq_country"]))}


def stage_threats(cfg):
    from . import stages
    rows = {t["target_id"]: t for t in (maturity(m) for m in stages.load_universe(cfg)
                                        if stages.geo_allowed(m["hq_country"]))}
    L.write_json(L.PROJECT / cfg["paths"]["analysis_out"] / "threats.json", rows)


if __name__ == "__main__":
    cfg = L.load_config()
    for t in list(by_target(cfg).values())[:8]:
        print(f"  {t['target_id']:22} {t['filer_count']:>3} {t['kind']:10} {t['erosion_speed']:8} [{t['source'][:30]}]")
