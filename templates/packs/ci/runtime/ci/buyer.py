"""buyer.py — real-named commercial buyers from SEC filings (T086, the sell-to graph).

The person BehaviorLabs pitches a patent-cliff defense to is the company's COMMERCIAL
decision-maker — Chief Commercial / Medical / Marketing Officer, a US/region President, a
commercial-EVP, or the CEO (economic buyer). Proxies (DEF 14A) name these officers as
"<Name>, <Title>"; we extract that exact pattern, cited by accession.

PRECISION OVER RECALL: a misattributed name is a fabrication, so we take only the tight
"Name, Title" form, validate the name (two-word person, not the company, not a section
header), and otherwise emit nothing — the persona fallback (buyers.json) fills the gap
with a role-based persona (never a fake name). Runs in the live acquisition path.

  doppler run -p 01-data-kinetic-platform -c dev -- python3 .ci/bin/buyer.py BMY "Bristol Myers Squibb"
"""
from __future__ import annotations
import json
import os
import re
import sys
import urllib.request

from . import cowork

UA = os.environ.get("SEC_USER_AGENT") or os.environ.get("CI_USER_AGENT") or "dk admin@datakinetic.com"

# (display title, match regex, decision driver, tier) — the buyers, operational tier first
# (the reachable brand/regional P&L owner) → strategic → economic.
TITLES = [
    # operational: owns a specific brand/region P&L — the real entry point for a services sale.
    ("EVP, Commercial", r"(?:Executive |Senior )?Vice President,? (?:Global |U\.?S\.? )?Commercial", "runs commercial ops; holds the analytics budget", "operational"),
    ("Regional President", r"President,? (?:U\.?S\.?|United States|Oncology|Worldwide|International|Europe|North America|Intercontinental)", "owns the regional P&L the cliff threatens", "operational"),
    ("General Manager", r"General Manager", "owns the country/brand P&L", "operational"),
    # strategic: owns the franchise-defense strategy company-wide.
    ("Chief Commercial Officer", r"Chief Commercial Officer", "owns the franchise revenue defense at LOE", "strategic"),
    ("Chief Marketing Officer", r"Chief Marketing Officer", "owns brand strategy & prescriber demand", "strategic"),
    ("Chief Medical Officer", r"Chief Medical Officer", "owns medical-affairs & KOL engagement", "strategic"),
    # economic: owns the aggregate cliff impact on earnings.
    ("Chief Executive Officer", r"Chief Executive Officer", "economic buyer; owns the cliff's earnings impact", "economic"),
]
_NAME = r"[A-Z][a-z]+(?:\s+[A-Z]\.?)?\s+[A-Z][a-z]+"            # First [M.] Last — exactly two name words
# tokens that mean the capture is an org / section header / role word, not a person.
_NOT_NAME = {"company", "corporation", "corp", "inc", "holdings", "group", "stock", "exchange",
             "health", "care", "board", "director", "chairman", "committee", "since", "annual",
             "report", "proxy", "officer", "president", "chief", "executive", "vice", "senior",
             "global", "united", "states", "development", "operations", "services", "solutions",
             "sciences", "therapeutics", "pharmaceuticals", "pharma", "aerospace", "procter",
             "lead", "independent", "compensation", "new", "york", "the", "our",
             "sales", "manager", "marketing", "commercial", "general", "regional", "medical",
             "financial", "finance", "operating", "scientific", "strategy", "human", "resources",
             # org / division / unit nouns that fragment into a fake "First Last" (e.g. "…Kline Vaccines")
             "vaccines", "diagnostics", "biologics", "laboratories", "labs", "laboratory", "consumer",
             "animal", "research", "international", "ventures", "division", "unit", "business",
             "products", "brands", "biopharmaceuticals", "biopharma", "biosciences", "genetics",
             "oncology", "immunology", "neuroscience", "cardiovascular", "specialty", "institute"}


def _get(url):
    from . import netcache
    return netcache.get(url, lambda: urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60).read().decode("utf-8", "replace"))


def _exec_window(txt, n=15000):
    """Route to the 10-K 'Executive Officers' TABLE / proxy NEO region by DENSITY — the section
    header also appears in the table of contents (followed by more TOC, not officers), so pick the
    occurrence whose following window is densest in officer-table signals (titles + 'age' + names),
    not the first match."""
    low = txt.lower()
    anchors = ("information about our executive officers", "executive officers of the registrant",
               "executive officers of our company", "information about our executive",
               "our executive officers", "executive officers", "named executive officers")
    positions = []
    for a in anchors:
        s = 0
        while True:
            i = low.find(a, s)
            if i < 0:
                break
            positions.append(i)
            s = i + len(a)
    if not positions:
        return None

    def score(i):
        w = low[i + 20:i + n]                                     # the content AFTER the header
        titles = sum(w.count(k) for k in ("president", "officer", "chief", "vice president", "executive vice"))
        ages = len(re.findall(r"\bage\b", w)) + len(re.findall(r"\b(?:5[0-9]|6[0-9]|4[5-9])\b", w[:4000]))
        return titles + ages

    best = max(set(positions), key=score)
    return txt[best:best + n]


# a President of one of these units does NOT buy the drug franchise — it's a different business entirely.
# (Animal Health, Consumer, Diagnostics, a radiopharma/established-products subsidiary, etc.)
_DROP_DIV = re.compile(r"animal health|consumer health(?:care)?|\bconsumer\b|diagnostics|\brayzebio\b|"
                       r"established products|\bgenerics\b|crop|agricultur|device", re.I)
_RND_DIV = re.compile(r"research laborator|\bresearch\b|\br&d\b|\bdiscovery\b|development organization", re.I)


def _tier_for(title):
    """Map an exact title → buyer tier + decision driver. A President WITH a division/unit qualifier owns
    only that unit (never 'company-wide'); a non-franchise division president is dropped upstream."""
    t = (title or "").lower()
    if "chief executive" in t or re.search(r"\bceo\b", t):
        return "economic", "owns the cliff's aggregate earnings impact"
    if any(k in t for k in ("chief commercial", "chief marketing", "chief medical", "chief strategy",
                            "chief operating", "chief scientific", "chief commercialization")):
        return "strategic", "owns the franchise-defense strategy company-wide"
    if re.match(r"president\b", t) or t.split(",")[0].strip().endswith("president"):
        # the business unit/region is the LAST comma-clause ('…, Innovative Medicine'), NOT the trailing
        # fragment of a multi-title string (which produced ungrammatical garbage like
        # 'owns the worldwide chairman, innovative medicin unit'). Keep the clause's original case.
        oparts = [p.strip() for p in (title or "").split(",") if p.strip()]
        seg_o = (oparts[-1] if len(oparts) > 1
                 else ((title or "")[(title or "").lower().find(" of ") + 4:].strip() if " of " in t else ""))
        seg = seg_o.lower()
        # accept only a clean short unit — reject a clause that is itself a title word (not a real division)
        if seg and len(seg.split()) <= 4 and not re.search(r"\b(chair|officer|president|vice|director|head|chief)\b", seg):
            if _RND_DIV.search(seg):
                return "scientific", "owns R&D / the development organization"
            return "operational", f"owns the {seg_o[:40]} unit"
        return "strategic", "owns the franchise-defense strategy company-wide"   # bare/multi-title President
    if any(k in t for k in ("commercial", "oncology", "human health", "general manager", "market access",
                            "marketing", "sales", "region", "country")):
        return "operational", "owns the brand / region P&L the cliff threatens"
    return "strategic", "senior officer"


# a CEO candidate whose title/quote carries one of these is a non-incumbent (interim/outgoing/etc.) —
# when a clean CEO also exists, this one is NOT the sitting CEO and must lose the seat.
_NON_INCUMBENT = re.compile(r"\binterim\b|\bformer\b|\bacting\b|-elect\b|\boutgoing\b|\bdesignate\b|"
                            r"\bpredecessor\b|\bretir|\bstepp(?:ed|ing) down\b|\btransition", re.I)


def _seat_text(b):
    return ((b.get("role") or b.get("title") or "") + " " + (b.get("quote") or "")).strip()


def _retier_non_ceo(b):
    """Reclassify a CEO-seat LOSER to its TRUE role from its own title/quote (e.g. an interim CEO who is
    really an EVP, Commercial). Strip the CEO words so _tier_for keys off the substantive role; if nothing
    substantive remains, fall back to a senior-officer strategic tier (never a second 'economic'/CEO)."""
    nb = dict(b)
    raw = (b.get("role") or b.get("title") or "")
    # mine a substantive non-CEO title from the role; if the role is ONLY interim/CEO words, fall back to
    # the quote (proxies write the real title there, e.g. "…Executive Vice President, Commercial and Interim CEO")
    def _strip(s):
        s = _NON_INCUMBENT.sub(" ", s or "")
        s = re.sub(r"chief executive officer|\bceo\b", " ", s, flags=re.I)
        s = re.sub(r"[\s,&/]+", " ", s).strip(" ,&/-")
        return re.sub(r"\s+(?:and|&|,)\s*$", "", s, flags=re.I).strip(" ,&/-")   # drop dangling conjunction
    real = _strip(raw)
    if not (real and re.search(r"[A-Za-z]", real)):
        # pull the longest real-title phrase out of the quote (President/VP/Chief-X/General Manager…)
        qm = re.search(r"((?:Executive |Senior )?Vice President[^.;]*|President[^.;,]*|"
                       r"Chief (?!Executive)\w+ Officer|General Manager[^.;,]*|EVP[^.;,]*|SVP[^.;,]*)",
                       b.get("quote") or "", re.I)
        if qm:
            real = _strip(qm.group(1))
    if real and re.search(r"[A-Za-z]", real):
        tier, driver = _tier_for(real)
        if tier == "economic":                                     # real title still reads CEO → demote
            tier, driver = "strategic", "senior officer (not the sitting CEO)"
        nb["role"], nb["tier"], nb["decision_driver"] = _role_clip(real), tier, driver
    else:
        nb["tier"], nb["decision_driver"] = "strategic", "senior officer (not the sitting CEO)"
    return nb


def _dedup_ceo(out):
    """Single incumbent per CEO seat: when >1 candidate maps to the economic (CEO) tier, keep the one
    that is NOT interim/former/acting/-elect and RECLASSIFY the loser(s) to their real role (title-based,
    never name-based) instead of dropping them — so a duplicate 'Interim CEO' who is really an EVP is kept
    as that EVP and only ONE CEO survives. Deterministic + idempotent."""
    ceos = [b for b in out if b.get("tier") == "economic"]
    if len(ceos) <= 1:
        return out
    clean = [b for b in ceos if not _NON_INCUMBENT.search(_seat_text(b))]
    keep = (clean or ceos)[0]                                       # all flagged → keep first, demote rest
    res = []
    for b in out:
        if b.get("tier") != "economic" or b is keep:
            res.append(b)
        else:
            res.append(_retier_non_ceo(b))                         # loser → its real (non-CEO) role
    return res


def clean_buyers(buyers, company=None):
    """Repair a pinned buyer list against the current rules (no re-extraction): drop hallucinated/org-word
    names, drop non-franchise division presidents, re-tier division titles, and keep a single incumbent
    per CEO seat (prefer the non-interim; reclassify the loser to its real role). Deterministic + idempotent."""
    out = []
    for b in buyers or []:
        name, role = b.get("name", ""), b.get("role", "") or b.get("title", "")
        # drop org-fragment / denylisted "names" (e.g. "Kline Vaccines") — validate ANY two-word name,
        # not only ones already flagged named (buyers_real sets named=True only later).
        if name and len(name.split()) >= 2 and not _valid(name, company):
            continue
        if _DROP_DIV.search(role):                                 # head of a non-drug business unit → not a buyer
            continue
        tier, driver = _tier_for(role)
        nb = dict(b); nb["tier"], nb["decision_driver"] = tier, driver
        out.append(nb)
    return _dedup_ceo(out)


# NOTE: the exec-officer extraction prompt now lives in the agent contract `.ci/agents/buyer-finder.md`
# (the INCLUDE/EXCLUDE rules + the `{"people":[…]}` extraction output), loaded by cowork.run — no inline
# prompt here. The deterministic substring-verify, denylist, tier/driver, and CEO-dedup stay below.


def buyers_agentic(ticker, company=None, limit=8):
    """Real named commercial buyers via agentic extraction of the SEC exec-officers section, every
    name + title substring-verified against the filing (0 fabrication). GAP-safe ([])."""
    cik = _cik(ticker)
    if not cik:
        return []
    text, src = None, None
    for forms in (("10-K", "20-F"), ("DEF 14A",)):                # the 10-K officer table first
        a, d, fm = _latest(cik, forms)
        if not d:
            continue
        try:
            html = _get(f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{a.replace('-', '')}/{d}")
        except Exception:
            continue
        win = _exec_window(_text(html))
        if win:
            text, src = win, f"SEC {fm} {a}"
            break
    if not text:
        return []
    # the named-officer extraction runs through the one hardened cowork runner, which loads
    # `.ci/agents/buyer-finder.md` + validates the `{"people":[…]}` extraction shape.
    people = (cowork.run("buyer-finder",
                         {"company": company or ticker, "filing_text": text[:15000]},
                         schema="buyer-extract.schema.json", timeout=180) or {}).get("people", [])
    if not people:
        return []
    srcn = re.sub(r"\s+", " ", text).lower()
    res, seen = [], set()
    for p in people:
        name = (p.get("name") or "").strip()
        title = (p.get("title") or "").strip()
        q = re.sub(r"\s+", " ", p.get("quote", "")).lower()
        nl = name.lower()
        if not name or len(name.split()) < 2 or nl in seen:
            continue
        if nl not in srcn:                                        # name substring-verified in the filing
            continue
        if name.split()[-1].lower() not in q or not _valid(name, company):   # quote names them + denylist
            continue
        seen.add(nl)
        tier, driver = _tier_for(title)
        cq = _own_line(_clean_ent(p.get("quote", "")), name)       # the person's OWN name+title clause only
        res.append({"name": _clean_ent(name), "role": _role_clip(_clean_ent(title)) or "Executive Officer",
                    "decision_driver": driver, "tier": tier, "named": True, "source": src,
                    "quote": cq, "quotes": [{"text": cq, "source": src}] if cq else []})
    res = _dedup_ceo(res)                                          # one sitting CEO; demote interim/former
    from . import leadership as _lk
    for b in res:
        b["linkedin"] = _lk.linkedin_url(b["name"], company or ticker)
    return res[:limit]


def _clean_ent(s):
    """Decode the few HTML entities that survive the tag-strip (&amp; &#160; …) for display."""
    return (re.sub(r"&#?\w+;", lambda m: {"&amp;": "&", "&#160;": " ", "&#38;": "&"}.get(m.group(0), " "),
                   s or "").replace("  ", " ").strip())


def _role_clip(s, n=78):
    """Clip a title for display WITHOUT severing a word — a chopped 'Head of Develop' reads sloppy on the
    page (audit). Most exec titles fit n; only a genuinely long one is trimmed, on a word boundary."""
    s = (s or "").strip()
    if len(s) <= n:
        return s
    return s[:n].rsplit(" ", 1)[0].rstrip(",;·-") + "…"


def _own_line(quote, name):
    """Reduce a quote to the ONE sentence/clause that names THIS person — never shared company CD&A prose.
    Splits on sentence/clause boundaries and keeps only the segment containing the person's surname; if no
    segment names them, return '' (no quote) rather than attach company-level boilerplate to an individual.
    Deterministic + idempotent."""
    q = (quote or "").strip()
    if not q:
        return ""
    last = (name or "").split()[-1].lower() if name else ""
    if not last:
        return q[:200]
    segs = re.split(r"(?<=[.;])\s+|(?:\s+[–—]\s+)", q)             # sentence/semicolon/dash-clause splits
    owned = [s for s in segs if last in s.lower()]
    if owned:
        return min(owned, key=len).strip()[:200]                  # the tightest clause that names them
    return q[:200] if last in q.lower() else ""                   # no clause owns them → drop, don't fabricate


# ── pinned agentic named-buyer store (read by the buyers stage) ───────────────
def _pin_path():
    from . import ci_lib as L
    return L.PROJECT / ".ci" / "run" / "enrichment" / "buyers_named.json"


def load_pinned():
    from . import ci_lib as L
    p = _pin_path()
    return L.read_json(p) if p.exists() else {}


def pin_all(tickers_companies, force=False):
    """Agentic named-buyer extraction across companies → pinned enrichment/buyers_named.json
    (ticker → [named buyers]). Incremental + resumable, same pattern as successor/transcripts."""
    from . import ci_lib as L
    pinned = load_pinned()
    items = list(tickers_companies.items())
    for i, (tkr, company) in enumerate(items):
        if not force and tkr in pinned:
            print(f"  [{i+1}/{len(items)}] {tkr}: pinned (skip)", flush=True)
            continue
        try:
            buyers = buyers_agentic(tkr, company)
        except Exception:
            buyers = []
        pinned[tkr] = buyers
        L.write_json(_pin_path(), pinned)
        print(f"  [{i+1}/{len(items)}] {tkr}: {len(buyers)} named buyer(s)"
              + (f" — {buyers[0]['name']} ({buyers[0]['tier']})" if buyers else " (GAP — exec section not parsed)"),
              flush=True)
    return pinned


def _cik(ticker):
    for row in json.loads(_get("https://www.sec.gov/files/company_tickers.json")).values():
        if row["ticker"].upper() == ticker.upper():
            return str(row["cik_str"]).zfill(10)
    return None


def _latest(cik, forms):
    r = json.loads(_get(f"https://data.sec.gov/submissions/CIK{cik}.json"))["filings"]["recent"]
    for form, acc, doc in zip(r["form"], r["accessionNumber"], r["primaryDocument"]):
        if form in forms:
            return acc, doc, form
    return None, None, None


def _text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def _valid(name, company):
    toks = [t for t in re.findall(r"[A-Za-z]+", name)]
    if len(toks) < 2 or len(name) > 32:
        return False
    if any(t.lower() in _NOT_NAME for t in toks):               # section/role/org word → not a person
        return False
    cn = set(re.findall(r"[a-z]+", (company or "").lower()))
    if cn and sum(t.lower() in cn for t in toks) >= max(1, len(toks) - 1):  # ≈ the company name
        return False
    return True


def buyers_for(ticker, company=None, limit=4):
    """Real-named commercial buyers (proxy → 10-K). GAP-safe ([]) → persona fallback upstream."""
    cik = _cik(ticker)
    if not cik:
        return []
    # Scan BOTH the proxy (CD&A) AND the 10-K (its "Executive Officers" table) — the proxy names
    # only NEOs, the 10-K names the full officer slate, so the union lifts recall (T030). Precision
    # is unchanged: the same "Name, Title" pattern + _valid denylist gate every candidate.
    docs = []
    for forms in (("DEF 14A",), ("10-K", "20-F")):
        a, d, fm = _latest(cik, forms)
        if d:
            docs.append((a, d, fm))
    if not docs:
        return []
    out, seen = [], set()
    for acc, doc, form in docs:
        try:
            html = _get(f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc}")
        except Exception:
            continue
        txt = _text(html)
        # prose "Name, Title" (NEOs). Scanning both the proxy AND the 10-K is the harmless recall
        # lever; the precision denylist (_valid) gates every candidate. (The 10-K Executive-Officers
        # TABLE is too format-variable to parse without fabricating non-person rows like "Sales
        # Manager" — that needs a sales-intelligence source; the company-level profile covers the gap.)
        for disp, title_re, driver, tier in TITLES:
            for mtch in re.finditer(rf"({_NAME}),?\s+(?:our\s+|the\s+)?{title_re}", txt):
                name = mtch.group(1).strip()
                if name.lower() in seen or not _valid(name, company):
                    continue
                seen.add(name.lower())
                out.append({"name": name, "role": disp, "decision_driver": driver,
                            "tier": tier, "source": f"SEC {form} {acc}"})
                break
    # (c) the company's own leadership page (server-rendered) — lifts recall beyond the ~5/57 SEC
    # proxies; cited to the page URL, precision-gated the same way (T030/T031).
    try:
        from . import leadership
        for b in leadership.leaders(ticker, company or ticker):
            if b["name"].lower() in seen:
                continue
            seen.add(b["name"].lower())
            out.append({"name": b["name"], "role": b["role"], "decision_driver": "commercial decision-maker",
                        "tier": "strategic", "source": b["source"], "linkedin": b["linkedin"]})
    except Exception:
        pass
    out = _dedup_ceo(out)                                          # one sitting CEO; demote interim/former
    # every named buyer gets a LinkedIn connect link (constructed search URL, not a scraped fact)
    from . import leadership as _lk
    for b in out:
        b.setdefault("linkedin", _lk.linkedin_url(b["name"], company or ticker))
    return out[:max(limit, 8)]


if __name__ == "__main__":
    if "--all" in sys.argv:                                       # agentic batch over the universe
        from . import ci_lib as L
        from . import stages as S
        cfg = L.load_config()
        tc = {}
        for m in S.load_universe(cfg):
            if S.geo_allowed(m["hq_country"]) and len(m["ticker"]) <= 5 and m["ticker"].isupper():
                tc.setdefault(m["ticker"], m["company"])
        pin_all(tc, force="--force" in sys.argv)
    else:
        bs = buyers_agentic(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None) or \
            buyers_for(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
        for b in bs:
            print(f"  {b['name']:24} {b['role']:30} | {b['tier']:11} | {b['source']}")
        if not bs:
            print("  (none disclosed with confidence — persona fallback)")
