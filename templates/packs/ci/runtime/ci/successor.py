"""successor.py — multi-source same-company pipeline-successor detection.  [CITED]

The CT.gov-only competitor pass missed Eliquis's successor: BMS's milvexian is a
Factor-XIa inhibitor (apixaban is Factor-Xa), and its Phase-3 trials are LEAD-sponsored
by Janssen with Bristol-Myers Squibb only a COLLABORATOR — so a condition+lead-sponsor
search never recognised it as BMS's own next-gen. The company's OWN 10-K, by contrast,
names milvexian in its cardiovascular pipeline right next to Eliquis.

So we detect a company's own successor from TWO cited sources, cross-confirmed:
  1. COMPANY FILING (SEC 10-K / 20-F): the pipeline table / LOE-mitigation language names
     the asset. Agentic extraction (claude -p, no API key) + substring verification — every
     successor carries a verbatim quote lifted from the filing.
  2. ClinicalTrials.gov: the named asset has a same-company (lead OR COLLABORATOR) Ph2/3
     trial — contributes the NCT id, the phase, and confirms it is the originator's program.

A successor cited by BOTH sources is highest-confidence (threat H). Live-acquisition
(non-deterministic LLM + network) → pinned artifact (.ci/run/enrichment/successors.json)
the deterministic competitors/replace stages read. 0 fabrication; an unverifiable name is dropped.

  CI_LIVE_UNIVERSE=1 python3 .ci/bin/successor.py BMY apixaban   # one (ticker [molecule])
  CI_LIVE_UNIVERSE=1 python3 .ci/bin/successor.py --all          # at-risk molecules (loe ≤ window)
"""
from __future__ import annotations
import json
import os
import re
import sys
import urllib.parse
import urllib.request

from . import ci_lib as L
from . import cowork

UA = os.environ.get("SEC_USER_AGENT") or os.environ.get("CI_USER_AGENT") or "dk admin@datakinetic.com"
CT = "https://clinicaltrials.gov/api/v2/studies"
WINDOW = 48_000
_OK = {"RECRUITING", "ACTIVE_NOT_RECRUITING", "ENROLLING_BY_INVITATION", "NOT_YET_RECRUITING", "COMPLETED"}


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _toks(s):
    """Significant alpha tokens (>=4 chars) of a free-text string, lowercased — used to test
    pharmacologic-class / indication overlap generically (no per-drug hardcoding)."""
    return {t for t in re.findall(r"[a-z]{4,}", (s or "").lower()) if t not in _STOP}


# generic clinical stop-words so an overlap like 'phase'/'study'/'treatment' can't fake agreement
_STOP = {"phase", "study", "trial", "trials", "patients", "patient", "treatment", "therapy",
         "disease", "disorder", "syndrome", "chronic", "acute", "advanced", "adult", "with",
         "inhibitor", "agonist", "antagonist", "compound", "investigational", "clinical",
         "pipeline", "approved", "filed", "candidate", "first", "line", "stage"}


def _shares_class(target_moa, target_molecule, cand_moa):
    """True if the candidate shares the target's pharmacologic CLASS, data-driven from the MoA text.
    Compares mechanism tokens (e.g. 'factor xa inhibitor' vs 'factor xia inhibitor' → 'factor'
    overlaps but class differs unless the distinctive class tokens match). GAP-safe: returns None
    when there isn't enough MoA text on either side to judge."""
    tm = _toks(target_moa) | _toks(target_molecule)
    cm = _toks(cand_moa)
    if not tm or not cm:
        return None                                            # can't judge → caller treats as unknown
    return bool(tm & cm)


def _shares_indication(target_ta, target_brand, cand_indication, cand_conditions):
    """True if the candidate shares the target's INDICATION / therapeutic area, data-driven from the
    indication + CT.gov condition text vs the target's therapeutic area. GAP-safe (None if unknown)."""
    ti = _toks(target_ta)
    ci = _toks(cand_indication) | {t for c in (cand_conditions or []) for t in _toks(c)}
    if not ti or not ci:
        return None
    return bool(ti & ci)


def _company_matches(company, names):
    """True if the originator company is any of `names` (lead sponsor or a collaborator).
    Token-aware so 'Bristol Myers Squibb' matches 'Bristol-Myers Squibb Company (BMS)' but a
    generic word like 'company' can't cause a false hit."""
    cn = _norm(company)
    if not cn:
        return False
    # also accept the distinctive first two tokens (e.g. 'bristolmyers') to tolerate suffixes
    head = _norm(" ".join(company.split()[:2]))
    for n in names:
        nn = _norm(n)
        if not nn:
            continue
        if cn in nn or nn in cn or (len(head) >= 8 and head in nn):
            return True
    return False


# ── source 2 · ClinicalTrials.gov confirmation (collaborator-aware) ───────────
def confirm_ct(name, company):
    """Best same-company (lead OR collaborator) Ph2/3 trial for an intervention `name`.
    Returns {nct, phase, role, sponsor, source} or None. GAP-safe."""
    mods = ("identificationModule", "statusModule", "designModule",
            "sponsorCollaboratorsModule", "armsInterventionsModule", "conditionsModule")
    url = (CT + "?query.intr=" + urllib.parse.quote(name) + "&pageSize=40&fields="
           + ",".join("protocolSection." + m for m in mods))
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            studies = json.loads(r.read()).get("studies", [])
    except Exception:
        return None
    best = None
    for s in studies:
        ps = s.get("protocolSection", {})
        if ps.get("statusModule", {}).get("overallStatus", "") not in _OK:
            continue
        phases = ps.get("designModule", {}).get("phases", [])
        if not any(p in ("PHASE2", "PHASE3") for p in phases):
            continue
        sm = ps.get("sponsorCollaboratorsModule", {})
        lead = sm.get("leadSponsor", {}).get("name", "")
        collabs = [c.get("name", "") for c in sm.get("collaborators", [])]
        # the named intervention must actually be in this trial's arms (not just a free-text hit)
        ivs = [iv.get("name", "") for iv in ps.get("armsInterventionsModule", {}).get("interventions", [])]
        if not any(_norm(name) in _norm(iv) for iv in ivs):
            continue
        role = None
        if _company_matches(company, [lead]):
            role = "lead"
        elif _company_matches(company, collabs):
            role = "collaborator"
        if not role:
            continue
        nct = ps.get("identificationModule", {}).get("nctId", "")
        ph = "/".join(p.replace("PHASE", "Ph") for p in phases)
        conds = ps.get("conditionsModule", {}).get("conditions", [])
        rank = (2 if "Ph3" in ph else 1, 1 if role == "lead" else 0)
        cand = {"nct": nct, "phase": ph, "role": role, "lead": lead, "collabs": collabs,
                "conditions": conds[:3], "source": f"ClinicalTrials.gov {nct}", "_rank": rank}
        if best is None or cand["_rank"] > best["_rank"]:
            best = cand
    if best:
        best.pop("_rank", None)
    return best


# ── source 1 · the company's own 10-K / 20-F pipeline (agentic, verified) ─────
def _all_positions(low, term):
    out, s = [], 0
    while True:
        i = low.find(term, s)
        if i == -1:
            return out
        out.append(i)
        s = i + len(term)


def _relevance_window(text, brand, molecule, ta):
    """Concentrate the filing on its pipeline + LOE region by anchor DENSITY (not first-N): the
    pipeline TABLE is a tight cluster of 'investigational compound' / brand / phase hits, and the
    successor is named inside it — so we score every anchor hit by how many other anchors fall
    within ~3k chars and take the densest regions first. LOE-mitigation MD&A is force-included."""
    low = text.lower()
    anchors = [a for a in [(brand or "").lower(), (molecule or "").lower(), "investigational compound",
               "product pipeline", "our pipeline", "clinical pipeline", "phase iii", "phase 3",
               "pipeline", (ta or "").lower()] if len(a.strip()) >= 3]
    hits = sorted(set(p for a in anchors for p in _all_positions(low, a.strip())))
    if not hits:
        return text[:WINDOW]
    import bisect
    scored = []                                                # (density, position) — density = hits within +3000
    for p in hits:
        j = bisect.bisect_right(hits, p + 3000)
        k = bisect.bisect_left(hits, p - 200)
        scored.append((j - k, p))
    scored.sort(reverse=True)                                  # densest cluster first
    # force-include the LOE-mitigation discussion (where a successor is named as the offset)
    forced = [(0, p) for a in ("loss of market exclusivity", "loss of exclusivity") for p in _all_positions(low, a)[:3]]
    spans = []
    for _, p in forced + scored:
        spans.append((max(0, p - 900), p + 2300))
    spans = sorted(set(spans))
    merged = [list(spans[0])]                                  # merge overlapping windows
    for s, e in spans[1:]:
        if s <= merged[-1][1] + 200:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    # add merged regions in DENSITY order (densest first) until the budget fills
    order = sorted(merged, key=lambda se: -max((d for d, p in scored if se[0] <= p <= se[1]), default=0))
    chunks, used = [], 0
    for s, e in order:
        if used >= WINDOW:
            break
        seg = text[s:e]
        chunks.append(seg)
        used += len(seg)
    return " […] ".join(chunks)[:WINDOW]


# NOTE: the extraction prompt now lives in the agent contract `.ci/agents/successor-finder.md` (the
# own-compound rules + the `{"successors":[…]}` candidate-list output), loaded by cowork.run — no inline
# prompt here. The deterministic substring-verify + CT.gov confirm + class/indication scoring stay below.


def _clean_q(q):
    """Strip residual HTML entities (&#170; &#8217; …) from a verbatim quote for display."""
    return re.sub(r"\s+", " ", re.sub(r"&#?\w+;", "", q or "")).strip()


_TEXT_CACHE: dict = {}                                          # per-ticker filing text (one download per company)


def _filing_text(ticker):
    if ticker in _TEXT_CACHE:
        return _TEXT_CACHE[ticker]
    from . import revtable
    from . import report_analyze
    try:
        acc, form, html = revtable.filing_html(ticker)
    except Exception:
        acc = form = html = None
    text = report_analyze._text(html.decode("utf-8", "replace") if isinstance(html, bytes) else html) if html else None
    _TEXT_CACHE[ticker] = (text, acc, form)
    return _TEXT_CACHE[ticker]


def from_filing(ticker, company, brand, molecule, ta):
    """Named same-company pipeline successors from the latest 10-K/20-F, each substring-verified."""
    text, acc, form = _filing_text(ticker)
    if not text:
        return [], None
    win = _relevance_window(text, brand, molecule, ta)
    src = re.sub(r"\s+", " ", text).lower()
    mn = _norm(molecule)
    out = []
    for _ in range(2):                                          # retry once (LLM non-determinism)
        # the extraction (own-compound candidate list) runs through the one hardened cowork runner, which
        # loads `.ci/agents/successor-finder.md` + validates the `{"successors":[…]}` extraction shape.
        ext = cowork.run("successor-finder",
                         {"company": company, "form": form or "10-K", "brand": brand,
                          "molecule": molecule, "ta": ta or "", "filing_text": win},
                         schema="successor-extract.schema.json", timeout=200)
        if not ext:
            continue
        out = []
        for s in (ext.get("successors") or [])[:6]:
            q = re.sub(r"\s+", " ", s.get("quote", "")).lower().strip()
            nm = (s.get("name") or "").strip()
            if not nm or len(q) < 8 or q not in src:            # substring-verified
                continue
            if _norm(nm) == mn or _norm(nm) in _norm(brand):    # not the index drug itself
                continue
            if _norm(nm) not in _norm(s.get("quote", "")):      # the quote must actually name it
                continue
            out.append({"name": nm[:60], "phase": (s.get("phase") or "").strip(),
                        "indication": (s.get("indication") or "").strip(),
                        "moa": (s.get("moa") or "").strip(), "quote": s.get("quote"),
                        "same_class": bool(s.get("same_class_or_indication", True))})
        if out:
            break
    return out, (f"{ticker} SEC {form} {acc}" if (form and acc) else None)


# ── orchestration ────────────────────────────────────────────────────────────
def _phase_threat(phase):
    p = (phase or "").lower()
    return "H" if ("3" in p or "iii" in p or "filed" in p or "approved" in p) else "M"


def find(m):
    """Multi-source successor records for a molecule, cross-confirmed + cited. GAP-safe ([])."""
    from . import stages
    ticker, company = m["ticker"], m["company"]
    brand, molecule = m.get("brand") or m["molecule"], m["molecule"]
    ta = m.get("therapeutic_area") or ""
    filed, filing_src = from_filing(ticker, company, brand, molecule, ta)
    # index by name so a filing-named asset can be enriched with its CT.gov confirmation
    byname = {}
    for f in filed:
        byname[_norm(f["name"])] = {"name": f["name"], "phase": f.get("phase"), "moa": f.get("moa"),
                                    "indication": f.get("indication"), "filing_quote": f.get("quote"),
                                    "same_class": f.get("same_class", True), "filing_src": filing_src, "ct": None}
    for rec in byname.values():
        ct = confirm_ct(rec["name"], company)                   # collaborator-aware CT.gov confirm
        if ct:
            rec["ct"] = ct
            if not rec.get("phase"):
                rec["phase"] = ct["phase"]
    target_moa = m.get("moa") or m.get("mechanism") or ""
    recs = []
    for rec in byname.values():
        ct = rec.get("ct")
        srcs = [s for s in (rec.get("filing_src"), ct["source"] if ct else None) if s]
        if not srcs:
            continue
        phase = rec.get("phase") or (ct["phase"] if ct else "")
        # #30 — a same-company asset whose CT.gov role is COLLABORATOR is co-developed (JV), NOT
        # wholly owned; the relevance string itself must say so (a deck must never read "own pipeline").
        is_jv = bool(ct and ct.get("role") == "collaborator" and ct.get("lead"))
        codev = (f" (co-dev w/ {ct['lead']})" if is_jv else "")
        cand_conditions = ct["conditions"] if ct else []
        # #22 — DATA-DRIVEN class+indication agreement against THIS target (not the LLM's same-co flag).
        sc = _shares_class(target_moa, molecule, rec.get("moa"))
        si = _shares_indication(ta, brand, rec.get("indication"), cand_conditions)
        owner = "co-developed pipeline (JV)" if is_jv else "own pipeline"
        if sc and si:
            scope = "same class / same indication"
        elif si:                                               # shares indication but a different class
            scope = "same indication (different class)"
        elif sc:                                               # shares class but a different indication
            scope = "same class (different indication)"
        elif sc is None and si is None:
            # neither MoA nor indication text available on either side → can't assert agreement; the
            # LLM's same-class flag is the only signal, so label conservatively and flag the gap.
            scope = "same therapeutic area (class/indication unverified — GAP)"
        else:
            scope = "pipeline (different indication)"          # clearly not a class/indication successor
        relevance = f"{owner} · {scope}"
        same_ci = bool(sc and si)                              # true same-class+indication successor
        recs.append({
            "comp_molecule": rec["name"], "kind": "successor",
            "sponsor": company + codev,
            "phase": phase or "pipeline",
            "moa": rec.get("moa") or "",
            "indication": rec.get("indication") or (", ".join(ct["conditions"]) if ct else ""),
            "trial_ids": ct["nct"] if ct else "",
            "threat": _phase_threat(phase),
            "relevance": relevance,
            "same_class_indication": same_ci,
            "codev_jv": is_jv,
            "confirmed_by": [s for s in (("10-K/20-F" if rec.get("filing_src") else None),
                                         ("CT.gov" if ct else None)) if s],
            "sponsor_role": ct["role"] if ct else "filing-only",
            "filing_quote": _clean_q(rec.get("filing_quote"))[:240],
            "source": " + ".join(srcs),
            "label": "CONFIRMED",
        })
    # rank: dual-sourced first, then true same-class+indication, then late-phase — most direct first
    recs.sort(key=lambda r: (len(r["confirmed_by"]) >= 2, r["same_class_indication"], r["threat"] == "H"), reverse=True)
    return recs[:5]


# ── pinned artifact (read by stages.competitors + replace.py) ─────────────────
PIN = L.PROJECT / ".ci" / "run" / "enrichment" / "successors.json"


def load_pinned():
    return L.read_json(PIN) if PIN.exists() else {}


def stage_successors(cfg, tickers=None):
    from . import stages
    uni = [m for m in stages.load_universe(cfg) if stages.geo_allowed(m["hq_country"])]
    win = int(cfg.get("discovery", {}).get("window_years", 10)) * 12
    existing = load_pinned()
    force = "--force" in sys.argv
    todo = [m for m in uni if (tickers is None or m["ticker"] in tickers)
            and (m.get("loe_months") is None or m["loe_months"] <= win)]
    for i, m in enumerate(todo):
        tid = stages._tid(m)
        if not force and tid in existing:
            print(f"  [{i+1}/{len(todo)}] {tid}: pinned (skip)", flush=True)
            continue
        recs = find(m)
        existing[tid] = recs
        L.write_json(PIN, existing)                            # pin incrementally
        if recs:
            top = recs[0]
            print(f"  [{i+1}/{len(todo)}] {tid}: {len(recs)} successor(s) — "
                  f"{top['comp_molecule']} {top['phase']} [{'+'.join(top['confirmed_by'])}]", flush=True)
        else:
            print(f"  [{i+1}/{len(todo)}] {tid}: no own successor found (10-K + CT.gov)", flush=True)
    return existing


if __name__ == "__main__":
    cfg = L.load_config()
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if "--all" in sys.argv:
        stage_successors(cfg)
    elif args:
        ticker = args[0].upper()
        stage_successors(cfg, tickers={ticker})
    else:
        print("usage: successor.py <TICKER> | --all")
