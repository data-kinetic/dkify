"""triggers.py — 006 engagement triggers / "why now" (C8).  [CITED]

A recent leadership change, deal, or results print is the reason to call this week. We classify the
company's cited 8-K signals (already on the universe, dated + accession-cited) by their SEC item code
into "why now" triggers. No signals ⇒ an empty list ("no recent triggers on record"), never an
invented urgency.
"""
from __future__ import annotations
import re

from . import ci_lib as L

ITEM_KIND = {
    "5.02": "leadership_change", "2.01": "m_and_a", "2.02": "results",
    "1.01": "agreement", "1.02": "agreement", "8.01": "material_event",
    "7.01": "reg_fd", "5.07": "shareholder_vote", "3.02": "equity",
}
# A routine quarterly 'results' print is NOT a reason to call THIS week (every company reports every quarter)
# — the dated LOE cliff is. 'results' is kept as a signal but is no longer a why-now trigger (audit finding).
WHY_NOW = {"leadership_change", "m_and_a", "restructuring", "loe_acknowledgment", "acquisition"}
_ITEM = re.compile(r"item\s+(\d\.\d{2})", re.I)


_ACQ = re.compile(r"\b(acquisition of|to acquire|merger agreement|per share|take[- ]private|tender offer)\b", re.I)


def triggers_for(m: dict, as_of: str = "") -> list:
    from . import stages
    out = []
    ym = (as_of or "")[:7]
    # A signed M&A of the issuer is THE thesis-altering event for a Single-Asset story (the company IS the
    # asset). Promote a 1.01 'merger agreement / per share / to acquire' signal to a why-now 'acquisition'.
    # THE why-now for a cliff drug is the dated LOE itself — lead with it; never a routine quarterly print.
    loe = m.get("loe_months")
    if isinstance(loe, (int, float)) and m.get("segment", "cliff") == "cliff":
        bio = "biosimilar" if m.get("modality") == "biologic" else "generic"
        fc = stages._filer_count(m.get("competitors") or [])
        ge = m.get("generic_entry") if isinstance(m.get("generic_entry"), dict) else None
        exc = stages._an_jsonl("exclusivity.jsonl").get(stages._tid(m)) or {}
        eff = (ge.get("date") if ge else None) or exc.get("effective_loe")   # the dated cliff (settled or patent)
        if eff:                                              # only emit when DATED + CITED (the gate requires both)
            past = bool(ym and eff[:7] < ym)                 # date-aware: a cliff before the run date is NOT 'imminent'
            when = (f"already open since {eff}" if past else "imminent" if loe <= 12 else f"in {loe}mo")
            verb = "is open to generics" if past else "loses US exclusivity"
            out.append({
                "kind": "loe_acknowledgment", "date": eff,
                "summary": (f"{m['brand']} {verb} {when}" + ("" if past else f" ({eff})")
                            + (f" — {fc} {bio} filer(s) on record" if fc else "")),
                "source": (ge.get("source") if ge else None) or m.get("loe_source"),
                "why_now": True, "label": "CONFIRMED",
            })
    for s in m.get("signals", []):
        src = s.get("source", "")
        mt = _ITEM.search(src)
        kind = ITEM_KIND.get(mt.group(1) if mt else None, "material_event")
        summary = stages._clean_sig_headline(s.get("headline"))
        is_acq = _ACQ.search(summary or "")                  # a signed M&A of the issuer (a thesis-altering event)
        out.append({
            "kind": "acquisition" if is_acq else kind, "date": s.get("date"),
            "summary": summary, "source": src,
            "why_now": bool(is_acq) or (kind in WHY_NOW), "label": "CONFIRMED",
        })
    out.sort(key=lambda t: t.get("date") or "", reverse=True)    # date desc within group
    out.sort(key=lambda t: (not t.get("why_now"), t.get("kind") != "acquisition"))   # why-now first, M&A on top
    return out


def by_target(cfg) -> dict:
    from . import stages
    as_of = L.as_of(cfg) if hasattr(L, "as_of") else ""
    return {stages._tid(m): triggers_for(m, as_of) for m in stages.load_universe(cfg)
            if stages.geo_allowed(m["hq_country"])}


def stage_triggers(cfg):
    L.write_json(L.PROJECT / cfg["paths"]["analysis_out"] / "triggers.json", by_target(cfg))


if __name__ == "__main__":
    cfg = L.load_config()
    for tid, ts in list(by_target(cfg).items())[:12]:
        if ts:
            print(f"  {tid:22} {len(ts)} triggers · latest [{ts[0]['kind']}] {ts[0]['date']}")
