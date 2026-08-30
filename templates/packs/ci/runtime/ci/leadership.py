"""leadership.py — named execs from the company's own leadership page + a LinkedIn connect link (005).

SEC proxies name only ~5/57 companies. Many pharmas publish their C-suite on a leadership/team page;
where that page is server-rendered (not a JS SPA) we extract Name+Title, CITED to the page URL (the
name is a substring of the fetched HTML). JS-rendered pages / unknown URLs → GAP (the honest unlock
for regional-director names is a people-data source — ZoomInfo/Apollo — out of v1 scope).

Every buyer also gets a LinkedIn people-SEARCH link (the rep's connect path) — a constructed URL,
never scraped profile data, never a claimed fact. ToS-safe + anti-hallucination-safe.
"""
from __future__ import annotations
import os
import re
import urllib.parse
import urllib.request

UA = os.environ.get("SEC_USER_AGENT") or "Mozilla/5.0 dk admin@datakinetic.com"
DOMAIN = {
    "BMY": "bms.com", "AZN": "astrazeneca.com", "NVS": "novartis.com", "ABBV": "abbvie.com",
    "MRK": "merck.com", "PFE": "pfizer.com", "GILD": "gilead.com", "JNJ": "jnj.com",
    "LLY": "lilly.com", "AMGN": "amgen.com", "BAYRY": "bayer.com", "BI": "boehringer-ingelheim.com",
    "SNY": "sanofi.com", "GSK": "gsk.com", "NVO": "novonordisk.com", "TAK": "takeda.com",
    "RHHBY": "roche.com", "VRTX": "vrtx.com", "REGN": "regeneron.com", "BIIB": "biogen.com",
    "JAZZ": "jazzpharma.com", "TEVA": "tevapharm.com", "UCB": "ucb.com", "ALKS": "alkermes.com",
}
PATHS = ["/about/leadership", "/about-us/leadership", "/about-us/leadership.html", "/leadership",
         "/our-leadership", "/about/our-leadership", "/who-we-are/leadership", "/company/leadership",
         "/about/leadership.html", "/our-company/leadership", "/about-us/our-leadership"]
TITLE_RE = (r"Chief (?:Executive|Commercial|Marketing|Medical|Financial|Operating|Scientific|Data|"
            r"Digital|Strategy) Officer|President,? (?:U\.?S\.?|United States|Oncology|International)|"
            r"(?:Executive |Senior )?Vice President,? [A-Z][a-z]+")
NAME = r"[A-Z][a-z]+(?:\s+[A-Z]\.?)?\s+[A-Z][a-z]+"
_NOT = {"chief", "officer", "president", "vice", "senior", "executive", "global", "united", "states",
        "board", "director", "company", "leadership", "team", "our", "the", "sales", "manager",
        "commercial", "medical", "financial", "operating", "scientific", "data", "digital", "marketing"}


def linkedin_url(name, company):
    return "https://www.linkedin.com/search/results/people/?keywords=" + urllib.parse.quote(f"{name} {company}")


def _get(url):
    from . import netcache
    return netcache.get(url, lambda: urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30).read().decode("utf-8", "replace"))


def _render(url):
    """Render a JS-SPA leadership page with headless chromium (the company's OWN public page — not
    LinkedIn). Optional: no Playwright → None (page stays GAP). Cached so re-runs don't re-render."""
    from . import netcache

    def go():
        try:
            from playwright.sync_api import sync_playwright
        except Exception:
            return ""
        try:
            with sync_playwright() as p:
                b = p.chromium.launch(headless=True)
                pg = b.new_page(user_agent=UA)
                pg.goto(url, wait_until="networkidle", timeout=25000)
                html = pg.content()
                b.close()
                return html
        except Exception:
            return ""
    return netcache.get("render:" + url, go) or None


def _valid(name):
    toks = re.findall(r"[A-Za-z]+", name)
    return len(toks) >= 2 and len(name) <= 34 and not any(t.lower() in _NOT for t in toks)


def leaders(ticker, company, limit=6):
    """Named execs from the company leadership page (cited to the URL) + LinkedIn links. GAP-safe ([])."""
    dom = DOMAIN.get(ticker)
    if not dom:
        return []
    for path in PATHS:
        url = f"https://www.{dom}{path}"
        try:
            html = _get(url)
        except Exception:
            html = None
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html or ""))
        if len(re.findall(TITLE_RE, text)) < 2:           # urllib got a JS shell → render the page
            html = _render(url)
            if not html:
                continue
            text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
            if len(re.findall(TITLE_RE, text)) < 2:       # still nothing → wrong page, GAP
                continue
        out, seen = [], set()
        for m in re.finditer(rf"({NAME})[\s,–—-]{{1,3}}((?:{TITLE_RE}))", text):
            name, title = m.group(1).strip(), re.sub(r"\s+", " ", m.group(2)).strip()
            if name.lower() in seen or not _valid(name):
                continue
            seen.add(name.lower())
            out.append({"name": name, "role": title, "source": f"{company} leadership page {url}",
                        "linkedin": linkedin_url(name, company), "named": True, "via": "leadership-page"})
        if out:
            return out[:limit]
    return []


if __name__ == "__main__":
    import sys
    for b in leaders(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else sys.argv[1]):
        print(f"  {b['name']:24} {b['role'][:34]:34} | {b['linkedin'][:60]}")
