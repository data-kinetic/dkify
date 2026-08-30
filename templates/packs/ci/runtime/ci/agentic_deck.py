"""agentic_deck.py — THE single, deployable client-deck generator (multi-agentic, no API key).  [CITED]

There is exactly ONE way a client deck is produced: this multi-agent synthesis over the complete,
materialized per-drug dossier (NOT a basic-python template). It mirrors the workflow harness but is
deployable (the Claude cowork harness, `claude -p`), so the dashboard can trigger it on a click.

Storyline (an INTELLIGENCE READ-OUT, modelled on a real outward-facing client deck — intro headline →
how we read it → why you can trust it → the findings → the competitive landscape → what we deliver →
honest limitations → the bottom line + ask). The EMPHASIS adapts to the company archetype; the
structure is constant. Every figure is a substring-verified citation or a disclosed estimate.

  python3 .ci/bin/agentic_deck.py <target_id>            # → run/analysis/decks/AGENTIC_<id>.html (+ .json)
"""
from __future__ import annotations
import concurrent.futures as cf
import json
import os
import re
import subprocess
import sys

from . import ci_lib as L

CLAUDE = os.environ.get("CLAUDE_BIN") or "claude"
AO = None


def _ao():
    global AO
    if AO is None:
        AO = L.PROJECT / L.load_config()["paths"]["analysis_out"]
    return AO


def _j(name, default=None):
    p = _ao() / name
    return json.loads(p.read_text()) if p.exists() else (default if default is not None else {})


def _jl(name):
    p = _ao() / name
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def _modality_fix(dossier):
    """For a BIOLOGIC, rewrite small-molecule-specific template language in the capability/pitch text so
    a client deck never reads 'Para IV', 'Orange Book' or 'generic threat' about a biosimilar-exposed
    biologic (adversarial-audit: Humira/Eylea capability rows said 'Para IV / generic'). Targeted subs
    only — never a blanket generic→biosimilar that could mangle unrelated copy."""
    tgt = dossier.get("target") or {}
    ero = dossier.get("erosion") or {}
    if tgt.get("modality") != "biologic" and ero.get("modality") != "biologic":
        return dossier
    subs = [(r"\bParagraph\s*IV\b|\bPara\s*IV\b", "aBLA (Purple Book)"),
            (r"\bOrange Book\b", "Purple Book"),
            (r"\bBiosimilar\s*/\s*Generic\b", "Biosimilar"),
            (r"\bgeneric\s*/\s*biosimilar\b", "biosimilar"),
            (r"\bgeneric threat\b", "biosimilar threat"),
            (r"\bgeneric filing\b", "biosimilar (aBLA) filing")]
    for key in ("capability_match", "pitch"):
        if dossier.get(key) is not None:
            blob = json.dumps(dossier[key])
            for pat, rep in subs:
                blob = re.sub(pat, rep, blob, flags=re.I)
            dossier[key] = json.loads(blob)
    return dossier


def build_dossier(target_id):
    """The complete, cited dossier for one drug — exactly what the analysts read."""
    T = _j("targets.json", [])
    row = next((t for t in T if t.get("target_id") == target_id), None)
    if not row:
        return None
    tk = row["ticker"]
    comps = next((c.get("competitors", []) for c in _jl("competitors.jsonl") if c.get("target_id") == target_id), [])
    # Drop mis-sourced 'branded rivals' BEFORE the analysts see them, so the synthesis + the rendered rival
    # cards agree. Two gates: render's _is_genuine_rival (biosimilar/generic-maker sponsor, adjacent arm) AND
    # the canonical molecule-shape + backbone gate (a trial-title fragment / enzyme / salt / LMWH backbone is
    # not a rival) — the SAME junk filter SWOT/scoring use, so the deck never names 'Ultrase MT12' or 'Certoparin'.
    from . import render_agentic_deck as _R
    from . import stages as _S
    comps = [c for c in comps if c.get("kind") != "competitor" or (
        _R._is_genuine_rival(c)
        and _S._is_molecule_shape(c.get("comp_molecule") or c.get("molecule"))
        and not _S._is_rival_backbone(c.get("comp_molecule") or c.get("molecule"))   # marketed/SoC/imaging comparator
        and _S._rival_trial_recent(c))]                                              # not a stale pre-2014 trial (AZD1305)
    # SUCCESSOR AUTHORITY: replace.json is the single source of truth for whether a genuine in-house
    # replacement exists (same-company, late-stage, same-indication). When it says NONE, strip every
    # kind=='successor' row the competitor pin carries — otherwise the deck presents a cross-company
    # (SEP-363856 = Sunovion) or cross-indication (JZP3507 = different cancer) asset as the in-house heir,
    # a fabrication a clinical reader catches instantly. The competitive lens then frames defense, not a swap.
    _rep = _j("replace.json").get(target_id) or {}
    if _rep.get("has_replacement") is False:
        comps = [c for c in comps if c.get("kind") != "successor"]
    pit = _ao() / "kb-chunks" / f"pitch_{target_id}.json"
    d = _modality_fix({
        "target": row, "scoring_details": _j("scoring_details.json").get(target_id),
        "competitors": comps, "risk": _j("risk.json").get(target_id), "swot": _j("swot.json").get(target_id),
        "earnings": _j("earnings.json").get(tk), "erosion": _j("erosion.json").get(target_id),
        "revenue_trajectory": _j("revenue_trajectory.json").get(target_id),
        "triggers": _j("triggers.json").get(target_id), "capability_match": _j("capability_match.json").get(target_id),
        "lifecycle": _j("lifecycle.json").get(target_id), "franchise": _j("franchise.json").get(target_id),
        "exclusivity": next((r for r in _jl("exclusivity.jsonl") if r.get("target_id") == target_id), None),
        "pitch": json.loads(pit.read_text()) if pit.exists() else {},
    })
    d["archetype_playbook"] = _archetype(d)   # hook/thesis/approach → the 'decision' + 'programs' lenses
    # Portfolio context for multi-asset companies (Diversified Major positioning): the company's OTHER at-risk
    # molecules ranked by revenue-at-risk, so the deck can SHOW where this asset sits in the cliff sequence
    # rather than ASSERT a payback ranking it can't substantiate (adversarial-audit finding). Cited from targets.
    sib = sorted([t for t in T if t.get("ticker") == tk and (t.get("market_usd_m") or 0) > 0],
                 key=lambda t: -(t.get("market_usd_m") or 0))
    if len(sib) > 1:
        d["portfolio_context"] = {
            "company_at_risk_molecules": len(sib),
            "this_rank_by_revenue_at_risk": next((i + 1 for i, t in enumerate(sib)
                                                  if t.get("target_id") == target_id), None),
            "top_cliffs": [{"brand": t.get("brand"), "molecule": t.get("molecule"),
                            "revenue_at_risk_musd": t.get("market_usd_m"), "loe_months": t.get("loe_months")}
                           for t in sib[:6]],
        }
    # Erosion status — make it UNMISSABLE where the cliff is in time, so the deck never says 'before the first
    # generic ships' / 'prepare ahead' for an asset whose entry already landed or is weeks away (audit fix).
    onmkt = row.get("biosimilars_on_market")
    lm = row.get("loe_months")
    if (isinstance(onmkt, int) and onmkt > 0) or (isinstance(lm, (int, float)) and lm <= 0):
        d["erosion_status"] = {"phase": "already_eroding",
                               "note": f"biosimilars/generics ALREADY on market ({onmkt or 'entry passed'}); "
                                       f"the cliff is in the PAST — frame the deck as defending the REMAINING base, "
                                       f"never as bracing for a future cliff or 'before the first generic ships'."}
    elif isinstance(lm, (int, float)) and lm <= 3:
        d["erosion_status"] = {"phase": "imminent",
                               "note": f"entry is ~{lm} month(s) away — the window is essentially closed; frame as "
                                       f"defending from day one / generics land within weeks, NOT 'time to prepare ahead'."}
    else:
        d["erosion_status"] = {"phase": "approaching", "note": f"{lm} months to dated entry"}
    return d


def _archetype(dossier):
    from . import deck
    # Prefer the FRESHLY-MATERIALISED target.archetype (analysis layer) over the pinned pitch artifact —
    # the pitch.archetype is stale (pre-rework) and was mislabelling Defenders as Innovators.
    a = dossier["target"].get("archetype") or (dossier.get("pitch") or {}).get("archetype") or "Diversified Major"
    pb = deck.ARCHETYPE_PLAYBOOK.get(a, deck.ARCHETYPE_PLAYBOOK["Diversified Major"])
    return {"name": a, "hook": pb.get("hook"), "thesis": pb.get("thesis"), "approach": pb.get("approach"),
            "accent": pb.get("accent")}


# --- per-archetype deck rules (mirrors .dk/audits/deck-redesign-spec.json archetype_rules) --------------
# Each entry tells the lenses how to ADAPT: the lead order (which section opens the read-out), the WOW
# generator to prefer, and the must / must-not constraints that the brief and red-team enforce.
ARCHETYPE_RULES = {
    "Defender": {
        "lead": "economics → decision", "wow_prefer": ["two_dates", "cross_signal", "comparable_cliff"],
        "must": "Lead economics then decision; treat the cliff as a SLOPE not a date; put a dollar value on "
                "each retained erosion point AS HONEST ECONOMICS (a point = 1% of the cited base), never dressed "
                "up as a proprietary 'synthetic-panel' number; Synthetics Layer leads the play. If biosimilars/"
                "generics ARE ALREADY ON MARKET (effective_loe is in the past or biosimilars_on_market > 0), say so "
                "plainly and frame the WHOLE deck as defending the REMAINING base, not bracing for a future cliff.",
        "must_not": "NO 'cliff-is-coming' / 'before the first generic ships' language for a past-LOE or "
                    "biosimilars-already-launched asset; no CMS-proxy headline; no R&D-led framing; never call a "
                    "biosimilar a branded rival; never invent a retention-delta dollar we cannot substantiate.",
    },
    "Innovator": {
        "lead": "two-dates → decision", "wow_prefer": ["two_dates", "cross_signal", "comparable_cliff"],
        "must": "Lead the TWO-DATES window then the decision; the play is migrate-the-franchise-faster-than-"
                "biosimilars; Synthetics Layer war-games the SUCCESSOR launch against the dated entry.",
        "must_not": "NO 10-K read-back; no bare LOE date with nothing around it; for a biologic say aBLA, never Para IV.",
    },
    "Acquirer": {
        "lead": "competitive → decision", "wow_prefer": ["comparable_cliff", "two_dates", "cross_signal"],
        "must": "Frame as DEFENSIBILITY DILIGENCE: calibrate the read on THEIR OWN asset, then point the same "
                "lens at BD/in-license targets (buy-vs-build).",
        "must_not": "NO defend-OUR-franchise framing; no wrong therapeutic-area tag; never promise a guaranteed ROI.",
    },
    "Specialist": {
        "lead": "decision → economics", "wow_prefer": ["cross_signal", "two_dates", "comparable_cliff"],
        "must": "The COMPANY IS THE ASSET — lead the decision; use the filer-count fork and a still-ramping "
                "capture window; depth in one arena.",
        "must_not": "NO portfolio framing; never call the asset plateaued if it is still ramping.",
    },
    "Single-Asset Biotech": {
        "lead": "decision → economics", "wow_prefer": ["cross_signal", "two_dates", "comparable_cliff"],
        "must": "The COMPANY IS THE ASSET — lead the decision and the capture window; one molecule carries the firm.",
        "must_not": "NO portfolio framing; never imply a fallback asset that does not exist.",
    },
    "Diversified Major": {
        "lead": "economics → decision", "wow_prefer": ["cross_signal", "two_dates", "comparable_cliff"],
        "must": "Position THIS asset within the portfolio's cliff sequence (use portfolio_context if present: where "
                "it ranks by revenue-at-risk among the company's at-risk molecules) and frame the defend-vs-harvest "
                "decision by payback; portfolio view then this asset.",
        "must_not": "NO single-drug-collapse framing; never expose the internal segment label to the client; "
                    "never assert a portfolio payback ranking without the portfolio_context numbers to show it.",
    },
}


def _arch_rules(arch_name):
    return ARCHETYPE_RULES.get(arch_name, ARCHETYPE_RULES["Diversified Major"])


def _wow_candidates(dossier):
    """Scan the dossier for the RAW MATERIAL of the four WOW generators and hand the model the candidate
    data + which generator fits — so the WOW lens manufactures ONE exclusive insight grounded in real data,
    not a hallucinated one. Keyed to the ACTUAL dossier shape (exclusivity.single_patent_loe /
    effective_loe, revenue_trajectory.concentration_pct / concentration_scope, erosion.filer_count /
    anchor_musd / retained_by_year). Returns a list of {generator, signal, data_basis} candidates."""
    t = dossier.get("target") or {}
    ero = dossier.get("erosion") or {}
    exc = dossier.get("exclusivity") or {}
    traj = dossier.get("revenue_trajectory") or {}
    comps = dossier.get("competitors") or []
    brand = t.get("brand") or ero.get("molecule") or t.get("molecule") or "this drug"
    modality = (t.get("modality") or ero.get("modality") or "").lower()
    out = []

    def _ym(v):                                              # normalise any date-ish value → 'YYYY-MM' | None
        if isinstance(v, dict):
            return _ym(v.get("date") or v.get("effective_loe"))
        if isinstance(v, str) and re.match(r"\d{4}", v):
            return v[:7]
        return None

    # 1) TWO-DATES — two entry dates the Street collapses into one 'cliff': the bare Orange-Book/patent
    #    expiry vs the settlement-disclosed real generic entry; and the US vs EU cliff lag.
    bare = _ym(exc.get("single_patent_loe"))
    eff = _ym(exc.get("effective_loe") or ero.get("effective_loe"))
    eu = _ym(exc.get("eu_effective_loe") or t.get("eu_effective_loe"))
    if bare and eff and bare != eff:
        out.append({"generator": "two_dates",
                    "signal": f"{brand}'s Orange-Book patent lapses {bare}, yet a disclosed settlement protects it to "
                              f"{eff} — the franchise has a defended runway longer than the bare patent implies. "
                              f"{eff} is the broad-label generic-entry date; treat any narrower pediatric/orphan "
                              f"exclusivity as a secondary floor, NOT the headline runway.",
                    "data_basis": f"the single composition patent the Street watches expires {bare} (FDA Orange Book), "
                                  f"versus the settlement-disclosed generic-entry date of {eff} (the company 10-K) — "
                                  f"the gap between the two is the protected window"})
    if eff and eu and eff != eu:
        out.append({"generator": "two_dates",
                    "signal": f"US generics hit {brand} {eff} but the EU cliff is {eu} — a transatlantic lag that "
                              f"resets the defense calendar by region",
                    "data_basis": f"US generic entry {eff} versus EU generic entry {eu} (company exclusivity disclosure)"})

    # 2) CROSS-SIGNAL — a fork between two signals: a concentration figure booked gross of an alliance, or a
    #    filer count that sets the slope before the patent date does.
    conc = traj.get("concentration_pct")
    scope = (traj.get("concentration_scope") or "").lower()
    n_filers = exc.get("filer_count") or ero.get("filer_count") or \
        (len([c for c in comps if c.get("kind") == "competitor"]) or None)
    if conc and ("overstated" in scope or "gross" in scope or "alliance" in scope):
        out.append({"generator": "cross_signal",
                    "signal": f"{brand}'s reported ~{conc*100:.0f}% revenue concentration is booked gross of its "
                              f"alliance — the true single-filer exposure is materially different",
                    "data_basis": f"the ~{conc*100:.0f}% concentration is measured on a gross alliance basis, which "
                                  f"overstates the company's net single-filer stake"})
    if n_filers and int(n_filers) >= 2:
        out.append({"generator": "cross_signal",
                    "signal": f"{n_filers} filers are already queued against {brand} while it still books growth — "
                              f"the entrant count, not the patent date, sets the erosion slope",
                    "data_basis": f"{n_filers} generic/biosimilar filers already on record (FDA Orange/Purple Book)"})

    # 3) NAMED COMPARABLE-CLIFF — anchor to a real precedent by modality, sharpened with the modelled curve.
    r1 = next((x for x in (ero.get("retained_by_year") or []) if isinstance(x, (int, float))), None)
    rtxt = f"; the modelled curve holds only ~{r1*100:.0f}% of revenue in year one" if r1 is not None else ""
    if modality == "biologic":
        out.append({"generator": "comparable_cliff",
                    "signal": f"Humira's EU biosimilars landed 2018, five years before the US (2023) — the same "
                              f"US/EU lag governs {brand}",
                    "data_basis": f"named precedent: Humira EU-2018 vs US-2023 biosimilar entry{rtxt}"})
    else:
        out.append({"generator": "comparable_cliff",
                    "signal": f"prior small-molecule cliffs (Lipitor, Plavix) shed ~80% of volume inside 12 months; "
                              f"{brand} is modelled on that curve",
                    "data_basis": f"named precedent: the small-molecule generic-erosion benchmark{rtxt}"})

    # NB: we deliberately do NOT manufacture a "synthetic-panel retention delta" dollar — without a real
    # engagement that number is just (revenue × a round %) dressed as proprietary intelligence, which a sharp
    # exec sees through (adversarial-audit finding). The honest per-point economics ($ per retained point =
    # 1% of the cited base) lives in the ECONOMICS section, not as a faux-exclusive WOW.
    return out


def _extract_json(text):
    """Pull the first valid JSON object out of a model response (handles ```json fences,
    leading prose, trailing prose). Returns a dict or None — never raises."""
    if not text:
        return None
    # strip code fences if the model wrapped the JSON
    t = re.sub(r"```(?:json)?", "", text)
    # greedy outer-brace match first (the whole object), then fall back to non-greedy
    for pat in (r"\{.*\}", r"\{.*?\}"):
        m = re.search(pat, t, re.S)
        if not m:
            continue
        try:
            obj = json.loads(m.group(0))
            if isinstance(obj, dict):
                return obj
        except Exception:
            continue
    return None


def _claude(prompt, timeout=220, retries=2):
    """Hardened headless-Claude call: retry on empty stdout / parse-failure / non-dict JSON.
    Returns a validated dict (possibly {} after exhausting retries) — never raises."""
    last = {}
    for attempt in range(retries + 1):
        try:
            r = subprocess.run([CLAUDE, "-p"], input=prompt, capture_output=True,
                               text=True, cwd="/tmp", timeout=timeout)
            obj = _extract_json(r.stdout or "")
            if obj:                       # non-empty dict → success
                return obj
            last = {}
        except subprocess.TimeoutExpired:
            last = {}
        except Exception:
            last = {}
        if attempt < retries:
            # nudge the model to emit clean JSON on the retry
            prompt = prompt + "\n\nIMPORTANT: your previous reply was empty or unparseable. Reply with ONLY a single valid JSON object — no prose, no code fence."
    return last


# The single source of truth for forbidden client-facing tokens. The render sanitizer strips these and the
# check_deck gate FAILS the deck if any survive — so we forbid them at generation time too (cheapest place
# to fix). Matched case-insensitively as substrings against every text/headline/evidence field.
KILL_LIST = [
    "GAP", "CONFIRMED", "ESTIMATED", "confidence", "/100", "source-tier", "source tier",
    "tier 5", "substring-verified", "substring verified", "composite", "subscore", "entry tier",
    "archetype", "playbook", "dossier", "contrarian loop", "agent loop", "rule sets",
    "buying committee", "who to call", "call first", "enter via", "the cliff is coming",
    "inevitable decline", "Para IV",
]
_KILL_LINE = " · ".join(f'"{k}"' for k in KILL_LIST)

_RULES = """HARD RULES (anti-hallucination): every claim cites a specific datum FROM THE DOSSIER — an exact
number+unit, a verbatim quote, a date, or a source id — placed in the 'evidence' field. Zero generic
filler (nothing that would read identically for another drug). This deck is SENT TO the client, so it is
OUTWARD-FACING: it is about THEIR drug and OUR (BehaviorLabs') value. NEVER include internal seller
intelligence — no buying committee, no named executives, no 'who to call / call X first', no entry
tier, no internal rank/composite/tier. If a figure is missing, OMIT it — never invent, and never write the
word for a missing value; say a smaller, fully-supported thing instead.

FORBIDDEN TOKENS — these must NEVER appear in any client-facing text/headline/evidence (a downstream gate
FAILS the deck if any survive, so do not emit them): """ + _KILL_LINE + """, and raw metric ids like "[m:...]".
This is a biologic-aware deck: for a biologic say "aBLA (Purple Book)" / "biosimilar", never "Para IV" /
"Paragraph IV". NEVER name the strategic PROFILE/bucket (Defender / Innovator / Specialist / Acquirer /
Diversified Major / Single-Asset Biotech) in client copy — that is our internal classification; describe the
move ("the play here is…") without ever labelling it ("the Innovator move" / "a Defender play" are leaks).
NEVER print a raw SEC accession number (e.g. 0000318154-26-000010) — cite the filing as "BMS 10-K", not the id.

WRITING RULES (the deck is sent verbatim — it must read as finished, executive-grade prose):
- Every bullet 'text', the bottom_line, and the closing_ask is ONE COMPLETE, self-contained sentence of
  ≤ 20 words. It must end as a finished thought — NEVER trail off, never end on a preposition/article,
  never rely on the reader to complete it. If you can't say it completely in 20 words, say a smaller thing.
- DRUG-SPECIFIC: every bullet must be true of THIS drug and would NOT read identically for another drug —
  name the molecule, a date, a number, a successor, or a rival. A generic sentence is an automatic failure.
- INSIGHT, not recitation: a busy exec already has their own 10-K. Every section must carry a NON-OBVIOUS
  insight — a sharp re-framing, an analogy to a comparable cliff, or a second-order implication — NOT a
  number they can read off their own filing. NEVER restate a 10-K/20-F figure as if it were a finding."""

# The ABSOLUTE manifest of who we are + what we deliver (from the BehaviorLabs launch narrative + platform).
# Used verbatim as ground truth for the "platform" section + to keep the "programs" section accurate.
BL_MANIFEST = """BehaviorLabs (a DataKinetic company) is a WORLD MODEL for life-sciences decision intelligence.
Thesis: lifecycle decisions are made on intelligence that was never designed to stay current — the GROUND
TRUTH GAP, the distance between what leadership decides in the boardroom and what is actually happening in the
field. (Do NOT quote an industry-wide '$300B' TAM in a client deck — it is generic filler; make the gap
concrete to THEIR drug.) We close it with a living, continuously-updating model of the world a
molecule operates in — regulators, payers, competitors, clinicians, patients, market dynamics — grounded in
evidence and updating as signals arrive (not a dashboard, not a data warehouse with a chatbot on top).

The World Model — six interconnected components:
 1. Knowledge Graph — persistent, compounding intelligence; every interaction makes it sharper.
 2. Agent Mesh — specialized agents with a contrarian loop that argue and validate continuously.
 3. BehaviorLabs LLM — a 12-model mixture-of-experts tuned for pharma/device complexity, orchestrating the mesh.
 4. Synthetics Layer — synthetic stakeholders simulated population -> segment -> archetype -> individual
    (synthetic HCPs with real prescribing patterns, payer committees with real formulary priorities, regulatory
    reviewers grounded in precedent, competitors reconstructed from hiring/patent/trial signals) — functional
    simulations you can stress-test messaging or a biosimilar-entry response against BEFORE it reaches the field.
 5. Rules Engine — six rule families (clinical, regulatory, commercial, behavioral, temporal, economic) that keep it honest.
 6. Evidence Engine — verifiable, citable evidence with continuous intelligence processing.
It is lifecycle-aware: the same architecture activates differently by stage. From molecules to medical devices.
Where it proves itself: the rigor is on the table — every figure in this read-out traces to the client's own
primary filings (10-K/20-F product tables, FDA Orange/Purple Book), and the stakes are the client's OWN numbers
(each retained point of their cited base is worth a computable dollar amount). Do NOT claim a specific prior-
engagement dollar result (e.g. a "$340M preserved" or "$1.4M saved" case study) — we cannot substantiate one
here, and the demonstrable proof is the cited rigor + the client's own economics, not an unnamed case study."""


def analyze(dossier, lens, arch=None):
    rules = _arch_rules(arch["name"]) if arch else None
    arch_block = ""
    if rules:
        # Per-archetype adaptation: every lens brief bends to the target's archetype must / must-not.
        arch_block = (f"\nADAPT TO THIS TARGET'S STRATEGIC ARCHETYPE (lead order {rules['lead']}):\n"
                      f" MUST: {rules['must']}\n MUST NOT: {rules['must_not']}\n")
    # WOW lens emits a single insight (headline + data_basis), not a bullet list.
    if lens.get("wow"):
        out_shape = ('{"headline":"<the ONE exclusive insight, ≤20 words, never a 10-K restatement>",'
                     '"generator":"<two_dates|cross_signal|comparable_cliff>",'
                     '"data_basis":"<exact dossier datum / named precedent this insight rests on>",'
                     '"bullets":[{"text":"<one sentence unpacking the insight>","evidence":"<the data_basis>"}]}')
    else:
        out_shape = ('{"headline":"<the one-line finding for this section>",'
                     '"bullets":[{"text":"<sharp, specific, outward-facing point>","evidence":"<the exact dossier datum>"}]} (3-5 bullets)')
    prompt = f"""You are {lens['role']} producing a section of a client intelligence read-out for {dossier['target']['brand']} ({dossier['target']['company']}).
{_RULES}
{arch_block}
YOUR LENS: {lens['brief']}

DOSSIER (JSON):
{json.dumps(dossier)[:60000]}

Output ONLY JSON: {out_shape}."""
    return {"lens": lens["key"], **(_claude(prompt) or {})}


def _wow_lens(arch, dossier):
    """The dedicated WOW lens — manufactures the SINGLE exclusive non-obvious insight that hooks the client
    on first sight, built from the dossier candidates via three grounded generators (TWO-DATES, CROSS-SIGNAL,
    NAMED COMPARABLE-CLIFF ANALOGY), preferring the generators the archetype favours. (A fabricated
    'synthetic-panel number' generator was removed — revenue×% arithmetic is not an exclusive insight.)"""
    rules = _arch_rules(arch["name"])
    cands = _wow_candidates(dossier)
    return {
        "key": "wow", "role": "a contrarian intelligence lead manufacturing the deck's single exclusive insight",
        "brief": "THE WOW — manufacture ONE exclusive, non-obvious insight that hooks this client on first "
                 "sight and that NO competitor read-out would surface. Use EXACTLY ONE of these three "
                 "generators, grounded in the candidate signals below (do not invent data):\n"
                 "  • TWO-DATES — two filing/entry dates the Street never reads together → a migration "
                 "window or a Street mis-anchor (e.g. bare patent expiry vs the disclosed-settlement entry; "
                 "US biosimilar floor vs EU biosimilar timing).\n"
                 "  • CROSS-SIGNAL — a fork between two signals (a filer-count fork; reported concentration "
                 "overstated because alliance revenue is booked gross).\n"
                 "  • NAMED COMPARABLE-CLIFF ANALOGY — anchor to a real, named precedent cliff "
                 "(e.g. Humira EU-2018 vs US-2023).\n"
                 f"This target prefers, in order: {', '.join(rules['wow_prefer'])}.\n"
                 "HARD CONSTRAINTS: the insight ('headline') is ≤ 20 words; is NEVER a restatement of a "
                 "10-K/20-F figure NOR a bare (revenue × percentage) calculation the client could do themselves; "
                 "is specific to THIS molecule; and MUST carry a 'data_basis' string naming the exact dossier "
                 "datum/precedent it rests on. NEVER claim a proprietary 'synthetic-panel' number you cannot "
                 "substantiate. Output a SINGLE insight, not a list.\n\n"
                 "CANDIDATE SIGNALS (pick one generator, build the insight from its data_basis):\n"
                 + json.dumps(cands, indent=1),
        "wow": True,
    }


# Base per-section lens BRIEFS. build_lenses() adapts each to the archetype + injects the WOW lens, then the
# generate() loop runs them. The 'wow' lens replaces the retired 'situation' lens; 'how'/'trust'/'limitations'
# are gone for good — credibility lives in the cited numbers + the single 'reality' slide.
_BASE_LENSES = [
    {"key": "economics", "role": "a cliff economist",
     "brief": "The ECONOMICS / central finding: the revenue at risk, the cited erosion curve, the cost of inaction "
              "in dollars, and what retained points are worth. Make it concrete and their-number. PLACEMENT "
              "(reviewer rule): the generic FILER-COUNT and its erosion-slope consequence belong HERE (more filers "
              "→ a steeper year-one drop on the revenue), as the lost-revenue context — NOT floating in the "
              "competitive section. CONCENTRATION-CAVEAT RULE: if the dossier's concentration_scope says gross / "
              "alliance / overstated, attach the caveat INLINE every time you cite the % (e.g. '30% on a gross "
              "BMS-Pfizer alliance basis'), not only on a later slide — an unqualified headline % misleads. "
              "FILER-NAMING RULE: a filer COUNT is a sourced aggregate, not a roster — write '13 ANDA filers (FDA "
              "Orange Book aggregate count; individual applicants not disclosed at that granularity)'; NAME filers "
              "only if the dossier actually lists them, never imply a nameable list you do not have. "
              "BENCHMARK-DECOUPLING RULE: do NOT causally link the filer COUNT to the modelled year-1 retention % — "
              "the retention figure is a PUBLISHED cross-generic benchmark (labelled ESTIMATED), not a count-specific "
              "number. Write 'a 13-filer ANDA queue signals a multi-source wave; we apply a published ~35% first-year "
              "retention benchmark' — NEVER 'thirteen filers → 35% retention' as if the count produced the number."},
    {"key": "competitive", "role": "a competitive-intelligence analyst",
     "brief": "The COMPETITIVE LANDSCAPE: the successor (their own pipeline), the GENUINE emerging rival "
              "molecules, and the generic/biosimilar threat — modality-correct (biosimilars+Purple Book for "
              "biologics, generics+Orange Book for small molecules). Feature ONLY real emerging threats: "
              "EXCLUDE the index drug's own combination/backbone partners (e.g. a CTLA-4 co-administered with a "
              "PD-1), already-MARKETED agents mislabeled as pipeline, and rows whose 'sponsor' is a "
              "biosimilar/generic developer dressed up as a branded Phase-3 rival. If the dossier's competitor "
              "rows look mis-sourced (a marketed drug tagged Phase 3, a wrong sponsor), say the threat is the "
              "biosimilar/generic wave rather than parroting a bad row — never present a competitor you can't stand "
              "behind. SPECIFICITY (reviewer rule): where the dossier names the actual filers/rival sponsors "
              "(the competitors array, biosim_dev sponsors), NAME them — 'Sandoz, Samsung Bioepis, Biocon, Formycon' "
              "beats 'ten filers'; specificity is credibility. Do NOT carry the bare filer-COUNT + its slope here — "
              "that lives on the economics slide. RULE — only name a rival/successor MOLECULE that is grounded in the "
              "'competitors' array OR a sourced SWOT/threat entry); if the only entry is a generic/biosimilar wave, "
              "say EXACTLY that — do not invent threats. NO-FALSE-NEGATIVE RULE (absolute): NEVER write 'no branded "
              "rival', 'no branded molecule threatens', 'the copy is the competition', or 'every challenger is a "
              "generic' — these absolute denials are credibility-killers a pharma reader instantly catches. Before "
              "you frame the threat, CHECK BOTH the 'competitors' array AND the SWOT 'T' (threats) text: if EITHER "
              "names a branded rival molecule (a Ph2/Ph3 entrant, an in-class branded competitor), you MUST "
              "acknowledge and NAME it (molecule · sponsor · phase) — even if its MoA is blank. Frame the generic "
              "queue as the NEAR-TERM threat WITHOUT denying branded competition. Only when BOTH the competitors "
              "array and the SWOT threats genuinely name zero branded rival may you note the absence — and then say "
              "'no NEW branded entrant disclosed', never the absolute 'no rival'. SUCCESSOR-DIRECTION RULE: a 'successor' must be a NEWER "
              "molecule than the index drug. If the dossier labels an OLDER or already-generic molecule as a "
              "'successor' or 'replacement' (e.g. the index drug's OWN predecessor — a classic data error: Rexulti "
              "succeeded Abilify/aripiprazole, NOT the reverse), do NOT present it as a successor; say there is no "
              "disclosed in-house successor and the near-term lever is defense. "
              "JV-OWNERSHIP RULE (absolute): if the successor row marks it co-developed / a JV (relevance contains "
              "'co-developed' or '(JV)', or sponsor_role is 'collaborator'), the company does NOT wholly own it — "
              "frame it as their CO-DEVELOPED (named JV-partner) successor and NEVER write 'in-house', 'internally', "
              "or 'capture the migrating base internally'. The migration still beats losing the base to a generic, but "
              "the retained value is shared in the JV — say so, do not imply sole ownership. "
              "SUCCESSOR-CLASS RULE: if the successor is a DIFFERENT mechanistic class than the index drug (e.g. a "
              "Factor XIa successor to a Factor-Xa franchise), do NOT frame it as a same-class drop-in 'patient swap' — "
              "it is a next-generation CLASS TRANSITION, and a clinical reader catches an unstated class jump instantly. "
              "Name the successor's class ONLY when the dossier sources its MoA; otherwise call it 'the next-generation "
              "successor' WITHOUT asserting a class, and never extend the index drug's class label (e.g. a 'Factor Xa "
              "formulary committee') over a successor of a different class."},
    {"key": "decision", "role": "a chief-strategy advisor to this company",
     "brief": "THE DECISION this company faces at this cliff — the SINGLE strategic question its ARCHETYPE must "
              "answer, framed in THEIR numbers, not a 10-K restatement. Use the dossier's archetype_playbook "
              "(hook/thesis/approach) + the cliff/erosion/successor data. The crux differs by archetype: a "
              "DEFENDER's question is how much of the franchise to keep and how (share-retention vs the erosion "
              "slope); an INNOVATOR's is how to land the successor ahead of consensus; an ACQUIRER's is buy-vs- "
              "build (defend in-house vs in-license); a SPECIALIST's is how to defend the one asset that is the "
              "whole company; a DIVERSIFIED MAJOR's is which cliffs to defend first. State the decision, the "
              "stakes in dollars (revenue at risk, value of each retained point), the WINDOW (months to the "
              "settlement-dated entry), and the cost of getting it wrong. One sharp, non-obvious framing. "
              "M&A-STATE RULE (absolute): if the dossier's triggers carry a CONFIRMED acquisition / merger-"
              "agreement of THIS company (kind=='acquisition', e.g. a signed take-private at $X/share), that is "
              "the THESIS-ALTERING fact — say so plainly: the asset is changing hands, so the defend-the-base "
              "decision now belongs to the ACQUIRER's diligence, not a standalone company's survival. NEVER frame "
              "the cliff as 'existential to a standalone {company}' when a signed acquisition exists — that is "
              "materially false and a buyer catches it instantly. Surface the acquisition + its terms."},
    {"key": "platform", "role": "the BehaviorLabs platform lead",
     "brief": "WHO BEHAVIORLABS IS — the World Model (a PLATFORM, not a one-off report). The deck ALREADY shows "
              "all six components as a visual strip, so do NOT re-list all six in prose (that recites generic "
              "plumbing). Give AT MOST 3 bullets, EACH drug-specific and each one cut if it would read identically "
              "for another molecule:\n"
              "  (1) the GROUND TRUTH GAP as a CONCRETE QUESTION about THIS drug — never 'we close the distance "
              "between the boardroom and the field' (generic); make it real (e.g. 'which accounts do the [N] filers "
              "take first, and which prescribers switch the week generics list?').\n"
              "  (2) the ONE component most decisive for THIS drug's decision (usually the Synthetics Layer) — name "
              "this molecule's REAL prescriber type + its actual drug-class formulary committee + the exact "
              "biosimilar/generic response being stress-tested.\n"
              "  (3) why a LIVING model beats a one-off report for THIS specific cliff (tie to its dated entry / "
              "filer count / successor).\n"
              "NEVER use the generic '$300B of life-sciences revenue' TAM line, and cite NO dollar 'case study' "
              "proof. FALSIFIABLE-CLAIM RULE: make each of the ≤3 bullets something a skeptical buyer could check — "
              "NEVER lead with an unverifiable internal count or label ('12-model mixture-of-experts', 'six rule "
              "families', 'Agent Mesh') as if the number were proof; a claim with nothing to verify makes a pharma "
              "buyer tune out. Tie each capability to what it DOES for THIS drug, not to how many parts it has. "
              "Ground every word in the MANIFEST — invent nothing.\n\nMANIFEST:\n" + BL_MANIFEST},
    {"key": "programs", "role": "a BehaviorLabs solutions architect",
     "brief": "WHAT WE'D DO — the archetype-specific PLAY that answers the DECISION above, in three moves: "
              "(1) map the top lifecycle-fit BehaviorLabs programs (from capability_match, in the platform's "
              "real language — Synthetics Layer simulations, Evidence Engine, Agent Mesh war-games, Rules Engine) "
              "to THIS drug's specific pain — name the programs AND the specific thing they act on for this "
              "molecule (its real rivals, segments, dates, successor); (2) make the value CONCRETE AND HONEST — "
              "the proof is the rigor already on the table (every figure traces to the client's own filings) plus "
              "THIS drug's own economics (each retained point of its cited base is worth $X) — NEVER cite an "
              "unnamed prior 'engagement' or a specific dollar case study ($340M, $1.4M, etc.) we cannot "
              "substantiate; (3) end with the CONCRETE FIRST MOVE, written for THIS engagement and naming this "
              "drug's actual specifics (the real filer count, the real successor, the dated entry, the real "
              "prescriber segments) — do NOT copy a generic example verbatim; a first move that would read "
              "identically for another drug is a failure. No invented services, no internal who-to-call.\n\n"
              "MANIFEST:\n" + BL_MANIFEST},
    {"key": "reality", "role": "the lead analyst, being candid with the client",
     "brief": "WHAT THIS IS AND ISN'T — in plain, client-respecting language. ABSOLUTELY NO internal jargon: "
              "never 'source tier 5/5', never a '92/100 confidence' score, never 'adversarial agent loop' or "
              "'six rule sets'. Make 3-4 honest points a sharp exec respects: every figure traces to a PRIMARY "
              "filing (the 10-K/20-F product table, the FDA Orange/Purple Book); we date competitive entry by the "
              "DISCLOSED SETTLEMENT, not the earlier bare patent expiry; the erosion curve is a clearly-LABELLED "
              "benchmark estimate, not a guarantee; and the genuine GAPs are NAMED not invented (e.g. EU "
              "biosimilar timing, addressable-population epidemiology) — including, where it applies, that "
              "alliance revenue booked gross overstates single-filer concentration. This candor is the point — "
              "ONE slide."},
]

# The EXACT, ordered set of sections the final deck emits — the shared deck contract. The synthesis emits
# these 'section' tags, render whitelists them, the gate expects them. 'wow' is the new lead; the OLD
# 'situation'/'how'/'trust'/'limitations' sections are RETIRED (never emitted, never rendered).
CONTRACT_SECTIONS = ["wow", "economics", "competitive", "decision", "platform", "programs", "reality"]


def build_lenses(arch, dossier):
    """Return the per-target lens set: the dedicated WOW lens first, then the base lenses, all ordered to the
    deck CONTRACT and each adapted to the target's archetype inside analyze()."""
    by_key = {l["key"]: l for l in _BASE_LENSES}
    by_key["wow"] = _wow_lens(arch, dossier)
    return [by_key[k] for k in CONTRACT_SECTIONS]


DECK_INSTRUCTION = """Assemble the CLIENT deck as an INTELLIGENCE READ-OUT (modelled on a strong outward-facing
client deck), with the EMPHASIS tilted to the company's strategic archetype but this CONSTANT structure:
 1. INTRO  — set intro.headline (the single most important finding, one line) + intro.key_stats (3 short
    'value/label' pairs from cited data: revenue at risk, time-to-cliff, concentration).
    CLARITY (reviewer rule): every key_stat LABEL must name its subject so the number is unambiguous on
    first read — a concentration stat reads "{brand} = {N}% of all {company} revenue" (NOT a bare
    "{N}% of ${total}M", which a reader can't decode). A stat that needs decoding is a failure.
    CRITICAL — for a BIOLOGIC whose cliff date is a BPCIA floor, do NOT headline the bare month-count as
    'the cliff': that floor is only the EARLIEST a biosimilar may be APPROVED, and real US market entry
    typically lags ~2 years (patents/settlements). Lead with the revenue-at-risk and the eroding-franchise
    reality; label any floor date 'earliest biosimilar eligibility (~2y to likely entry)'. Leading with a
    date you elsewhere disclaim destroys credibility. NEVER headline a chart that is empty — if the erosion
    curve is missing, build the economics on the cited revenue + the benchmark, not a 'slope' you cannot draw.
 2. opening_quote — ONLY a real verbatim management/earnings SENTENCE from the dossier's earnings data
    (earnings.management_quotes / loe_commentary). If the dossier has no such sentence, LEAVE IT EMPTY
    ({"quote":"","attribution":""}). NEVER substitute a revenue-table row, a string of figures/percentages,
    a product-line number dump, or a fabricated sentence — an opening "quote" made of numbers is an automatic
    failure. A missing quote is fine; a fake one is not.
    RELEVANCE + COHERENCE (reviewer rules): a quote earns the slide ONLY if it drives URGENCY — the company's
    own words about the cliff, the imperative to innovate, or to get to market faster / more competitively.
    A bland "we had a good quarter" pleasantry does NOT — prefer EMPTY over bland. Pick from the dossier's
    management_quotes/strategic_priorities/challenges the one that most directly sets up THIS drug's cliff,
    and make sure the deck names the SAME dated horizon as the quote (the cliff year) so the quote and the
    following slide cohere — never a free-floating quote.
 3. slides[] — EXACTLY these 7 sections IN THIS ORDER, each tagged with 'section' (one slide each, every
    one drug-specific and substantive — no generic filler). Use these EXACT section tags, no others:
    - section 'wow'         : the SINGLE exclusive non-obvious insight that hooks the client on first sight
                              (built by the WOW lens; ≤20 words; never a 10-K restatement; carries its evidence)
    - section 'economics'   : the cost of inaction — the erosion finding + what each retained point is worth
    - section 'competitive' : the successor + genuine rivals + the biosimilar/generic wave (modality-correct)
    - section 'decision'    : THE strategic question this archetype must answer, in their numbers + the window
    - section 'platform'    : who BehaviorLabs is — the World Model + the Ground Truth Gap, tied to that decision
    - section 'programs'    : the archetype PLAY — the BL programs that move the decision, the proof, the first move
    - section 'reality'     : what this is and isn't — the honest, plain-language disclosures (ONE slide)
 4. bottom_line — the one-paragraph takeaway.
 5. closing_ask — a working-session ask (NEVER names the client's executives).
 6. credibility_line — the anti-hallucination one-liner.
 7. proof_points — OPTIONAL, and ONLY for REAL, citable prior engagements present in the dossier. Each is
    {"claim": "<an anonymised, real result>", "source": "<the citation>"}. If the dossier has NO real,
    citable engagement evidence, return an EMPTY array — NEVER invent a client or a "$X preserved" figure
    (the removed-$340M rule). The renderer falls back to the genuine methodology proof when this is empty.
The OLD sections 'situation', 'how', 'trust', 'limitations' are RETIRED — never emit them. Credibility is
proven by the cited numbers in EVERY slide and summed up plainly in the single 'reality' slide.

FORBIDDEN TOKENS — these must NEVER appear in any slide title/kicker/bullet/evidence, the bottom_line, the
closing_ask, the credibility_line, or the intro (a downstream gate FAILS the deck on any survivor): """ + _KILL_LINE + """,
and raw metric ids like "[m:...]". Never put internal methodology jargon (source tiers, confidence scores,
agent loops, rule sets, segment labels) in front of the client.

VERBATIM-ID RULE — any identifier you cite (an NCT trial id, a patent number, an SEC accession) MUST be
copied CHARACTER-FOR-CHARACTER from the dossier. NEVER compose, guess, round, or alter one digit — a
transposed trial id (e.g. NCT07532943 when the dossier says NCT07533942) is a fabrication. If you are not
copying an id exactly from the dossier, omit it. (The renderer strips any NCT id not present in the dossier.)

Each slide: a title (an assertion the slide proves), a short kicker, an optional headline_metric, and 2-4
bullets each with its evidence. Every bullet must be DRUG-SPECIFIC — it would NOT read identically for
another drug. Zero internal sales content. Adapt the FRAMING to the archetype below."""


def _has_kill_token(text):
    """Deterministic kill-list match. 'GAP' is matched as a whole upper-case token (so 'gap year' prose is
    fine but the leaked status literal GAP is caught); the rest are case-insensitive substrings."""
    if not text:
        return None
    low = text.lower()
    for k in KILL_LIST:
        if k == "GAP":
            if re.search(r"\bGAP\b", text):
                return k
        elif k.lower() in low:
            return k
    if re.search(r"\[m:[^\]]+\]", text):
        return "[m:...]"
    return None


def _bullet_is_generic(b):
    """A bullet is generic/weak if it has no evidence, or neither the text nor the evidence carries a
    drug-specific anchor (a digit, $, %, a date, or a capitalised proper noun beyond the first word)."""
    txt = (b.get("text") or "").strip()
    ev = (b.get("evidence") or "").strip()
    if not txt or not ev:
        return True
    blob = f"{txt} {ev}"
    if re.search(r"\d|\$|%", blob):
        return False
    # a proper noun (a non-leading capitalised word) is an acceptable drug-specific anchor (brand/molecule/rival)
    if re.search(r"\S+\s+[A-Z][a-zA-Z]{2,}", blob):
        return False
    return True


def red_team(analyses, dossier):
    """ADVERSARIAL RED-TEAM PASS — runs AFTER the per-lens analyze and BEFORE synthesize. It (1) strips any
    bullet that is generic, restates a 10-K figure, or carries a KILL_LIST token; (2) flags a weak WOW
    insight; and (3) asks an adversarial agent to do the same judgement call the deterministic pass can't.
    Deterministic scrub first (never trusts the model to catch everything), then an LLM red-team for nuance."""
    cleaned = []
    for a in analyses:
        bullets = []
        for b in (a.get("bullets") or []):
            if _has_kill_token(b.get("text")) or _has_kill_token(b.get("evidence")):
                continue                                  # forbidden token → strip
            if _bullet_is_generic(b):
                continue                                  # generic / no-evidence → strip
            bullets.append(b)
        a = {**a, "bullets": bullets}
        if a.get("lens") == "wow":
            hl = a.get("headline") or ""
            wc = len(hl.split())
            a["wow_weak"] = (not hl) or wc > 20 or (not a.get("data_basis")) or bool(_has_kill_token(hl))
        cleaned.append(a)

    # Adversarial LLM pass: catch 10-K read-back and generic-but-anchored filler the regex can't judge.
    prompt = f"""You are an adversarial RED-TEAM reviewer of a client intelligence read-out for {dossier['target']['brand']}.
Your ONLY job is to DELETE weak material — you add nothing. DELETE any bullet that: (a) merely restates a
figure the client can read off their own 10-K/20-F (a read-back, not a finding); (b) is generic (would read
identically for another drug); or (c) contains any forbidden token ({_KILL_LINE}, or a raw [m:...] id). For
the 'wow' lens, set wow_ok=false if the headline restates a 10-K figure, exceeds 20 words, or lacks a data_basis.
Return ONLY the SURVIVING content, same shape, plus a top-level "wow_ok" boolean.

SECTIONS (JSON):
{json.dumps(cleaned)[:45000]}

Output ONLY JSON: {{"sections":[{{"lens":"","headline":"","data_basis":"","bullets":[{{"text":"","evidence":""}}]}}],"wow_ok":true}}"""
    rt = _claude(prompt, timeout=240)
    rt_sections = rt.get("sections") if isinstance(rt, dict) else None
    if rt_sections:
        by_lens = {s.get("lens"): s for s in rt_sections if s.get("lens")}
        out = []
        for a in cleaned:
            s = by_lens.get(a.get("lens"))
            if s and s.get("bullets"):
                merged = {**a, "headline": s.get("headline") or a.get("headline"),
                          "bullets": [b for b in s["bullets"] if not (_has_kill_token(b.get("text")) or _has_kill_token(b.get("evidence")))]}
                if a.get("lens") == "wow":
                    merged["wow_weak"] = a.get("wow_weak") or (rt.get("wow_ok") is False)
                out.append(merged)
            elif a.get("bullets") or a.get("lens") == "wow":
                out.append(a)        # red-team gave nothing usable → keep the det-scrubbed original
        cleaned = out
    return [a for a in cleaned if a.get("bullets") or a.get("lens") == "wow"]


def synthesize(dossier, analyses, arch):
    t = dossier["target"]
    schema = """{"deck_title":"","intro":{"headline":"","key_stats":[{"value":"","label":""}]},"opening_quote":{"quote":"","attribution":""},"slides":[{"section":"","title":"","kicker":"","headline_metric":"","bullets":[{"text":"","evidence":""}]}],"bottom_line":"","closing_ask":"","credibility_line":"","proof_points":[]}"""
    prompt = f"""You are the master strategist assembling the final CLIENT deck for {t['brand']} ({t['company']}).
{_RULES}

ARCHETYPE (tilt the emphasis to this, keep the structure): {arch['name']} — frame: "{arch.get('hook') or arch.get('thesis')}". {arch.get('approach','')}

{DECK_INSTRUCTION}

WHO WE ARE (use verbatim for the 'platform' section; keep 'programs' consistent with it — do not invent capabilities):
{BL_MANIFEST}

SECTION FINDINGS (from the analysts):
{json.dumps(analyses)[:40000]}

DOSSIER (for any figure you cite):
{json.dumps(dossier)[:30000]}

Output ONLY JSON matching this shape (no prose, no code fence):
{schema}"""
    return _claude(prompt, timeout=300)


def _finalize_deck(deck_spec, dossier):
    """Deterministic post-synthesis corrections — the LLM is NOT trusted on these (adversarial deck audit):
    1. opening_quote MUST pass the renderer's is_urgent_quote gate, else the quote slide silently drops
       (the reviewer's #2/#3 comments). Pick the verbatim management/earnings sentence that drives cliff
       urgency or names a horizon near the LOE, preferring a dated one; leave empty only if none qualifies.
    2. Successor JV honesty (#30): a co-developed (J&J/Janssen JV) successor must NEVER read 'in-house' /
       'internally' / 'capture the base internally' — rewrite to the co-developed framing across the deck."""
    from . import render_agentic_deck as R
    t = dossier.get("target") or {}
    exc = dossier.get("exclusivity") or {}
    ero = dossier.get("erosion") or {}
    loe_date = exc.get("effective_loe") or ero.get("effective_loe") or ""
    earn = dossier.get("earnings") or {}
    company = t.get("company", "")
    period = earn.get("period") or "earnings"
    _attr = f"{company} — {period} earnings"   # more specific than a bare '(Q1 2026)' (audit: attribute properly)
    cands = [(q.get("quote", ""), (f"{q.get('speaker')} — {period} earnings" if q.get("speaker") else _attr)) for q in (earn.get("management_quotes") or [])]
    cands += [(q.get("quote", ""), _attr) for q in (earn.get("strategic_priorities") or [])]
    cands += [(q.get("quote", ""), _attr) for q in (earn.get("challenges") or [])]
    loe_c = earn.get("loe_commentary") or {}
    if isinstance(loe_c, dict) and loe_c.get("quote"):
        cands.append((loe_c["quote"], f"{company} ({period})"))
    cur = (deck_spec.get("opening_quote") or {}).get("quote", "")
    if not (cur and R.is_urgent_quote(cur, loe_date) and R.is_real_quote(cur)):
        urgent = [(q, a) for q, a in cands if q and R.is_real_quote(q) and R.is_urgent_quote(q, loe_date)]
        dated = [(q, a) for q, a in urgent if re.search(r"\b20\d\d\b|2030s", q)]
        if (dated or urgent):
            q, a = (dated or urgent)[0]
            deck_spec["opening_quote"] = {"quote": q, "attribution": a}
    # successor JV honesty — rewrite in-house / internally framing when the successor is a co-dev JV
    succ = [c for c in (dossier.get("competitors") or []) if c.get("kind") == "successor"]
    jv = next((s for s in succ if "jv" in (s.get("relevance", "") or "").lower()
               or (s.get("sponsor_role") or "").lower() == "collaborator"), None)
    if jv:
        def _fix(s):
            if not isinstance(s, str):
                return s
            s = re.sub(r"\bin[- ]house\b", "co-developed", s, flags=re.I)
            s = re.sub(r"\b(capture[^.]*?base[^.]*?)\binternally\b", r"\1into your co-developed successor", s, flags=re.I)
            s = re.sub(r"\binternally\b", "into your co-developed successor", s, flags=re.I)
            return s
        if isinstance(deck_spec.get("wow"), dict):
            for k in ("insight", "data_basis"):
                deck_spec["wow"][k] = _fix(deck_spec["wow"].get(k, ""))
        for sl in deck_spec.get("slides", []):
            sl["title"] = _fix(sl.get("title", ""))
            for b in sl.get("bullets", []):
                if isinstance(b, dict):
                    b["text"], b["evidence"] = _fix(b.get("text", "")), _fix(b.get("evidence", ""))
        for k in ("bottom_line", "closing_ask"):
            deck_spec[k] = _fix(deck_spec.get(k, ""))
        if isinstance(deck_spec.get("intro"), dict):
            deck_spec["intro"]["headline"] = _fix(deck_spec["intro"].get("headline", ""))
    # 3. proof_points — populate from the curated (number-free, anonymised) capability proofs so the deck
    #    JSON record MATCHES the rendered credibility slide (the render already falls back to these; this
    #    keeps the stored record honest about what the client sees). Never a fabricated metric/client name.
    if not deck_spec.get("proof_points") and hasattr(R, "_curated_proofs"):
        sector = "device" if "device" in (t.get("modality", "") or "").lower() else "pharma"
        curated = R._curated_proofs(sector) or []
        if curated:
            deck_spec["proof_points"] = curated[:3]
    # 4. concentration caveat EVERYWHERE — the data flags the X% as overstated (gross alliance); a deck that
    #    runs it flat on the cover/decision and walks it back on the reality slide is a credibility own-goal.
    #    Attach the caveat inline at every concentration mention, not just one slide (audit: my old #1 note).
    traj = dossier.get("revenue_trajectory") or {}
    scope = (traj.get("concentration_scope") or "").lower()
    if any(w in scope for w in ("overstated", "gross", "alliance")):
        _conc_rx = re.compile(r"((?:~?\d{1,2}%|nearly a third)\b[^.]*?\brevenue\b)", re.I)

        def _conc(s):
            if not isinstance(s, str) or "alliance" in s.lower():
                return s
            return _conc_rx.sub(lambda mo: mo.group(1) + " (gross-alliance basis)", s, count=1)

        if isinstance(deck_spec.get("intro"), dict):
            deck_spec["intro"]["headline"] = _conc(deck_spec["intro"].get("headline", ""))
            for ks in deck_spec["intro"].get("key_stats", []):
                if isinstance(ks, dict):
                    ks["label"] = _conc(ks.get("label", ""))
        if isinstance(deck_spec.get("wow"), dict):
            deck_spec["wow"]["insight"] = _conc(deck_spec["wow"].get("insight", ""))
        for sl in deck_spec.get("slides", []):
            for b in sl.get("bullets", []):
                if isinstance(b, dict):
                    b["text"] = _conc(b.get("text", ""))
    # 5. M&A STATE — a CONFIRMED, why-now acquisition of THIS company is the most material fact in the data.
    #    The lens rule is non-deterministic (a regen can silently drop it), so ENFORCE it: if the synthesized
    #    deck never mentions the signed deal, inject it into the bottom line + the decision slide so the deck
    #    can never pitch a standalone multi-month defense while a binding acquisition exists (audit).
    acq = next((t for t in (dossier.get("triggers") or [])
                if t.get("kind") == "acquisition" and t.get("why_now") and t.get("summary")), None)
    if acq and not re.search(r"acqui|merger|per share|take[- ]private|tender offer", json.dumps(deck_spec), re.I):
        note = acq["summary"]
        deck_spec["bottom_line"] = f"{note}. " + (deck_spec.get("bottom_line") or "")
        for sl in deck_spec.get("slides", []):
            if (sl.get("section") or "") == "decision":
                sl.setdefault("bullets", []).insert(0, {"text": note, "evidence": acq.get("source", "")})
                break
    return deck_spec


def generate(target_id, render=True):
    dossier = build_dossier(target_id)
    if not dossier:
        return None
    arch = _archetype(dossier)
    lenses = build_lenses(arch, dossier)
    # save the dossier so the renderer can draw its charts from cited data
    dpath = f"/tmp/dossier_{target_id}.json"
    open(dpath, "w").write(json.dumps(dossier, indent=1))
    print(f"agentic_deck[{target_id}]: {arch['name']} · analyzing {len(lenses)} lenses (WOW-led)…", flush=True)
    with cf.ThreadPoolExecutor(max_workers=5) as ex:
        analyses = [a for a in ex.map(lambda l: analyze(dossier, l, arch), lenses)
                    if a.get("bullets") or a.get("lens") == "wow"]
    # ADVERSARIAL RED-TEAM — strip generic / 10-K-restating / kill-list bullets, flag a weak WOW, before synth.
    analyses = red_team(analyses, dossier)
    wow = next((a for a in analyses if a.get("lens") == "wow"), None)
    if wow and wow.get("wow_weak"):
        print("  red-team flagged the WOW insight as weak (kept, but flagged).", flush=True)
    print(f"  synthesizing the deck from {len(analyses)} red-teamed sections…", flush=True)
    deck_spec = synthesize(dossier, analyses, arch)
    if not deck_spec.get("slides"):
        print("  synthesis returned no slides — aborting (no fabricated deck).")
        return None
    # Graft the red-teamed WOW insight onto the deck as a top-level object DETERMINISTICALLY — the render
    # hero (HTML + PPTX) reads deck["wow"].{insight,data_basis,mechanism}; never trust the synthesizer to
    # copy it through. This guarantees the exclusive hook is the hero line, not an empty panel.
    if wow and wow.get("headline"):
        deck_spec["wow"] = {"insight": wow.get("headline", ""), "data_basis": wow.get("data_basis", ""),
                            "mechanism": (wow.get("generator") or "").replace("_", "-")}
    deck_spec = _finalize_deck(deck_spec, dossier)   # deterministic: urgent opening_quote + JV-successor honesty
    result = {"deck": deck_spec, "archetype": arch["name"]}
    out_json = _ao() / "decks" / f"AGENTIC_{target_id}.json"
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(result, indent=1))
    if render:
        from . import render_agentic_deck as R
        html = R.render(result, dossier, t_brand=dossier["target"]["brand"], company=dossier["target"]["company"])
        out_html = _ao() / "decks" / f"AGENTIC_{target_id}.html"
        out_html.write_text(html)
        print(f"  deck → {out_html.relative_to(L.PROJECT)} ({html.count('<section')} slides · {arch['name']})")
        return str(out_html)
    return str(out_json)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: agentic_deck.py <target_id>")
        raise SystemExit(1)
    raise SystemExit(0 if generate(sys.argv[1]) else 1)
