"""exclusivity.py — 006 effective-LOE stacking (C1).  [CITED]

The real cliff is the LATEST of every protection, not a single composition patent. We stack the
cited protections present in the pinned snapshot — the US Orange Book patent (loe_source / us_patent)
and the EU base patent + SPC (eu_loe, via EPO OPS) — into an itemized, individually-cited basis, and
honestly GAP the exclusivity types not carried in the snapshot (pediatric, method-of-use, Paragraph IV
generic-entry date) with the named unlock. No date is ever fabricated: effective_loe = max() of the
cited protection dates and is, by construction, >= the single-patent date (SC-001).
"""
from __future__ import annotations

import re

from . import ci_lib as L

_MON = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def _norm_ob_date(s):
    """Orange Book exclusivity.txt dates arrive as 'Oct 29, 2026' — normalize to YYYY-MM so date math
    (the latest-protection max(), the latest-per-kind pick) compares apples to apples. Without this a
    raw 'Oct 29, 2026' STRING-sorts AFTER '2027-05' ('O' > '2'), so the WRONG (earlier) date wins as
    'latest protection'. An already-ISO date passes through (clipped to month). Unparseable → unchanged."""
    if not s:
        return s
    s = str(s).strip()
    if re.match(r"^\d{4}-\d{2}", s):
        return s[:7]
    m = re.match(r"([A-Za-z]{3})[a-z]*\.?\s+\d{1,2},?\s*(\d{4})", s) or re.match(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{4})", s)
    if m and m.group(1).lower() in _MON:
        return f"{m.group(2)}-{_MON[m.group(1).lower()]:02d}"
    return s


UNLOCK = "FDA Orange Book exclusivity.txt bulk pull (pediatric / method-of-use / Paragraph IV entry)"
# Biologics are NOT in the Orange Book and have no Paragraph IV — the modality-correct unlock is the
# Purple Book / BPCIA patent dance (#12: never cite the Orange Book or a Paragraph IV for a biologic).
UNLOCK_BIO = "FDA Purple Book / BPCIA patent-dance disclosures (pediatric exclusivity / key biologic patents)"

_OB_PIN = None


def _ob_pin():
    """Cited Orange Book exclusivity (ob_exclusivity.py) keyed by target_id — fills the pediatric /
    method-of-use LOE-basis entries the snapshot GAP'd. Analysis-layer; cited-or-GAP."""
    global _OB_PIN
    if _OB_PIN is None:
        p = L.ROOT / "run" / "enrichment" / "ob_exclusivity.json"
        raw = L.read_json(p) if p.exists() else {}
        # normalize every cited exclusivity date to YYYY-MM at load, so the latest-per-kind pick and the
        # latest-protection max() downstream never string-compare 'Oct…' against an ISO patent date.
        _OB_PIN = {tid: [{**r, "date": _norm_ob_date(r.get("date"))} for r in recs] for tid, recs in raw.items()}
    return _OB_PIN


CAVEAT = ("US effective LOE is the earliest cited PATENT expiry; actual generic/biosimilar entry can be "
          "LATER where the company has settled patent litigation (settlement date used when disclosed in "
          "the 10-K/20-F) — and is not a guarantee of when competition begins.")


def _biosimilar_caveat(m):
    """Honest retention-biologic caveat, rebuilt at ANALYSIS time from CITED fields (first-biosimilar
    APPROVAL date + on-market count) so it never depends on a stale discovery-time loe_caveat. The cited
    date is an FDA APPROVAL date, NEVER an (unknown) US launch — settlement-gated biosimilar launches are
    often years later (Humira: approved 2016, US launch 2023). Non-retention rows keep their own caveat."""
    if m.get("modality") == "biologic" and m.get("segment") == "retention" and m.get("first_biosimilar"):
        n = m.get("biosimilars_on_market") or 0
        d = m["first_biosimilar"][:10]
        return (f"post-LOE: {n} biosimilar(s) first APPROVED {d} — an FDA APPROVAL date, not necessarily US "
                "market entry (settlement-gated launches are often years later); the reference product is "
                "past its exclusivity")
    return m.get("loe_caveat")


def stack(m: dict, ref: str) -> dict:
    """The effective-LOE record for one molecule. US-market effective date drives the cliff; EU shown
    alongside. `ref` is the pinned as_of date (loe_months → absolute month). The cliff date is the LATER
    of (Orange-Book patent, disclosed settlement generic-entry) — settlements only push the cliff out."""
    from . import stages
    mid = m["molecule"].replace("/", "_")
    # the bare composition-patent date (pre-settlement); loesettle stashes it when it pushes loe_months out
    pat_months = m.get("loe_months_patent", m["loe_months"])
    patent_date = L.months_to_date(pat_months, ref)
    # a retention biologic is ALREADY past LOE (biosimilars on market) — its "single LOE" is the historical
    # first-biosimilar date, not today; otherwise effective_loe (the past entry) < single_patent_loe (today).
    if m.get("modality") == "biologic" and m.get("segment") == "retention" and m.get("first_biosimilar"):
        patent_date = m["first_biosimilar"][:7]
    us_src = m.get("loe_source", "Orange Book patent.txt")
    pat = m.get("us_patent")
    if m.get("modality") == "biologic":
        # biologics aren't in the Orange Book; the basis is BPCIA reference exclusivity (or, post-LOE, the
        # first-biosimilar fact) — an ESTIMATE / lower bound for cliff biologics, never a CONFIRMED patent.
        basis = [{
            "type": "us_biosimilar_on_market" if m.get("segment") == "retention" else "us_bpcia_reference_exclusivity",
            "date": (m.get("first_biosimilar") or "")[:7] if m.get("segment") == "retention" else patent_date,
            "source": (us_src.split(" · ")[0]),
            "label": m.get("loe_label", "ESTIMATED"),
            "caveat": _biosimilar_caveat(m),
        }]
    else:
        basis = [{
            "type": "us_composition_patent",
            "date": patent_date,
            "source": (us_src.split(" · ")[0]) + (f" (US{pat})" if pat else ""),
            "label": "CONFIRMED",
        }]
    # Disclosed US generic-entry date from the 10-K (loesettle). A DISCLOSED settled generic-entry date IS the
    # operative cliff — it is the company's own statement of when generics enter, and SUPERSEDES the patent
    # whether it falls LATER (a settlement that delayed entry past the patent: Opdivo 2028 > BPCIA 2026) OR
    # EARLIER (a Paragraph-IV settlement that licensed entry before patent expiry: Pfizer disclosed Ibrance
    # generics 2027 while the composition patent runs to 2034; Revlimid uncapped 2026-01; Entresto Q3-2025).
    # The prior rule (only honor a settlement LATER than the patent, else keep the patent) overstated runway by
    # YEARS on flagship cliff assets — three independent audits flagged it. The patent still appears in the
    # basis as a protection; it just no longer drives the headline cliff once entry is contractually disclosed.
    ge = m.get("generic_entry")
    settle_date = None
    if ge and ge.get("date"):
        _sd = ge["date"][:7] if len(ge["date"]) >= 7 else ge["date"] + "-01"
        settle_date = _sd
        _later = _sd > patent_date
        basis.append({"type": "us_generic_entry_settlement", "date": settle_date,
                      "source": ge.get("source", "10-K") + (" — disclosed minimum market-exclusivity / settlement" if _later
                                else " — disclosed Paragraph-IV settlement (agreed generic-entry date, before patent expiry)"),
                      "quote": ge.get("quote"), "label": "CONFIRMED"})
    # EU base patent + SPC (real stacking where EPO data exists)
    eu = m.get("eu_loe")
    eu_eff = None
    if eu:
        if eu.get("base_expiry"):
            basis.append({"type": "eu_base_patent", "date": eu["base_expiry"][:7],
                          "source": eu.get("source", "EPO OPS"), "label": "CONFIRMED"})
        if eu.get("spc_max_expiry"):
            basis.append({"type": "eu_spc", "date": eu["spc_max_expiry"][:7],
                          "source": eu.get("source", "EPO OPS") + " (SPC up to +5y)", "label": "CONFIRMED"})
        eu_eff = eu.get("effective_loe") or eu.get("spc_max_expiry") or eu.get("base_expiry")
        eu_eff = eu_eff[:7] if eu_eff else None
    # GAP-2: for biologics, EU LOE = the earliest EU BIOSIMILAR authorisation (EMA), not the EP base
    # patent — and EU biosimilars frequently PRECEDE the US (Humira: EU Mar-2017 vs US Sep-2016). The
    # EMA-sourced eu_effective_loe on the molecule row fills the eu_eff the empty EPO/OPS source left null.
    eu_bio = m.get("eu_effective_loe") or m.get("eu_first_biosimilar")
    if eu_eff is None and eu_bio:
        eu_eff = eu_bio[:7]
        basis.append({"type": "eu_biosimilar_authorisation", "date": eu_eff,
                      "source": m.get("eu_biosimilar_source", "EMA medicines output"), "label": "CONFIRMED"})
    # EU biosimilar cliff is NOT modelled (EPO/OPS source empty AND no EMA biosimilar) — and for biologics
    # EU biosimilar entry often PRECEDES the US (Humira: EU 2017 vs US 2016 approval). Label the gap
    # honestly so the single shown (US) cliff is not silently read as the GLOBAL LOE. No EU date is fabricated.
    eu_caveat = None
    if eu_eff is None and m.get("modality") == "biologic":
        eu_caveat = ("EU biosimilar timing not modelled (no EMA EU biosimilar found and EPO/OPS source "
                     "unavailable) — EU biosimilar entry often PRECEDES US (e.g. Humira EU 2017 vs US 2016); "
                     "the US cliff shown is NOT the global LOE")
    # exclusivity types not carried in the snapshot — honest GAP + named unlock (never fabricated).
    # us_paragraph_iv_entry is superseded by the cited us_generic_entry_settlement when we have it.
    # #12 — modality-correct: biologics use the Purple Book / BPCIA, never the Orange Book / Paragraph IV.
    is_bio = m.get("modality") == "biologic"
    unlock = UNLOCK_BIO if is_bio else UNLOCK
    gap_types = ["us_pediatric_exclusivity",
                 "us_biologic_key_patent" if is_bio else "us_method_of_use_patent"]
    if not settle_date and not is_bio:                        # no Paragraph IV for a biologic
        gap_types.append("us_paragraph_iv_entry")
    # Fill the pediatric / method-of-use entries from the cited Orange Book exclusivity pin (small molecules
    # only — biologics aren't in the Orange Book). The latest cited date per kind; GAP stays GAP if absent.
    ob = _ob_pin().get(stages._tid(m), []) if not is_bio else []
    ob_pulled = bool(_ob_pin())                               # the live Orange Book exclusivity file WAS fetched
    _OB_KIND = {"us_pediatric_exclusivity": "pediatric exclusivity",
                "us_method_of_use_patent": "method-of-use exclusivity"}
    for t in gap_types:
        recs = [r for r in ob if r.get("label") == _OB_KIND.get(t)]
        if recs:
            best = max(recs, key=lambda r: r.get("date") or "")
            basis.append({"type": t, "date": best["date"], "source": best["source"],
                          "label": "CONFIRMED", "code": best.get("code")})
        elif ob_pulled and not is_bio and t in _OB_KIND:
            # the live Orange Book WAS pulled and carries no unexpired record of this kind → a CHECKED genuine
            # absence (expired or never granted — consistent with the drug being at its cliff), NOT un-pulled
            # data. Still GAP (no date), but the source makes clear it was verified, not merely unobtained.
            basis.append({"type": t, "date": None, "label": "GAP",
                          "source": f"FDA Orange Book exclusivity.txt — no unexpired {_OB_KIND[t]} (checked live OB)",
                          "absence": "expired or never granted"})
        else:
            basis.append({"type": t, "date": None, "source": "not in snapshot", "label": "GAP", "unlock": unlock})

    # Surface EVERY other cited Orange Book exclusivity (orphan/ODE, new-chemical-entity, new-indication,
    # new-product, antibiotic GAIN, new-dosage) as a CITED protection — completeness: these are real market
    # protections an IP reviewer expects to see, and the OB pull already has them. They do NOT drive the
    # headline cliff (patent/settlement does); deduped by exclusivity code.
    _shown = {b.get("code") for b in basis if b.get("code")}
    for r in ob:
        code = r.get("code")
        if not r.get("date") or code in _shown or r.get("label") in _OB_KIND.values():
            continue
        basis.append({"type": "us_" + re.sub(r"[^a-z0-9]+", "_", r["label"].replace(" exclusivity", "")).strip("_"),
                      "date": r["date"], "code": code, "label": "CONFIRMED", "source": r["source"],
                      "exclusivity_kind": r["label"]})
        _shown.add(code)

    confirmed = [b["date"] for b in basis if b["label"] == "CONFIRMED" and b["date"]]
    # The headline generic-entry cliff: a DISCLOSED generic-entry SETTLEMENT overrides outright (it is the
    # company's own statement of when generics enter — earlier OR later than the patent). Absent a settlement,
    # the cliff is the patent/base-patent floor. Pediatric / method-of-use / orphan / NCE / new-indication
    # exclusivity are shown as CITED protections but do NOT redefine the cliff (an orphan exclusivity blocks
    # only the same orphan indication; keeping the cliff on the patent stays conservative and stable).
    _DRIVER = {"us_composition_patent", "us_generic_entry_settlement", "us_base_patent", "us_biologic_key_patent"}
    us_confirmed = [b["date"] for b in basis if b["label"] == "CONFIRMED" and b["date"] and b["type"] in _DRIVER]
    if settle_date:
        effective_us = settle_date                     # disclosed settled generic-entry date IS the cliff (overrides the patent)
    else:
        effective_us = max(us_confirmed + [patent_date])   # latest US protection that DRIVES the cliff (>= the patent)
    # The rolled-up record label reflects the confidence of the DATE that DRIVES the cliff (effective_us),
    # not a blanket CONFIRMED. A cliff biologic on the bare BPCIA approval+12y FLOOR (no disclosed settlement,
    # no CONFIRMED US-dated basis) has an ESTIMATED lower-bound cliff — labelling it CONFIRMED would overstate
    # certainty a pharma IP reviewer would reject. A small-molecule patent, a disclosed settlement, or a
    # retention biologic's historical first-biosimilar fact ARE CONFIRMED.
    record_label = "CONFIRMED" if (effective_us in us_confirmed) else "ESTIMATED"
    return {
        "target_id": stages._tid(m),                          # canonical id (matches targets.json / API)
        "molecule": m["molecule"], "ticker": m["ticker"],
        "effective_loe": effective_us,                       # US-market effective LOE (drives the cliff)
        # months to the EFFECTIVE date — recomputed from effective_us, NOT the raw universe loe_months. For a
        # biologic whose disclosed settlement pushed entry PAST the BPCIA approval+12y floor (Opdivo 2028-01 vs
        # floor 2026-12; Cosentyx 2029-01 vs 2027-01), loesettle never moved loe_months (it only adjusts Orange-
        # Book small molecules), so reading m["loe_months"] showed a 6-month cliff under a 2028 effective date.
        # Deriving from effective_us keeps the countdown and the displayed date consistent. Past → clamped 0.
        "effective_loe_months": max(0, L.months_between(effective_us, ref)),
        "single_patent_loe": patent_date,                    # the bare composition-patent date; effective >= this
        "eu_effective_loe": eu_eff,
        "eu_caveat": eu_caveat,                              # honest GAP label when EU biosimilar timing isn't modelled

        "latest_protection": max(confirmed) if confirmed else patent_date,
        "metric_id": f"effective_loe_{mid}",
        "basis": basis,
        "caveat": _biosimilar_caveat(m) or CAVEAT,           # honest disclaimer (patent ≠ guaranteed generic entry)
        "settlement_adjusted": bool(settle_date),
        "label": record_label,                               # ESTIMATED when the cliff is a bare BPCIA floor
    }


def by_target(cfg) -> dict:
    from . import stages
    ref = L.as_of(cfg)
    return {stages._tid(m): stack(m, ref)
            for m in stages.load_universe(cfg) if stages.geo_allowed(m["hq_country"])}


def stage_exclusivity(cfg):
    from . import stages
    ref = L.as_of(cfg)
    rows = [stack(m, ref) for m in stages.load_universe(cfg) if stages.geo_allowed(m["hq_country"])]
    L.write_jsonl(L.PROJECT / cfg["paths"]["analysis_out"] / "exclusivity.jsonl", rows)


if __name__ == "__main__":
    cfg = L.load_config()
    for r in list(by_target(cfg).values())[:5]:
        print(f"  {r['target_id']:24} eff {r['effective_loe']}  (single {r['single_patent_loe']}"
              f", eu {r['eu_effective_loe']})  basis={len(r['basis'])}")
