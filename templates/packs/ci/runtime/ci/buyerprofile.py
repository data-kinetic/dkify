"""buyerprofile.py — buyer engagement profile from public statements (004, T010-T013).

For a buyer (named exec, or the company as a whole), derive — every trait CITED or GAP, never
inferred psychology:
  - primary_priority   ← the proxy CD&A incentive metrics (what they're paid to deliver)
  - background         ← the proxy exec bio (commercial/scientific/financial/operations)
  - communication_style← theme frequency over leadership's own quotes (MD&A / 8-K), cited
  - engagement_angle   ← manifest (capabilities.yaml buyer_engagement), priority → how to open
  - quotes             ← 1-3 verbatim cited statements

Public, on-the-record sources only (SEC proxy / 10-K MD&A). Reuses buyer.py's EDGAR fetch.

  doppler run -p 01-data-kinetic-platform -c dev -- python3 .ci/bin/buyerprofile.py BMY "Bristol Myers Squibb"
"""
from __future__ import annotations
import re
import sys

from . import ci_lib as L

# incentive-metric keyword → the revealed priority. Scanned within the CD&A incentive context.
PRIORITY_KW = [
    ("revenue-growth", r"(?:total |net )?(?:revenue|net sales|product sales|top.?line|sales growth)"),
    ("innovation-pipeline", r"(?:pipeline|r&d|research and development|product launch|regulatory (?:approval|milestone)|clinical milestone|new molecular|innovation)"),
    ("shareholder-TSR", r"(?:total shareholder return|\btsr\b|relative tsr|shareholder value)"),
    ("margin-efficiency", r"(?:operating margin|gross margin|non-?gaap (?:eps|earnings|income|operating)|earnings per share|\beps\b|operating income|cost discipline|productivity|free cash flow)"),
    ("access-equity", r"(?:patient access|patients reached|health equity|access to medicines)"),
]
_INCENTIVE = re.compile(r"(annual incentive|performance metric|performance measure|incentive plan|"
                        r"incentive award|performance goal|corporate goal|scorecard)", re.I)
STYLE_KW = [
    ("visionary", r"(transform|reimagine|pioneer|breakthrough|future of|bold|aspiration|vision)"),
    ("cautious", r"(disciplined|prudent|headwind|risk|cautious|challenging environment|uncertainty)"),
    ("operator", r"(execution|operational|operating discipline|deliver(?:ed|ing)?|efficiency|productivity)"),
]
BACKGROUND_KW = [
    ("scientific", r"(\bm\.?d\.?\b|\bph\.?d\.?\b|chief medical|chief scientific|research and development|clinical development|head of research)"),
    ("financial", r"(chief financial|\bcfo\b|treasurer|controller|head of finance|accounting)"),
    ("operations", r"(chief operating|\bcoo\b|operations|supply chain|manufacturing|technical operations)"),
    ("commercial", r"(chief commercial|chief marketing|commercial operations|head of commercial|sales and marketing|general manager)"),
]


def _angle(priority):
    for be in L.load_capabilities().get("buyer_engagement", []):
        if be.get("priority") == priority:
            return be.get("angle", "")
    return "Lead with the franchise-defense thesis."


def _proxy_text(ticker):
    from . import buyer
    cik = buyer._cik(ticker)
    if not cik:
        return "", ""
    for forms in (("DEF 14A",), ("10-K", "20-F")):
        acc, doc, form = buyer._latest(cik, forms)
        if doc:
            try:
                html = buyer._get(f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc}")
                return buyer._text(html), f"SEC {form} {acc}"
            except Exception:
                return "", ""
    return "", ""


def _priority(txt, src):
    """Dominant incentive priority + a cited quote, from the CD&A incentive context. GAP-safe."""
    ctx = []
    for m in _INCENTIVE.finditer(txt):
        ctx.append(txt[max(0, m.start() - 300): m.end() + 400])
    blob = " ".join(ctx)
    if not blob:
        return "GAP", None
    best, bestn = "GAP", 0
    for prio, pat in PRIORITY_KW:
        n = len(re.findall(pat, blob, re.I))
        if n > bestn:
            best, bestn = prio, n
    if not bestn:
        return "GAP", None
    q = next((_clean_quote(c) for c in ctx if re.search(dict(PRIORITY_KW)[best], c, re.I)), None)
    return best, ({"text": q, "source": src} if q else None)


def _clean_quote(s):
    """Trim a window to a clean sentence-ish start (drop a leading partial word)."""
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^[a-z0-9&;#\s\W]{0,30}?(?=[A-Z])", "", s, count=1)   # start at a capitalized word
    return s[:200].strip()


def _style(txt, src):
    """Dominant leadership communication style by keyword FREQUENCY (proxies skew visionary, so
    first-match overcounts it); data-driven competes via metric density. Cited quote, GAP-safe."""
    head = txt[:60000]
    scores = {label: len(re.findall(pat, head, re.I)) for label, pat in STYLE_KW}
    scores["data-driven"] = len(re.findall(r"\b\d+(?:\.\d+)?\s*%|\$\s?\d", head)) // 6
    style = max(scores, key=scores.get) if any(scores.values()) else "GAP"
    if style == "GAP":
        return "GAP", None
    q = None
    if style in dict(STYLE_KW):
        m = re.search(r"[^.]{0,160}" + dict(STYLE_KW)[style] + r"[^.]{0,80}\.", txt, re.I)
        if m:
            q = {"text": _clean_quote(m.group(0)), "source": src}
    return style, q


ROLE_BG = [("commercial", r"commercial|marketing|brand|sales"),
           ("scientific", r"medical|scientific|research|clinical|r&d"),
           ("financial", r"financial|finance|\bcfo\b"),
           ("operations", r"operating|operations|\bcoo\b|supply|manufacturing|technical")]


def _background(txt, name, role):
    if role:                                              # the known title is the strongest signal
        bg = next((b for b, pat in ROLE_BG if re.search(pat, role, re.I)), None)
        if bg:
            return bg
    if not name:
        return "GAP"
    m = re.search(re.escape(name) + r".{0,400}", txt, re.I)   # else scan the bio window
    return next((label for label, pat in BACKGROUND_KW if re.search(pat, m.group(0) if m else "", re.I)), "GAP")


def profile_for(ticker, company, exec_name=None, role=None, tier="operational"):
    """A BuyerProfile dict (person if exec_name else company). Cited-or-GAP."""
    txt, src = _proxy_text(ticker)
    if not txt:
        return None
    priority, pq = _priority(txt, src)
    style, sq = _style(txt, src)
    bg = _background(txt, exec_name, role)
    quotes = [q for q in (pq, sq) if q][:3]
    return {
        "level": "person" if exec_name else "company",
        **({"name": exec_name, "role": role} if exec_name else {}),
        "tier": tier,
        "primary_priority": priority, "background": bg, "communication_style": style,
        "engagement_angle": _angle(priority),
        "quotes": quotes, "sources": [src],
    }


def company_profile(ticker, company):
    """The company-level profile (one proxy parse): priority/style/quotes shared by all its
    buyers. Per-exec background is layered on at attach time (enrich). GAP-safe (None)."""
    return profile_for(ticker, company)


_XBRL_NOISE = re.compile(
    r"\bMember\b|\d{10}|\d{4}-\d{2}-\d{2}\s+\d{4}-\d{2}-\d{2}|"      # XBRL entity tags / CIK / period contexts
    r"\b[a-z]{2,6}:[A-Z]\w+|^\s*[a-z]{2,}(?:,|\s+\w+,)")             # ns:Concept prefixes / severed mid-word starts
_GOOD_QUOTE = re.compile(r"[A-Za-z]")


def _clean_company_quotes(quotes):
    """Drop XBRL/filing-index boilerplate quotes (raw entity tags, CIK digits, period contexts, sentences
    severed mid-word) so a buyer's 'company_statement' carries only real positioning prose — never the
    '…HoldingGmbhMember 2025-01-01 0000901832 azn:…' noise the CD&A extractor sometimes captures. A list of
    {text,source} dicts (or strings); returns the same shape, junk removed (→ [] = honest GAP)."""
    out = []
    for q in (quotes or []):
        t = q.get("text", "") if isinstance(q, dict) else str(q)
        if t and _GOOD_QUOTE.search(t) and not _XBRL_NOISE.search(t):
            out.append(q)
    return out


def enrich(buyer, cprofile):
    """Merge a company profile onto a buyer record; background from the buyer's own role."""
    if not cprofile:
        return buyer
    role = buyer.get("role", "")
    bg = next((b for b, pat in ROLE_BG if re.search(pat, role, re.I)), "GAP")
    # #18 — a NAMED person's quotes[] must carry ONLY their own cited line (the name+title statement,
    # already in 'quote'), NEVER the shared company-level CD&A prose — that boilerplate is byte-identical
    # across every exec and falsely "quotes" each one saying the same thing. The company statement is
    # carried separately and explicitly labelled, not attributed to the individual.
    own = buyer.get("quotes")
    if not own and buyer.get("named"):
        from .buyer import _own_line                            # the module (the param 'buyer' shadows the name)
        line = _own_line(buyer.get("quote", ""), buyer.get("name", ""))
        own = [{"text": line, "source": buyer.get("source", "")}] if line else []
    elif not own:
        own = _clean_company_quotes(cprofile.get("quotes", []))   # a role-based persona may carry the company line
    return {**buyer,
            "level": "person" if buyer.get("named") else "company",
            "primary_priority": cprofile.get("primary_priority", "GAP"),
            "background": bg,
            "communication_style": cprofile.get("communication_style", "GAP"),
            "engagement_angle": cprofile.get("engagement_angle", _angle("GAP")),
            "quotes": _clean_company_quotes(own) if not buyer.get("named") else own,  # person's OWN line only
            "company_statement": _clean_company_quotes(cprofile.get("quotes", [])),   # company CD&A, XBRL-noise filtered
            "profile_sources": cprofile.get("sources", [])}


if __name__ == "__main__":
    import json
    p = profile_for(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "",
                    sys.argv[3] if len(sys.argv) > 3 else None)
    print(json.dumps(p, indent=1) if p else "GAP — no proxy/10-K")
