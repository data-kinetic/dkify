"""render_agentic_deck.py — render the multi-agent workflow's deck spec into a premium HTML deck.

The INTELLIGENCE is produced by `agentic_deck.py` (the single canonical generator: per-archetype
WOW-led lenses -> adversarial red-team -> master synthesizer over the complete per-drug dossier).
This module only FORMATS that agentic output, applying deckkit's research-grounded design system:
action-title slides, one idea
per slide, real data-viz drawn from the dossier (erosion curve, LOE countdown, concentration ring,
ranked committee, capability bars), and a single muted source line. Every figure stays cited.

  python3 .ci/bin/render_agentic_deck.py <workflow_result.json> <dossier.json> <out.html> [drug] [company]
"""
from __future__ import annotations
import base64
import json
import os
import re
import sys

from . import deckkit as K


# Real product-UI screenshots live at <project>/.dk/shots/. The renderer embeds them as base64 data URIs
# so the deck HTML stays a single self-contained file (portable even where the shots dir is absent).
_SHOTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ".dk", "shots")
# Curated, corroborated, number-free capability proofs for the credibility slide (comment 8). See the file
# header — these are the ONLY case-study proofs allowed; the published marketing metrics are banned.
_CASE_STUDIES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reference", "case-studies.json")


def _curated_proofs(sector="pharma", n=3):
    """Top-n corroborated capability proofs for `sector`, ordered high→low cliff-relevance. Returns [] if the
    curated asset is absent (→ the credibility slide falls back to the methodology proof). NUMBER-FREE by
    construction — the asset carries no metric, no dollar, no client name (the anti-fabrication contract)."""
    try:
        with open(_CASE_STUDIES) as fh:
            data = json.load(fh)
        rows = data.get(sector) or data.get("pharma") or []
        rank = {"high": 0, "medium": 1, "low": 2}
        rows = sorted(rows, key=lambda r: rank.get(r.get("cliff_relevance"), 3))
        return [{"claim": r.get("claim", ""), "source": r.get("source", "")} for r in rows[:n] if r.get("claim")]
    except Exception:
        return []


# ── THE SHARED DECK CONTRACT ──────────────────────────────────────────────────
# The synthesis emits exactly these section tags; the render whitelists ONLY these; the gate expects
# them. The OLD sections situation/how/trust/limitations are RETIRED — never rendered.
CONTRACT_SECTIONS = ("wow", "economics", "competitive", "decision", "platform", "programs", "reality")


# ── THE KILL LIST ─────────────────────────────────────────────────────────────
# Internal-machinery tokens that must NEVER reach client-facing deck TEXT. The sanitizer strips/rewrites
# every one of these from titles, bullets, kickers, sources; the check_deck gate FAILS the deck if any
# survive. Order matters: longer / more-specific phrases first so they rewrite cleanly before the bare
# token rules fire (e.g. 'confidence 92/100' before 'confidence', 'enter via R&D' before 'enter via').
# Each entry: (compiled regex, replacement). Replacement '' = delete; otherwise a client-safe rewrite.
_KILL_RULES = [
    # confidence / scoring scaffolding ----------------------------------------------------------------
    (re.compile(r"\bconfidence\s*[:=]?\s*\d{1,3}\s*/\s*100\b", re.I), ""),
    (re.compile(r"\b\d{1,3}\s*/\s*100\b"), ""),
    (re.compile(r"\bconfidence\b", re.I), ""),
    (re.compile(r"\bsub-?scores?\b", re.I), ""),
    (re.compile(r"\bcomposite\b", re.I), ""),
    # provenance labels --------------------------------------------------------------------------------
    (re.compile(r"\bsubstring[- ]verified\b", re.I), "verified"),
    (re.compile(r"\bsource[- ]tier(?:\s*\d+)?\b", re.I), "SEC filing"),
    (re.compile(r"\btier\s*5\b", re.I), ""),
    (re.compile(r"\bCONFIRMED\b"), "verified"),
    (re.compile(r"\bESTIMATED\b"), "modelled"),
    (re.compile(r"\bGAP\b"), "not yet sourced"),
    # entry / committee / playbook machinery -----------------------------------------------------------
    (re.compile(r"\benter\s+via\s+R&D\b", re.I), "lead with R&D"),
    (re.compile(r"\benter\s+via\b", re.I), "lead with"),
    (re.compile(r"\bentry\s+tier\b", re.I), "first conversation"),
    (re.compile(r"\bthe\s+buying\s+committee\b", re.I), "the decision-makers"),
    (re.compile(r"\bbuying\s+committee\b", re.I), "decision-makers"),
    (re.compile(r"\bwho\s+to\s+call\b", re.I), "who decides"),
    (re.compile(r"\bcall\s+first\b", re.I), "lead with"),
    (re.compile(r"\barchetypes?\b", re.I), "profile"),
    # the strategic-PROFILE names used as an internal label ('the Innovator move', 'a Defender play') — strip
    # the profile word, keep the noun; the client never sees which bucket we filed them under.
    (re.compile(r"\b(?:Defender|Innovator|Specialist|Acquirer|Diversified Major|Single-Asset Biotech)\s+"
                r"(move|play|approach|strategy|lens|profile|posture)\b", re.I), r"\1"),
    (re.compile(r"\bplaybooks?\b", re.I), "approach"),
    (re.compile(r"\bdossiers?\b", re.I), "analysis"),
    (re.compile(r"\bcontrarian\s+loop\b", re.I), "validation loop"),
    (re.compile(r"\bagent\s+loop\b", re.I), "agent mesh"),
    (re.compile(r"\brule\s+sets\b", re.I), "rules"),
    # never the cliché doom phrasing -------------------------------------------------------------------
    (re.compile(r"\bthe\s+(?:patent\s+)?cliff\s+is\s+coming\b", re.I), "the cliff is dated"),
    (re.compile(r"\ban?\s+inevitable\s+decline\b", re.I), "a dated erosion window"),
    (re.compile(r"\binevitable\s+decline\b", re.I), "dated erosion"),
    # biologic-mislabel: Para IV is a small-molecule construct, never a biologic --------------------
    (re.compile(r"\b(?:Para(?:graph)?\s*IV|P\s*IV)\b", re.I), "ANDA / aBLA"),
    # internal WOW generator names in their hyphenated code form (prose 'comparable cliff' with a space is fine)
    (re.compile(r"\b(?:comparable-cliff|two-dates|cross-signal|bl-number)\b", re.I), ""),
    # generic industry-TAM filler — a client deck is about THEIR drug, not a '$300B' market-size stat
    (re.compile(r"\$?\s*\d{2,4}\s*B\+?\s+of life[- ]sciences revenue[^.,;]*", re.I), ""),
    # raw metric ids ----------------------------------------------------------------------------------
    (re.compile(r"\[m:[^\]]*\]"), ""),
    # raw machine field dumps that leak from a data_basis / evidence string into client copy, e.g.
    # 'single_patent_loe=2026-11', 'filer_count=12', 'portfolio_context: …' — a snake_case identifier (has an
    # underscore, so it never hits normal prose) used as a key=value or key: label. Strip the machine token,
    # keep any prose that follows. (Caught by adversarial deck review on the WOW hero basis.)
    (re.compile(r"\b[a-z0-9]+(?:_[a-z0-9]+)+\s*=\s*[^\s;,)]+"), ""),
    (re.compile(r"\b[a-z0-9]+(?:_[a-z0-9]+)+\s*:(?=\s)"), ""),
]


# Anti-fabrication: the set of trial ids (NCT…) that ACTUALLY appear in this deck's dossier. render() /
# render_pptx() populate it from the dossier before rendering; sanitize() then strips any NCT id the deck
# cites that is NOT in the dossier — catching a transposed/invented trial id (e.g. NCT07532943 vs the real
# NCT07533942) that the synthesizer composed. None = "not set, don't scrub"; a set (even empty) = scrub.
_VALID_DECK_IDS = None
_NCT = re.compile(r"\bNCT\d{6,}\b")


_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December")
_RAW_YM = re.compile(r"\b(20[2-4]\d)-(0[1-9]|1[0-2])(?!-\d)\b")   # YYYY-MM only — never the YYYY-MM-DD prefix
# a raw numeric array a data_basis/evidence string can leak into client copy, e.g. 'retained_by_year
# [0.35, 0.1, 0.07]' or a bare '[0.55, 0.4, 0.32]' — machine syntax, never client prose.
_RAW_ARRAY = re.compile(r"\s*(?:\b[a-z0-9]+(?:_[a-z0-9]+)+\s*)?\[\s*[\d.]+(?:\s*,\s*[\d.]+)+\s*\]")


def _pretty_ym(s):
    """Rewrite a raw 'YYYY-MM' machine date into client prose 'Month YYYY' (e.g. '2028-01' → 'January 2028')."""
    return _RAW_YM.sub(lambda m: f"{_MONTHS[int(m.group(2)) - 1]} {m.group(1)}", s)


def sanitize(text):
    """Strip / rewrite every KILL_LIST token from a client-visible string. Applied to EVERY title, bullet,
    kicker and source line before it is rendered. Idempotent; collapses the whitespace any deletion leaves
    behind, and tidies stranded punctuation so a removed token never leaves '  ,' / ' .' / '()' debris."""
    if not text:
        return text
    s = str(text)
    s = _RAW_ARRAY.sub("", s)              # drop a raw numeric array (e.g. 'retained_by_year [0.35, 0.1, 0.07]')
    s = _pretty_ym(s)                      # 'YYYY-MM' machine date → 'Month YYYY' client prose
    for rx, repl in _KILL_RULES:
        s = rx.sub(repl, s)
    if _VALID_DECK_IDS is not None:                   # drop any trial id NOT grounded in the dossier
        s = _NCT.sub(lambda m: m.group(0) if m.group(0) in _VALID_DECK_IDS else "", s)
    s = re.sub(r"\(\s*\)", "", s)                     # empty parens left by a deletion
    s = re.sub(r"\s+([,.;:])", r"\1", s)              # space before punctuation
    s = re.sub(r"([,.;:])\1+", r"\1", s)              # doubled punctuation
    s = re.sub(r"\s{2,}", " ", s)                     # collapse runs of spaces
    s = re.sub(r"^[\s,.;:·—–-]+", "", s)              # leading junk a head-token deletion leaves
    return s.strip()


# The six World Model component names — the deck renders them as a deterministic strip, so a platform/
# programs BULLET that recites ≥3 of them is redundant generic plumbing (not drug-specific value).
_WM_NAMES = ("knowledge graph", "agent mesh", "behaviorlabs llm", "synthetics layer", "rules engine",
             "evidence engine", "world model")


def _recites_manifest(text):
    t = (text or "").lower()
    return sum(1 for n in _WM_NAMES if n in t) >= 3


def is_real_quote(q):
    """True only if q is an actual quotable management SENTENCE — not a raw 10-K table row / figure dump
    (e.g. 'Prolia $ 4,414 1 % $ 4,374 8 %'). Shared by the HTML + PPTX renderers so neither ships a parser
    artifact as an opening quote."""
    q = re.sub(r"\s+", " ", (q or "").strip())
    if not q:
        return False
    alpha_words = len(re.findall(r"[A-Za-z]{3,}", q))
    numeric = len(re.findall(r"[\d$%]", q))
    return alpha_words >= 6 and numeric <= len(q) * 0.18


# Strategic-URGENCY signal for the opening quote (reviewer comments 2 + 3). A quote earns slide 2 ONLY if it
# speaks to the cliff / exclusivity loss / a competitive or speed imperative — NOT a generic 'good quarter,
# diversified-growth, advancing-our-pipeline' pleasantry (those read as filler and FAIL the reviewer). The
# set is deliberately TIGHT so it errs toward OMISSION — empty beats bland (the contract allows no quote).
_URGENCY = re.compile(
    r"\b(cliff|patent|exclusivit|loss of exclusivit|\bLOE\b|generic|biosimilar|erosion|erod|expir|"
    r"headwind|declin|pressure|at risk|lose protection|loss of protection|competitive threat|"
    r"market entry|faster to market|time to market|speed to market|to market|next[- ]generation|"
    r"innovat|pipeline|2030s|into the 203|long[- ]term (?:growth|value)|sustainable growth|decade|"
    r"defend|franchise risk|loss-of-exclusivity|off-patent)\b", re.I)

# A pure momentum / 'good quarter' pleasantry is BLAND — it FAILS the reviewer (comment 2) even though it may
# mention the current year. It only earns the slide if it ALSO carries a genuine _URGENCY signal.
_BLAND = re.compile(
    r"\b(good start|good quarter|strong quarter|solid (?:start|quarter|results)|off to a (?:good|strong|solid)|"
    r"pleased|sustained momentum|momentum across|disciplined execution|growth portfolio)\b", re.I)


def is_urgent_quote(q, loe_date=""):
    """True only if the opening quote drives STRATEGIC URGENCY (an _URGENCY signal — cliff/innovation/speed-to-
    market/the long-horizon growth promise the cliff threatens) OR names a FORWARD horizon at/after the cliff
    year. A bland 'good start / sustained momentum' pleasantry is False even if it cites the current year, so
    the renderer omits it. Errs toward omission: a missing quote is contract-fine, a bland one is a fail."""
    q = re.sub(r"\s+", " ", (q or "").strip())
    if not q:
        return False
    if _BLAND.search(q) and not _URGENCY.search(q):
        return False                                          # momentum filler, not urgency
    if _URGENCY.search(q):
        return True
    yrs = [int(y) for y in re.findall(r"\b20\d\d", q)]        # no trailing \b so '2030s' counts as 2030
    ly = re.findall(r"20\d\d", loe_date or "")
    # a FORWARD horizon at/after the cliff year (not a backward-looking 'good start in 2026')
    return bool(yrs and ly and any(int(ly[0]) - 1 <= y <= int(ly[0]) + 5 for y in yrs))


# words that must never be the LAST token before a clip — they read as a severed mid-thought.
_DANGLING = {"a", "an", "the", "of", "to", "in", "on", "for", "with", "and", "or", "but", "that",
             "by", "as", "at", "from", "into", "is", "are", "its", "their", "this", "these", "than",
             "via", "vs", "vs.", "—", "–", "·", "&"}


# subordinating openers — a clause starting with one of these is a DEPENDENT fragment, never a standalone line
_SUBORD = {"where", "when", "while", "if", "because", "although", "though", "since", "as", "whereas",
           "unless", "after", "before", "that", "which", "who", "whose", "until", "so", "and", "but"}


# ── text helpers: turn dense agentic prose into scannable slide copy ───────────
def _short(text, n=26):
    """Render a bullet as a COMPLETE thought. The synthesis already writes ≤20-word sentences, so prefer
    to keep the whole thing; only when it is genuinely too long do we trim — to the first WHOLE sentence,
    else an INDEPENDENT lead clause (never a dependent fragment like 'Where data is missing'), else a
    word clip that drops any dangling article/preposition. Never sever a complete sentence into a stub."""
    t = re.sub(r"\s+", " ", (text or "").strip())
    t = re.sub(r"^(WHO FIRST|WHO|WHAT|WHY NOW|WHY US|WHY)\s*:\s*", "", t)  # drop shouty labels
    words = t.split()
    if len(words) <= n:
        return t.rstrip(".")                                              # already complete + short — keep it whole
    m = re.match(r"(.+?[.!?])(?:\s|$)", t)                                  # the first whole sentence
    if m and 4 <= len(m.group(1).split()) <= n:
        return m.group(1).strip().rstrip(".")
    for sep in (" — ", " – ", "—", ": "):                                  # an INDEPENDENT lead clause only
        if sep in t:
            head = t.split(sep)[0].strip()
            if 6 <= len(head.split()) <= n and head.split()[0].lower() not in _SUBORD:
                return head.rstrip(",.;")
    cut = words[:n]
    while cut and cut[-1].lower().strip(",.;") in _DANGLING:               # never end on a dangling word
        cut.pop()
    return " ".join(cut).rstrip(",.;") + "…"


def _wsclip(s, maxc):
    """Clip a string to <= maxc chars on a WORD boundary (never mid-word like 'nothin')."""
    s = re.sub(r"\s+", " ", (s or "").strip())
    if len(s) <= maxc:
        return s
    cut = s[:maxc].rsplit(" ", 1)[0].rstrip(",.;")
    while cut and cut.rsplit(" ", 1)[-1].lower() in _DANGLING:
        cut = cut.rsplit(" ", 1)[0]
    # a clip can strand an UNMATCHED '(' (e.g. '… settled entry (FDA…') — drop from the last open paren that
    # has no matching close, so a client citation never ends in a dangling '(FDA…'.
    if cut.count("(") > cut.count(")"):
        cut = cut[:cut.rfind("(")].rstrip(" ,.;—–-")
    return cut + "…"


def _pct(frac):
    """A concentration % consistent across slides: one decimal, trailing zeros stripped (0.075→'7.5',
    0.30→'30') so the decision-slide gauge can't read '8%' while the intro stat reads '7.5%' (audit)."""
    return f"{frac * 100:.1f}".rstrip("0").rstrip(".")


def _fmt(t):
    """Bold the data that should pop: $ amounts, NCT/patent ids, percentages, phases."""
    t = K.e(t)
    t = re.sub(r"(\$[\d,]+(?:\.\d+)?[BMK]?|\d+(?:\.\d+)?%|NCT\d+|US\d{6,}|Phase\s+I+|\+?\d+(?:\.\d+)?%\s*YoY)",
               r"<em>\1</em>", t)
    return t


# Match the human-readable SOURCE NAME only — never the trailing raw SEC accession id (e.g.
# '0000318154-26-000010'), which reads as a machine artifact in client copy.
# EMA must be word-bounded and case-SENSITIVE (scoped (?-i:…)) — a bare case-insensitive "ema" false-
# matches inside edema / hematology / cinema and mints a phantom "EMA" source on a slide that never cited
# the agency. The rest stay case-insensitive so 'sec 10-k' / 'def 14a' still resolve.
_SRC = re.compile(r"(SEC\s+(?:8-K|10-K|20-F|DEF\s*14A)|NCT\d+|FDA\s+Orange\s+Book|FDA\s+Purple\s+Book|"
                  r"CBO\s+20\d\d|10-K|20-F|DEF\s*14A|ClinicalTrials\.gov|IQVIA|(?-i:\bEMA\b))", re.I)
_ACCESSION = re.compile(r"\b\d{6,10}-\d{2}-\d{4,6}\b")     # raw SEC accession id — strip from any source text


def _sources(bullets):
    seen, out = set(), []
    for b in bullets:
        ev = _ACCESSION.sub("", b.get("evidence", "") or "")
        for m in _SRC.findall(ev):
            k = re.sub(r"\s+", " ", m).strip()
            if k.lower() not in seen:
                seen.add(k.lower())
                out.append(k)
    return " · ".join(out[:4])


def _rank_buyers(buyers, limit=4):
    """Order the named committee so the strategic R&D/Strategy door leads (Innovator-correct),
    commercial next, CEO last — the order the deck argues."""
    named = [b for b in (buyers or []) if b.get("named") and b.get("name")]
    pri = {"research": 0, "development": 0, "medical": 1, "strateg": 1, "scientific": 1,
           "commerc": 3, "chief executive": 5, "chair": 5}
    def score(b):
        role = (b.get("role", "") + " " + (b.get("background", "") or "")).lower()
        for k, v in pri.items():
            if k in role:
                return v
        return 2
    named.sort(key=score)
    rows, why = [], {0: "owns the decision", 1: "owns the readout", 2: "the door",
                     3: "converts the base", 5: "economic close"}
    for i, b in enumerate(named[:limit], 1):
        s = score(b)
        rows.append({"rank": i, "name": b["name"], "role": _wsclip(b.get("role") or "", 54), "why": why.get(s, "")})
    return rows


# ── slide-type detection: which viz proves this slide's title ─────────────────
def _viztype(slide):
    s = (slide.get("title", "") + " " + slide.get("kicker", "")).lower()
    if any(w in s for w in ("erupt", "evaporat", "dollar clock", "erosion", "retain", "revenue collapse", "$")):
        if any(w in s for w in ("evaporat", "erosion", "dollar", "retain", "collapse", "year 1")):
            return "erosion"
    if any(w in s for w in ("clock", "five months", "5 months", "patent", "november", "cliff", "countdown", "inflection", "dated")):
        return "countdown"
    # NOTE: no "committee" viz — this deck is CLIENT-FACING. The buying committee / who-to-call is internal
    # seller intelligence and lives in the dashboard Sales Playbook tab, never in a deck sent to the client.
    if any(w in s for w in ("concentration", "% of", "company-level", "peak", "exposed", "carrying")):
        return "donut"
    if any(w in s for w in ("capabilit", "program", "defense", "fit", "services", "deliver")):
        return "fitbars"
    return None


# which chart proves each CONTRACT section (the section drives the viz, not keyword-guessing). Only the
# contract sections appear here; retired sections (situation/how/trust/limitations) are never emitted nor
# rendered, so they have no entry. 'wow' is rendered as a hero panel, not a standard viz.
_SECTION_VIZ = {"wow": "wowhero", "economics": "erosion", "competitive": "rivals",
                "decision": "windowgauge", "platform": "worldmodel", "programs": "fitbars",
                "reality": None}


# biosimilar / generic developers — when one of these is the 'sponsor' of a row tagged as a branded
# competitor, the row is really a biosimilar/generic (covered by the cliff narrative), NOT a novel
# Phase-3 rival; don't show it as a branded rival card (adversarial-audit: 'Opdivo · Biocad' on Keytruda).
_BIOSIM_MAKERS = ("biocad", "celltrion", "samsung bioepis", "sandoz", "amneal", "coherus", "organon",
                  "fresenius", "viatris", "hetero", "dr. reddy", "dr reddy", "henlius", "biocon",
                  "alvotech", "formycon", "polpharma", "mylan", "teva", "accord", "zydus", "intas")
# sponsors that no longer exist as independent companies — a 'rival' attributed to one is a stale CT.gov
# scrape of an old/marketed agent (CC 5013 · 'Celgene Corporation' = Revlimid), not an emerging threat.
_DEFUNCT_SPONSORS = ("celgene", "pharmacyclics", "medivation", "tesaro", "array biopharma", "loxo oncology",
                     "kite pharma", "juno therapeutics", "abraxis", "salix")


def _is_genuine_rival(c):
    """A card-worthy branded rival: a same-class competitor whose sponsor is a real branded pharma (not a
    biosimilar/generic developer or a defunct entity) and that is not an adjacent-class arm. A characterized
    row (real MoA) qualifies directly; an uncharacterized row (no MoA) still qualifies IF it is a credible
    branded pipeline rival — a real named sponsor + a real clinical phase — so that a genuine Ph2/3 entrant
    (e.g. Certoparin · Novartis · Ph3) is NOT silently dropped just because its MoA wasn't extracted (the
    drop that made the apixaban deck falsely claim 'no branded rival'). Junk is still excluded: adjacent-class
    arms, biosimilar/generic makers, defunct sponsors, and rows with no real sponsor ('various')."""
    if c.get("relevance") == "adjacent (different class)":
        return False
    sp = (c.get("sponsor") or "").lower().strip()
    if not sp or sp == "various":                             # no real sponsor → a generic-filer row, not a rival card
        return False
    if any(b in sp for b in _BIOSIM_MAKERS) or any(d in sp for d in _DEFUNCT_SPONSORS):
        return False
    if (c.get("moa") or "").strip():                          # characterized → genuine
        return True
    ph = (c.get("phase") or "").lower()                       # else require a real clinical phase (credible pipeline rival)
    return any(p in ph for p in ("phase", "ph2", "ph3", "ph 2", "ph 3", " ii", " iii", "registr", "filed", "approved"))


_RIVAL_FORM = re.compile(r"\b(film[- ]?coated|tablets?|capsules?|oral suspension|hydrochloride|sodium|sulfate|"
                         r"besylate|mesylate|tosylate|maleate|hcl|er|xr|ir|odt|injection)\b", re.I)


def _rivals_cards(dossier, accent):
    comps = dossier.get("competitors") or []
    succ = [c for c in comps if c.get("kind") == "successor"][:2]
    # dedup formulation/salt variants of one molecule so a single drug isn't drawn as two cards
    # ('Brivaracetam' + 'Brivaracetam Film-coated' = one UCB rival, not two — audit).
    _seen, riv = set(), []
    for c in (x for x in comps if x.get("kind") == "competitor" and _is_genuine_rival(x)):
        k = re.sub(r"\s+", " ", _RIVAL_FORM.sub("", (c.get("comp_molecule") or c.get("molecule") or "").lower())).strip()
        if k and k not in _seen:
            _seen.add(k)
            riv.append(c)
    riv = riv[:3]
    rows = ([{"rank": "↳", "name": _wsclip(c.get("comp_molecule") or c.get("molecule") or "", 40),
              "role": f"{c.get('phase', '')} · {_wsclip(c.get('sponsor') or '', 30)}", "why": "successor"} for c in succ]
            + [{"rank": "·", "name": _wsclip(c.get("comp_molecule") or c.get("molecule") or "", 40),
                "role": f"{c.get('phase', '')} · {_wsclip(c.get('sponsor') or '', 30)}", "why": "rival"} for c in riv])
    return K.committee(rows, accent) if rows else ""


# ── the WOW hero + the decision window-gauge (new contract viz) ────────────────
def _wow_hero(wow, accent):
    """Render the EXCLUSIVE non-obvious insight as a hero panel: the ≤20-word insight large, with its
    evidence/data_basis as a muted under-line and an optional comparable. Never restates a 10-K figure."""
    if not wow:
        return ""
    insight = sanitize(_wsclip(wow.get("insight") or wow.get("text") or "", 200))
    basis = sanitize(_wsclip(wow.get("data_basis") or wow.get("evidence") or "", 220))
    if not insight:
        return ""
    # A FIXED client-facing eyebrow — never the internal generator name (two-dates / cross-signal /
    # comparable-cliff), which is build-machinery jargon, not client copy.
    return (
        "<div class='hero' style='gap:14px'>"
        + f"<div class='eyebrow' style='margin:0;color:{accent}'>THE NON-OBVIOUS READ</div>"
        + f"<div style=\"font-family:'Fraunces',Georgia,serif;font-weight:500;font-size:40px;"
          f"line-height:1.16;letter-spacing:-.01em;color:#f4f7fa;max-width:980px\">{_fmt(insight)}</div>"
        + (f"<div class='credline' style='margin-top:10px'>{K.e(basis)}</div>" if basis else "")
        + "</div>")


# Which real dashboard screenshot proves each "the product is real" slide (reviewer comments 6/7). Caption
# names what the client is looking at — the live product, not a mockup. Both files ship in .dk/shots/.
_SHOT_FOR = {
    "platform": ("overview", "The live platform — every tracked molecule, scored and sourced"),
    "programs": ("lifecycle", "The defense play, running in the product today"),
}


def _shot_data_uri(path, box_w, box_h):
    """Crop-to-banner (top-anchored, mirrors object-position:top) + downscale + JPEG-encode a screenshot into
    a COMPACT data URI — full-res retina captures (~1MB PNG) would bloat the standalone HTML 100×. Falls back
    to a raw base64 PNG embed if Pillow is unavailable. Returns (mime, b64) or (None, None) on total failure."""
    try:
        import io
        from PIL import Image
        im = Image.open(path).convert("RGB")
        sw, sh = im.size
        target = box_w / box_h
        cw = min(sw, int(sh * target))                       # widest top-band that matches the banner aspect
        ch = min(sh, max(1, int(cw / target)))
        left = (sw - cw) // 2
        im = im.crop((left, 0, left + cw, ch)).resize((box_w, box_h), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=82, optimize=True)
        return "image/jpeg", base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        try:
            with open(path, "rb") as fh:
                return "image/png", base64.b64encode(fh.read()).decode("ascii")
        except OSError:
            return None, None


# Shots that are CLIENT-SAFE to embed in a deck — i.e. a clean, drug-correct product view with NO internal
# seller-scoring chrome. The `.dk/shots/tab-*.png` are the INTERNAL targeting dashboard: they bake kill-list
# tokens (COMPOSITE / CONFIDENCE / BL-FIT · TIER / rank / TARGET DOSSIER) into the pixels — invisible to the
# text sanitizer + 008 gate but fully visible to the client — and show a FIXED drug (Keytruda) regardless of
# the deck's molecule. Adversarial review caught both. So the registry is EMPTY: no `.dk/shots/` image ships
# to a client. Re-enable a kind ONLY once a clean, per-drug, scoring-free capture exists for it.
_CLIENT_SAFE_SHOTS: set = set()


def _ui_shot(kind, caption, accent, height=180):
    """Embed a CLIENT-SAFE product-UI screenshot as a compact data URI, framed as a 'live product' panel
    (reviewer comments 6/7). Returns '' unless `kind` is registered client-safe — the internal targeting
    dashboard leaks scoring tokens into the image + shows the wrong drug, so it is NEVER embedded."""
    if kind not in _CLIENT_SAFE_SHOTS:
        return ""
    path = os.path.join(_SHOTS_DIR, f"tab-{kind}.png")
    if not os.path.exists(path):
        return ""
    mime, b64 = _shot_data_uri(path, box_w=1040, box_h=height * 2)   # encode at ~2× the on-slide height
    if not b64:
        return ""
    dots = "".join(f"<span style='width:9px;height:9px;border-radius:50%;background:{c};display:inline-block'></span>"
                   for c in ("#ff5f56", "#ffbd2e", "#27c93f"))
    return (
        "<div style='width:100%;border:1px solid #232b34;border-radius:11px;overflow:hidden;"
        "background:#0b0e13;box-shadow:0 8px 30px rgba(0,0,0,.45)'>"
        f"<div style='display:flex;gap:7px;align-items:center;padding:9px 13px;background:#11161d;"
        f"border-bottom:1px solid #1d2530'>{dots}"
        "<span style='margin-left:10px;font:600 11px JetBrains Mono,monospace;color:#7c8896;"
        "letter-spacing:.04em'>BehaviorLabs · live product</span></div>"
        f"<img src='data:{mime};base64,{b64}' alt='{K.e(caption)}' style='display:block;width:100%;height:auto'/></div>"
        f"<div style='font:600 11.5px JetBrains Mono,monospace;color:{accent};margin-top:9px;"
        f"letter-spacing:.04em;text-align:center'>{K.e(caption)}</div>")


def _window_gauge(loe, loe_date, conc, accent, est=False):
    """The DECISION viz: a window-gauge — a horizontal track where 'today' → the dated cliff is the action
    window the client must move inside, with the carried concentration shown as the stakes. Replaces the
    old donut on 'decision'; the gauge makes the *time to act* the protagonist, not just a ring."""
    months = (loe + 24) if (est and loe is not None) else loe
    if months is None:
        return K.donut(conc, accent, "of company rev") if conc else ""
    w, h = 560, 240
    fill = 0.30                                          # elapsed-vs-remaining cue (mirrors countdown)
    track_y = 132
    clabel = "TO LIKELY BIOSIMILAR ENTRY (EST.)" if est else "ACTION WINDOW — TODAY → THE DATED CLIFF"
    cliff = "EST. ENTRY" if est else "CLIFF"
    # Show the company-revenue stake ONLY when it is a meaningful, non-artifact share (>=1%). A rounded '0%'
    # is misleading, and a sub-1% value is often a units artifact in the company-revenue denominator — omit it
    # rather than assert a wrong figure (the stake then simply does not appear).
    stakes = (f"<text x='6' y='{h-18}' font-family='JetBrains Mono' font-size='13' fill='#8b97a4'>"
              f"<tspan fill='{accent}' font-weight='700'>{_pct(conc)}%</tspan> of company revenue rides on the window"
              f"</text>") if (conc and conc * 100 >= 1) else ""
    return (f"<svg viewBox='0 0 {w} {h}' width='{w}' height='{h}'>"
            f"<text x='4' y='72' font-family='JetBrains Mono' font-size='74' font-weight='700' fill='#fff'>{K.e(months)}"
            f"<tspan font-size='30' fill='{accent}'> mo</tspan></text>"
            f"<text x='6' y='100' font-family='JetBrains Mono' font-size='11' letter-spacing='2.4' fill='#8b97a4'>{K.e(clabel)}</text>"
            f"<line x1='6' y1='{track_y}' x2='{w-90}' y2='{track_y}' stroke='#1f2730' stroke-width='8' stroke-linecap='round'/>"
            f"<line x1='6' y1='{track_y}' x2='{6+(w-96)*fill:.0f}' y2='{track_y}' stroke='{accent}' stroke-width='8' stroke-linecap='round'/>"
            f"<circle cx='{w-90}' cy='{track_y}' r='9' fill='#0e1117' stroke='{accent}' stroke-width='3'/>"
            f"<text x='{w-78}' y='{track_y-14}' font-family='JetBrains Mono' font-size='13' font-weight='700' fill='{accent}'>{K.e(cliff)}</text>"
            f"<text x='{w-78}' y='{track_y+20}' font-family='JetBrains Mono' font-size='12' fill='#8b97a4'>{K.e(_pretty_ym(loe_date or ''))}</text>"
            f"<text x='6' y='{track_y+22}' font-family='JetBrains Mono' font-size='12' fill='#8b97a4'>today</text>"
            f"{stakes}</svg>")


def credibility_content(deck, dossier=None):
    """Comment 8 — the credibility slide's copy, shared by the HTML + PPTX renderers so they never diverge.
    Returns (head, cards, note). Shows REAL, citable proof ONLY, in priority order:
      1. deck.proof_points  — cited (anonymised) engagement proof the synthesis carried through;
      2. the curated capability proofs (`reference/case-studies.json`) — corroborated, anonymised, NUMBER-FREE
         real engagements (the 2026-06-15 corroboration sweep), selected by sector + cliff relevance;
      3. the genuine methodology proof (one sourced model + cited-or-GAP rigor + the live product just shown).
    NEVER a fabricated client name nor an invented '$X preserved' figure (the removed-$340M rule) — the
    published bl-web marketing metrics are uncorroborated and banned; we cite capability, not invented results."""
    pts = [p for p in (deck.get("proof_points") or [])
           if isinstance(p, dict) and p.get("claim") and p.get("source")]
    if not pts:
        sector = "device" if "device" in json.dumps((dossier or {}).get("target") or {}).lower() else "pharma"
        pts = _curated_proofs(sector)
    if pts:
        head = "Where this approach has run."
        # generous clips — the curated proofs are pre-sized for the card; clipping mid-phrase here would
        # SEVER meaning (e.g. '…every claim cited, fabricated…' inverts 'fabrications rejected'). Never truncate
        # a curated proof in the middle of its point.
        cards = [{"nm": sanitize(_wsclip(p.get("claim"), 110)), "rl": sanitize(_wsclip(p.get("source"), 190))}
                 for p in pts[:3]]
        note = "Real engagements, anonymised by sector and stage — capability shown, never a client named or a figure we can't stand behind."
    else:
        head = "Why this read holds up."
        cards = [
            {"nm": "One model, every molecule",
             "rl": "Each drug is scored on the same sourced framework — comparable analysis, not anecdote."},
            {"nm": "Cited, or marked unknown",
             "rl": "Every figure traces to an SEC, FDA, ClinicalTrials.gov or HTA source — or it is flagged, never guessed."},
            {"nm": "The live product",
             "rl": "The dashboard shown above is the working system, not a mockup."},
        ]
        note = "Named client results will appear here, anonymised, as engagements close — we don't show proof we can't stand behind."
    return head, cards, note


def _credibility_slide(deck, accent, dossier=None):
    """HTML credibility slide (comment 8) — see credibility_content() for the shared copy + the no-fabrication rule."""
    head, cards, note = credibility_content(deck, dossier)
    cells = "".join(
        f"<div class='card' style='flex-direction:column;align-items:flex-start;gap:8px'>"
        f"<div class='nm'>{_fmt(c['nm'])}</div><div class='rl' style='line-height:1.45'>{_fmt(c['rl'])}</div></div>"
        for c in cards)
    grid = f"<div style='display:grid;grid-template-columns:repeat({len(cards)},1fr);gap:16px;width:100%'>{cells}</div>"
    return K.slide(
        K.eyebrow("Credibility · why this holds up", "▸") +
        f"<h2 class='title'>{K.e(head)}</h2>" +
        f"<div class='body col'>{grid}</div>" +
        f"<div class='credline'>{K.e(note)}</div>", accent)


def render(result, dossier, drug=None, company=None, snapshot="v1", t_brand=None):
    global _VALID_DECK_IDS
    _VALID_DECK_IDS = set(_NCT.findall(json.dumps(dossier)))   # anti-fabrication: only dossier-grounded trial ids ship
    deck = result["deck"]
    drug = drug or t_brand or (dossier.get("target") or {}).get("brand", "")
    company = company or (dossier.get("target") or {}).get("company", "")
    accent = (dossier.get("pitch") or {}).get("accent") or "#5ec8e8"
    t = dossier.get("target") or {}
    ero = dossier.get("erosion") or {}
    traj = dossier.get("revenue_trajectory") or {}
    rev = t.get("market_usd_m") or traj.get("anchor_musd")
    loe = t.get("loe_months")
    loe_date = ero.get("effective_loe") or ""
    conc = traj.get("concentration_pct")
    est = t.get("loe_label") == "ESTIMATED"
    wow = deck.get("wow") or {}                          # the exclusive hook insight (contract section)
    slides = []

    # 1 · INTRO — the headline finding + key stats ------------------------------
    intro = deck.get("intro") or {}
    ks = intro.get("key_stats") or []
    if not ks:                                                # fall back to cited dossier stats
        ks = [{"value": K.money(rev), "label": "revenue at risk"},
              {"value": f"{'≥' if est else ''}{loe} mo", "label": "to biosimilar entry (est.)" if est else "to loss of exclusivity"},
              {"value": f"{_pct(conc)}%" if conc else "—", "label": "of company revenue"}]
    stat = "<div class='stats'>" + "".join(
        f"<div class='stat'><b>{K.e(sanitize(k.get('value', '')))}</b><span>{K.e(sanitize(k.get('label', '')))}</span></div>" for k in ks[:3]) + "</div>"
    slides.append(K.slide(
        K.eyebrow("BehaviorLabs — a DataKinetic company · Lifecycle Decision-Intelligence", "01") +
        f"<h1 class='title' style='font-size:50px;margin-top:34px'>{K.e(sanitize(deck.get('deck_title')))}</h1>" +
        (f"<div class='lede' style='margin-top:16px;font-size:20px'>{K.e(sanitize(intro.get('headline')))}</div>" if intro.get("headline") else "") +
        stat, accent))

    # 2 · the opening — their own words. Render ONLY if it is (a) an actual quotable sentence (never a raw
    # 10-K table row), AND (b) strategically URGENT — about the cliff / exclusivity / a competitive-or-speed
    # imperative, or naming the cliff horizon (reviewer comments 2+3). A bland 'good quarter' pleasantry is
    # OMITTED — empty beats bland — so slide 2 simply does not appear when no urgent quote exists.
    oq = deck.get("opening_quote") or {}
    q = re.sub(r"\s+", " ", (oq.get("quote") or "").strip())
    _quoted = is_real_quote(q) and is_urgent_quote(q, loe_date)
    if _quoted:
        slides.append(K.slide(
            K.eyebrow(f"The opening · {company} in its own words", "02") +
            f"<div class='quote'><span class='qm'>“</span>{K.e(sanitize(q))}<span class='qm'>”</span></div>" +
            f"<div class='attr'>— {K.e(sanitize(oq.get('attribution')))}</div>", accent))

    # 3..N · the storyline sections, each with the chart that proves its title --
    # WHITELIST: only the CONTRACT sections are rendered. Any other 'section' (incl. the retired
    # situation/how/trust/limitations, or any stray tag) is dropped — never reaches the client. The page
    # counter starts at 03 only IF the opening-quote slide (02) rendered; otherwise it continues at 02 so the
    # eyebrow numbering never skips a numeral (deck-audit: '01 → 03' skip when the quote was omitted).
    contract_slides = [s for s in deck.get("slides", []) if (s.get("section") or "").lower() in CONTRACT_SECTIONS]
    for i, s in enumerate(contract_slides, 3 if _quoted else 2):
        pg = ("0" + str(i))[-2:]
        sec = (s.get("section") or "").lower()
        bullets = s.get("bullets", [])[:4]
        # platform/programs: drop a bullet that RECITES the World Model component list — the deck already
        # shows all six as a deterministic strip, so a prose recitation is redundant generic plumbing
        # (reviewer comment 15). Keep at least one bullet so the slide is never emptied.
        if sec in ("platform", "programs"):
            bullets = [b for b in bullets if not _recites_manifest(b.get("text", ""))] or bullets
        # SANITIZE every client-visible bullet before it is condensed + rendered.
        pts = K.points([_fmt(sanitize(_short(b.get("text", "")))) for b in bullets])
        vt = _SECTION_VIZ.get(sec, _viztype(s))
        viz = ""
        if vt == "wowhero":
            viz = ""                                          # the wow insight IS the body (hero panel below)
        elif vt == "erosion" and ero.get("curve"):
            viz = K.erosion_chart(ero["curve"], accent)
        elif vt == "countdown" and loe is not None:
            if est:                                            # a biologic on the BPCIA-approval floor — the
                # bare month-count is only earliest-eligibility; real entry lags ~2y. Show the honest figure.
                viz = K.countdown(loe + 24, loe_date, accent,
                                  label="TO LIKELY BIOSIMILAR ENTRY (EST.)", cliff="EST. ENTRY")
            else:
                viz = K.countdown(loe, loe_date, accent)
        elif vt == "worldmodel":
            # the six World Model components, always named — then the real product screenshot beneath them
            # (reviewer comment 6: the platform slide carries live-product UI proof).
            viz = K.world_model(accent) + _ui_shot(*_SHOT_FOR["platform"], accent, height=150)
        elif vt == "rivals":
            viz = _rivals_cards(dossier, accent)
        elif vt == "windowgauge":
            viz = _window_gauge(loe, loe_date, conc, accent, est=est)   # the decision action-window gauge
        elif vt == "donut" and conc:
            viz = K.donut(conc, accent, "of company rev")
        elif vt == "fitbars":
            caps = sorted((dossier.get("capability_match") or {}).get("matches", []), key=lambda m: -m.get("fit_score", 0))[:5]
            viz = K.fit_bars([{"name": c.get("name"), "use_case": sanitize(_wsclip(c.get("use_case") or "", 60)),
                               "fit": c.get("fit_score", 0), "status": c.get("status")} for c in caps], accent) if caps else ""
            if sec == "programs":                             # reviewer comment 7: live-product UI proof on programs
                viz += _ui_shot(*_SHOT_FOR["programs"], accent, height=200)
        # PROGRAMS — lead with the play's hero metric (the client's OWN stake, e.g. the per-point value or
        # revenue-at-risk the model surfaces) above the fit bars — the single number the client remembers.
        # (No fabricated case-study dollar — that proof claim was removed as unsubstantiable.)
        prog_hero = (f"<div class='heronum' style='font-size:54px;margin:0 0 14px'>{_fmt(sanitize(s.get('headline_metric', '')))}</div>"
                     if (sec == "programs" and s.get("headline_metric")) else "")
        if vt == "wowhero":
            body = f"<div class='body col'>{_wow_hero(wow, accent)}{pts}</div>"
        elif viz and vt == "rivals":
            body = f"<div class='body'><div class='col-points' style='flex:0 0 380px'>{pts}</div><div class='col-viz' style='flex:1'>{viz}</div></div>"
        elif viz and prog_hero:
            body = f"<div class='body'><div class='col-points'>{prog_hero}{pts}</div><div class='col-viz'>{viz}</div></div>"
        elif viz:
            body = f"<div class='body'><div class='col-points'>{pts}</div><div class='col-viz'>{viz}</div></div>"
        else:
            hm = (f"<div class='heronum' style='font-size:38px;margin:4px 0 16px'>{_fmt(sanitize(s.get('headline_metric', '')))}</div>"
                  if s.get("headline_metric") else "")
            body = f"<div class='body col'>{prog_hero or hm}{pts}</div>"
        cav = ero.get("caveat") if sec == "economics" else None
        caveat_html = f"<div class='caveat'>⚠ {K.e(sanitize(cav))}</div>" if cav else ""
        slides.append(K.slide(
            K.eyebrow(sanitize(s.get("kicker", "") or sec), pg) +
            f"<h2 class='title'>{_fmt(sanitize(s.get('title', '')))}</h2>" + body + caveat_html +
            K.source(sanitize(_sources(bullets))), accent))

    # N+1 · the bottom line -----------------------------------------------------
    if deck.get("bottom_line"):
        slides.append(K.slide(
            K.eyebrow("The bottom line", "▸") +
            "<h2 class='title'>What this means for the franchise.</h2>" +
            f"<div class='body col'><div class='lede' style='font-size:21px;max-width:900px'>{K.e(sanitize(deck.get('bottom_line')))}</div></div>", accent))

    # N+2 · credibility — real proof only (engagement proof → curated capability proofs → methodology) ----
    slides.append(_credibility_slide(deck, accent, dossier))

    # last · the ask ------------------------------------------------------------
    ask = deck.get("closing_ask", "")
    steps = [x.strip() for x in re.split(r"(?:\bthen\b|\.\s+(?=[A-Z]))", ask) if len(x.strip()) > 12][:4]
    steplist = K.points([_fmt(sanitize(_short(x, 30))) for x in steps]) if steps else f"<div class='lede'>{K.e(sanitize(ask))}</div>"
    slides.append(K.slide(
        K.eyebrow("The conversation · a working session", "▸") +
        f"<h2 class='title'>One working session on defending {K.e(drug)} through its cliff.</h2>" +
        f"<div class='body col'>{steplist}</div>" +
        f"<div class='credline'>{K.e(sanitize(_wsclip(deck.get('credibility_line') or deck.get('anti_generic_statement', ''), 220)))}</div>", accent))

    return K.document("\n".join(slides), accent)


if __name__ == "__main__":
    result = json.load(open(sys.argv[1]))
    if "deck" not in result and "result" in result:
        result = result["result"]
    dossier = json.load(open(sys.argv[2]))
    dst = sys.argv[3]
    drug = sys.argv[4] if len(sys.argv) > 4 else (dossier.get("target", {}) or {}).get("brand", "Drug")
    company = sys.argv[5] if len(sys.argv) > 5 else (dossier.get("target", {}) or {}).get("company", "")
    html = render(result, dossier, drug, company)
    open(dst, "w").write(html)
    print(f"rendered agentic deck → {dst} ({html.count(chr(60)+'section')} slides)")
