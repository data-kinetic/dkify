"""report_ir.py — DYNAMIC non-SEC report acquisition via the company IR site.  [CITED]

For firms with NO SEC filing (Roche, Bayer, Boehringer …) the European equivalent of the 10-K is the
audited Annual Report on the company's investor-relations site. This resolves it dynamically — no
hardcoded URLs or figures:

  1. RESOLVE  — derive candidate IR/annual-report URLs from the company NAME (slug → domain → IR paths).
  2. FETCH    — Playwright (a real headless browser) loads the page, getting past Cloudflare/Akamai bot
                 protection that blocks plain HTTP (Bayer/Boehringer return 403 otherwise).
  3. PDF      — find the annual-report PDF link, download it, pdfplumber-extract the financial-statement
                 text (the page densest in grouped numbers = the income statement).
  4. EXTRACT  — reuse report_analyze.claude_extract + the SAME scale-aware substring-verification.

A figure with no verbatim quote in the report is dropped → GAP. Nothing is fabricated.
"""
from __future__ import annotations
import io
import re
import urllib.parse
import urllib.request

from . import ci_lib as L

BROWSER_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
IR_PATHS = ("/investors/annual-reports", "/en/investors/annual-reports", "/investors/annual-report",
            "/investors", "/en/investors", "/investor-relations", "/en/investor-relations",
            "/investors/results", "/human-health/annual-report", "/annualreport24", "/annual-report")


def _domains(company: str):
    """Candidate corporate domains from a (possibly messy) company name. Handles a parenthetical parent
    like 'Genentech (Roche)' → roche.com, and 'Boehringer Ingelheim' → boehringer-ingelheim.com."""
    names = []
    paren = re.search(r"\(([^)]+)\)", company)              # parent in parentheses (the group that reports)
    if paren:
        names.append(paren.group(1))
    base = re.sub(r"\([^)]*\)", "", company).strip()        # name without the parenthetical
    names += [base, base.split()[0] if base.split() else base]
    out = []
    for n in names:
        slug = re.sub(r"[^a-z0-9]+", "-", n.lower()).strip("-")
        for host in (f"www.{slug}.com", f"{slug}.com"):
            if slug and host not in out:
                out.append(host)
    return out


def _fetch_browser(url: str, want_pdf=False):
    """Load a URL through a real headless browser (gets past bot protection)."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True)
        pg = b.new_page(user_agent=BROWSER_UA)
        try:
            pg.goto(url, wait_until="domcontentloaded", timeout=25000)
            pg.wait_for_timeout(1200)
            html = pg.content()
        except Exception:
            html = None
        finally:
            b.close()
    return html


def resolve_ir(company: str):
    """Find an IR/annual-report page that links a PDF. Returns (page_url, html) or (None, None)."""
    for dom in _domains(company):
        for path in IR_PATHS:
            url = f"https://{dom}{path}"
            html = _fetch_browser(url)
            if html and ".pdf" in html.lower() and re.search(r"annual|geschäftsbericht|rapport", html, re.I):
                return url, html
    return None, None


def find_report_pdf(base_url: str, html: str):
    pdfs = re.findall(r'href=["\']([^"\']+\.pdf)', html, re.I)
    def rank(u):
        lu = u.lower()
        return (("annual" in lu or re.search(r"/ar\d|[-_]ar\d|ar2\d", lu) is not None),
                "report" in lu, "financial" in lu)
    for u in sorted(set(pdfs), key=rank, reverse=True):
        full = urllib.parse.urljoin(base_url, u)
        lu = full.lower()
        if "annual" in lu or re.search(r"ar\d|[-_]ar|/ar", lu) or "report" in lu:
            return full
    return None


def pdf_text(url: str) -> str | None:
    """Download the report PDF and extract its text (financial-statements pages are dense in numbers)."""
    try:
        raw = urllib.request.urlopen(
            urllib.request.Request(url, headers={"User-Agent": BROWSER_UA}), timeout=90).read()
    except Exception:
        return None
    try:
        import pdfplumber
        chunks = []
        with pdfplumber.open(io.BytesIO(raw)) as pdf:
            for pg in pdf.pages:
                t = pg.extract_text() or ""
                if t:
                    chunks.append(t)
        return "\n".join(chunks)
    except Exception:
        return None


def analyze_ir(company: str, ticker: str) -> dict | None:
    from . import report_analyze as R
    page_url, html = resolve_ir(company)
    if not html:
        return None
    pdf_url = find_report_pdf(page_url, html)
    if not pdf_url:
        return None
    text = pdf_text(pdf_url)
    if not text or len(text) < 5000:
        return None
    text = R._WS.sub(" ", text)
    window = R.financial_window(text)
    rec = None
    for _ in range(2):
        ext = R.claude_extract(company, "Annual Report", window)
        if ext:
            rec = R.validate(ext, text)
            if rec.get("total_revenue_musd"):
                break
    if not rec or not rec.get("total_revenue_musd"):
        return None
    rec.update({"ticker": ticker, "company": company, "form": "Annual Report",
                "source": f"{company} Annual Report (IR) {pdf_url.split('/')[-1]}"})
    return rec


if __name__ == "__main__":
    import sys
    cfg = L.load_config()
    company = " ".join(a for a in sys.argv[1:] if not a.startswith("-")) or "Roche"
    rec = analyze_ir(company, company.split()[0].upper())
    if rec:
        print(f"  {company}: {rec['currency']} {rec['total_revenue_musd']}M "
              f"({len(rec['revenue_series'])}yr, {len(rec['segments'])}seg, "
              f"LOE={'Y' if rec['loe_acknowledged'] else 'n'}) [{rec['label']}]  src={rec['source']}")
    else:
        print(f"  {company}: GAP (could not resolve/extract IR annual report)")
