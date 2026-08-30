"""replace.py — 006 pipeline-to-replace / defense runway (C6).  [CITED]

Does the company have its own late-stage replacement in the same area? If yes, the pitch is
"bridge to the successor"; if no, it is "defend the existing asset" (highest need for our services).
We detect a same-sponsor late-stage trial in the cited competitor set; absent that, has_replacement is
a cited false (CT.gov shows no same-sponsor Ph3) with the named unlock for a full sponsor-pipeline pull.
"""
from __future__ import annotations

import re

from . import ci_lib as L

LATE = ("ph3", "phase 3", "phase iii", "filed", "approved", "registration", "submitted", "marketed")


def _is_late_phase(phase):
    """Late-stage detector tolerant of the pin's varied phase strings: 'Ph3'/'Phase III'/'Filed'/'Approved',
    AND a bare Roman 'III' with no 'phase' word ('2027/III', 'III (Multiple sclerosis…)') — without matching
    Phase II. Fixes a false-negative that dropped Novartis Mayzent's genuine MS Phase-III successors."""
    p = (phase or "").lower()
    return any(x in p for x in LATE) or bool(_re.search(r"\biii\b", p))
UNLOCK = "ClinicalTrials.gov full sponsor-pipeline pull (by company, condition, phase)"
# A genuine pipeline SUCCESSOR is a current/recent asset. NCT ids are ~chronological; anything below this
# (~2014) is an OLD trial of an already-marketed drug — i.e. the index drug's PREDECESSOR, not its successor
# (e.g. Rexulti's aripiprazole, cited only by the 2004 trial NCT00095524). Direction guard, not a data hack.
_MIN_SUCCESSOR_NCT = 2_000_000


def _oldest_nct(c) -> int | None:
    """The smallest (oldest) NCT number cited for a candidate, or None if it cites no trial."""
    nums = re.findall(r"NCT0*(\d{3,8})", (c.get("source") or "") + " " + str(c.get("trial_ids") or ""))
    return min(int(n) for n in nums) if nums else None


import re as _re

_STOP = {"disease", "chronic", "adult", "patients", "patient", "treatment", "acute", "syndrome", "disorder",
         "advanced", "metastatic", "moderate", "severe", "type", "primary", "secondary"}


def _cond_tokens(s):
    return {t for t in _re.findall(r"[a-z]{4,}", (s or "").lower()) if t not in _STOP}


def _components(name):
    """The set of molecular components of a drug name, for the predecessor/subset check. Prefer the INN in a
    'BRAND (inn)' form ('KALYDECO (ivacaftor)' → ivacaftor), then split on combination separators."""
    s = name or ""
    mp = _re.search(r"\(([^)]+)\)", s)
    if mp:
        s = mp.group(1)
    return {p.strip() for p in _re.split(r"[;,/+]| and ", s.lower()) if len(p.strip()) >= 4}


def replacement(m: dict) -> dict:
    from . import stages
    from . import successor
    from . import classify
    tid = stages._tid(m)
    name = m["company"].split()[0].lower()
    # the index drug's own indication tokens; fall back to its drug-class tokens when the condition is
    # unclassified (filgrastim's openFDA condition is None) so the guard can still reject an off-mechanism
    # 'successor' (Amgen's prostate/SCLC oncology pipeline pasted onto a G-CSF).
    idx_tok = _cond_tokens(classify.ta_and_condition(m["molecule"])[1]) or _cond_tokens(m.get("drug_class"))
    idx_comps = _components(m["molecule"])                # for the predecessor/subset check
    # the competitor set PLUS the multi-source (10-K/20-F + CT.gov) cited successors
    comps = list(m.get("competitors", [])) + successor.load_pinned().get(tid, [])
    late = []
    for c in comps:
        sponsor = (c.get("sponsor") or "").lower()
        phase = (c.get("phase") or "").lower()
        # a same-company asset = explicitly classified kind=successor (co-dev incl.), or a same-sponsor name match
        is_own = c.get("kind") == "successor" or (name and name in sponsor)
        if is_own and _is_late_phase(phase):
            cand = c.get("comp_molecule") or c.get("molecule")
            # a real successor is a drug MOLECULE, not a trial comparator arm / SoC phrase ('Background Statin
            # Therapy') or a chemo/backbone — reuse the canonical rival shape + backbone gates.
            if not stages._is_molecule_shape(cand) or stages._is_rival_backbone(cand):
                continue
            # CT.gov trial-arm ABBREVIATION cluster ('IVA', 'TEZ/IVA', 'ELX/TEZ/IVA') — short all-caps tokens,
            # often slash-joined, that are shorthand for the index drug or its already-named branded combos
            # (Kalydeco/Symdeko/Trikafta). Not distinct successor molecules — drop the redundant/self tokens.
            if _re.match(r"^[A-Z]{2,4}(?:\s*/\s*[A-Z]{2,4})*$", (cand or "").strip()):
                continue
            # a BIOSIMILAR (of any product) is a competitive launch, never an in-house lifecycle successor —
            # drop it even if the sponsor/company strings match (Amgen's ABP 692 is its biosimilar of Roche's
            # OCREVUS, mislabeled a successor to Amgen's own Uplizna; its moa/filing_quote say "biosimilar
            # candidate to OCREVUS"). The originator's own next-gen branded asset is the successor, not a biosimilar.
            _blob = " ".join(str(c.get(k) or "") for k in ("moa", "filing_quote", "comp_molecule", "relevance")).lower()
            if "biosimilar" in _blob:
                continue
            old = _oldest_nct(c)
            if old is not None and old < _MIN_SUCCESSOR_NCT:  # an old-trial candidate = a marketed predecessor, not a successor
                continue
            # PREDECESSOR / SELF guard: a candidate whose molecular components are a SUBSET-OR-EQUAL of the
            # index is either the index drug itself (a CT.gov trial-arm token like Kalydeco's 'IVA' = ivacaftor)
            # or an older component MONOTHERAPY (Kalydeco/ivacaftor ⊂ Orkambi/ivacaftor+lumacaftor) — never a
            # forward successor. (A real successor adds/changes molecules, so its component set is not ⊆ index.)
            cc = _components(cand)
            if cc and idx_comps and cc <= idx_comps:
                continue
            # INDICATION guard: a real successor treats the SAME condition. A false "has_replacement" (claiming
            # an unrelated asset is the heir) is worse for targeting than a missed one (defend-franchise is the
            # safe default), so we DROP whenever same-indication can't be positively confirmed:
            c_cond = c.get("condition") or c.get("indication") or c.get("therapeutic_area")
            c_tok = _cond_tokens(c_cond) if c_cond else set()
            sponsor_is_company = bool(name and name in (c.get("sponsor") or "").lower())
            if idx_tok and c_tok:
                if not (idx_tok & c_tok):
                    continue                          # both indications known, no shared token → not a successor
                                                      # (Olpasiran/ASCVD ≠ ivabradine/heart-failure)
            elif c_tok and not idx_tok:
                # index drug is unclassified (no tokens to match) but the candidate has a SPECIFIC indication we
                # cannot verify against it → can't confirm relevance, so drop (catches Zinplava/C.difficile being
                # handed RSV/HIV/influenza/dengue/COVID assets just because they're all Merck "Infectious" pipeline).
                continue
            elif not c_tok and not sponsor_is_company:
                # candidate has NO indication AND isn't a clearly in-house asset → unverifiable, drop
                # (Amgen's ABP 692 biosimilar-of-Ocrevus under Uplizna, sponsor "Viela Bio", no indication).
                continue
            # else: candidate has no indication but IS in-house (sponsor==company) → benefit of the doubt,
            # keep (the explicitly-classified Vertex CF combos).
            late.append({"name": cand,
                         "phase": c.get("phase"), "source": c.get("source"),
                         "confirmed_by": c.get("confirmed_by"), "sponsor": c.get("sponsor")})
    has = bool(late)
    dual = any(len(a.get("confirmed_by") or []) >= 2 for a in late)
    return {
        "target_id": tid,                                     # canonical id (matches targets.json / API)
        "molecule": m["molecule"], "ticker": m["ticker"],
        "late_stage_count": len(late), "has_replacement": has, "assets": late,
        "pitch_framing": "bridge-to-successor" if has else "defend-franchise",
        "source": (late[0]["source"] if has else
                   "CT.gov + 10-K/20-F scan — no same-company late-stage successor on record"),
        "unlock": (None if has else UNLOCK),
        "label": "CONFIRMED" if has else "GAP",
        "dual_sourced": dual,
    }


def by_target(cfg) -> dict:
    from . import stages
    return {t["target_id"]: t for t in (replacement(m) for m in stages.load_universe(cfg)
                                        if stages.geo_allowed(m["hq_country"]))}


def stage_replace(cfg):
    L.write_json(L.PROJECT / cfg["paths"]["analysis_out"] / "replace.json", by_target(cfg))


if __name__ == "__main__":
    cfg = L.load_config()
    for t in list(by_target(cfg).values())[:10]:
        print(f"  {t['target_id']:22} replace={t['has_replacement']!s:5} {t['pitch_framing']}")
