"""franchise.py — 006 franchise profile: prescriber type, indications, age (C4).  [CITED]

Which BL service fits — broad segmentation (primary care) or KOL/targeted (specialist)? We classify
prescriber type from a deterministic, cited rule table over drug class / modality / therapeutic area
(ATTRIBUTED). Indication breadth and drug age need a Drugs@FDA approval-history pull not in the
snapshot → honest GAP + named unlock, never guessed.
"""
from __future__ import annotations

from . import ci_lib as L

_RULES = None
UNLOCK = "Drugs@FDA / openFDA approval-history pull"


_LABELS = None


def _rules():
    global _RULES
    if _RULES is None:
        _RULES = L.read_json(L.PROJECT / ".ci" / "data" / "prescriber_type.json")
    return _RULES


def _labels():
    """006v2 — openFDA Drugs@FDA approval-history enrichment (enrich_ci.py). Per target. GAP-safe."""
    global _LABELS
    if _LABELS is None:
        p = L.PROJECT / ".ci" / "run" / "enrichment" / "labels.json"
        _LABELS = L.read_json(p) if p.exists() else {}
    return _LABELS


def classify(m: dict) -> dict:
    from . import stages
    r = _rules()
    ta = m.get("therapeutic_area") or ""
    dc = (m.get("drug_class") or "").lower()
    mod = m.get("modality")
    ptype, basis = None, None
    for kw, v in r["by_drug_class_keyword"].items():
        if kw in dc:
            ptype, basis = v, f"drug_class '{kw}'"
            break
    if not ptype and mod and mod in r.get("by_modality", {}):
        ptype, basis = r["by_modality"][mod], f"modality {mod}"
    if not ptype and ta in r["by_therapeutic_area"]:
        ptype, basis = r["by_therapeutic_area"][ta], f"therapeutic area {ta}"
    # FR-007: the service-fit recommendation reflects prescriber type
    shape = {"specialist": "KOL engagement + targeted account-based marketing",
             "primary_care": "broad HCP segmentation + share-of-voice loyalty",
             "mixed": "segmented hybrid — specialist KOL + primary-care segmentation"}.get(ptype)
    tid = stages._tid(m)                                      # canonical id (matches targets.json / API / labels)
    lab = _labels().get(tid)                                   # openFDA Drugs@FDA (drug age + supplements)
    return {
        "target_id": tid,
        "molecule": m["molecule"], "ticker": m["ticker"],
        "prescriber_type": ptype or "GAP",
        "service_shape": shape or "GAP — classify prescriber type first",
        "prescriber_basis": (f"{r['citation']} — {basis}" if ptype else "no class/TA match"),
        "prescriber_label": "ATTRIBUTED" if ptype else "GAP",
        "drug_class": m.get("drug_class"), "modality": mod, "therapeutic_area": ta,
        "first_approval_date": (lab or {}).get("first_approval_date"),
        "drug_age_years": (lab or {}).get("drug_age_years"),
        "approved_supplements": (lab or {}).get("approved_supplements"),
        "approval_source": (lab or {}).get("source"),
        "approval_label": "CONFIRMED" if lab else "GAP",
        "indications_unlock": UNLOCK,
        "label": "ATTRIBUTED" if ptype else "GAP",
    }


def by_target(cfg) -> dict:
    from . import stages
    return {t["target_id"]: t for t in (classify(m) for m in stages.load_universe(cfg)
                                        if stages.geo_allowed(m["hq_country"]))}


def stage_franchise(cfg):
    L.write_json(L.PROJECT / cfg["paths"]["analysis_out"] / "franchise.json", by_target(cfg))


if __name__ == "__main__":
    cfg = L.load_config()
    for t in list(by_target(cfg).values())[:10]:
        print(f"  {t['target_id']:22} {t['prescriber_type']:12} [{t['prescriber_label']}] {t['prescriber_basis'][:46]}")
