"""jpdrugrev.py — per-drug revenue for Japanese pharma from EDINET filings + earnings transcripts.  [CITED]

The 7 TSE-listed majors (Astellas/Chugai/Daiichi Sankyo/Eisai/Otsuka/Shionogi/Takeda) don't file with
SEC (except Takeda's 20-F), so the SEC revenue pipeline leaves their drugs (Xtandi, Enhertu, Rexulti…)
GAP. Their public financials live in EDINET (有価証券報告書) + earnings calls — provided locally under
JP_PHARMA_DIR. The Claude cowork harness reads BOTH Japanese EDINET and English transcripts (it knows
Xtandi=イクスタンジ), extracts each drug's most-recent annual WORLDWIDE revenue with a verbatim quote,
substring-verifies it against the source, and records the native figure + a noted JPY→USD conversion.
Cited-or-GAP, never fabricated.

  JP_PHARMA_DIR='/path/to/Japan Pharma' python3 .ci/bin/jpdrugrev.py --all
  JP_PHARMA_DIR=... python3 .ci/bin/jpdrugrev.py DSNKY        # one company
"""
from __future__ import annotations
import glob
import json
import os
import re
import subprocess
import sys

from . import ci_lib as L

CLAUDE = os.environ.get("CLAUDE_BIN") or "claude"
# NO DEFAULT PATH. This shipped as a literal `/Users/<someone>/Downloads/Japan Pharma` — one
# person's machine, baked into a template every project installs. On anybody else's machine the
# directory does not exist, so `enrich` printed "not found — skipping" and returned None: a
# corpus nobody configured is indistinguishable, in the output, from a corpus that is configured
# and empty. Unset is now its own state, and the message below says which one you are in.
JP_DIR = os.environ.get("JP_PHARMA_DIR") or None
JPY_USD = float(os.environ.get("JPY_USD", "150"))            # FY2025 ≈ average; noted as ESTIMATED on convert
WINDOW = 52_000

# the Japanese majors don't file with SEC (the SEC-validated remap rejects their OTC ADRs), so their
# drugs keep a raw applicant-string ticker — match by COMPANY NAME and assign the ADR ticker here.
# name fragment → (ADR ticker, folder fragment)
JP_COMPANIES = {
    "astellas": ("ALPMY", "Astellas"), "chugai": ("CHGCY", "Chugai"), "daiichi": ("DSNKY", "Daiichi"),
    "eisai": ("ESALY", "Eisai"), "otsuka": ("OTSKY", "Otsuka"), "shionogi": ("SGIOY", "Shionogi"),
    "takeda": ("TAK", "Takeda"),
}
TICKER_FOLDER = {adr: folder for adr, folder in JP_COMPANIES.values()}


def _jp_company(m):
    """(adr_ticker, folder_fragment) for a molecule whose applicant/company is a Japanese major, else None."""
    blob = (m.get("company", "") + " " + m.get("parent_company", "") + " " + m.get("ticker", "")).lower()
    for frag, (adr, folder) in JP_COMPANIES.items():
        if frag in blob:
            return adr, folder
    return None


def _company_dir(ticker):
    folder = TICKER_FOLDER.get(ticker)
    if not folder:
        return None
    for d in glob.glob(os.path.join(JP_DIR, "*")):
        if os.path.isdir(d) and folder.lower() in os.path.basename(d).lower():
            return d
    return None


def _read(p):
    try:
        return open(p, encoding="utf-8", errors="replace").read()
    except Exception:
        return ""


def _revenue_windows(text, brands, n=2, span=9000):
    """Sample the revenue-dense regions of a (JP or EN) file — around sales anchors + brand names."""
    low = text.lower()
    anchors = ["売上収益", "売上高", "販売実績", "セグメント", "product sales", "net sales", "revenue",
               "売上", "百万円", "億円"] + [b.lower() for b in brands if len(b) >= 4]
    pos = []
    for a in anchors:
        s = 0
        while len(pos) < 400:
            i = (text if not a.isascii() else low).find(a, s)
            if i < 0:
                break
            pos.append(i)
            s = i + len(a)
    if not pos:
        return text[:span]

    def score(i):
        w = low[i:i + span]
        return (sum(1 for b in brands if len(b) >= 4 and b.lower() in w) * 8
                + w.count("million") + w.count("billion") + (text[i:i + span].count("億") + text[i:i + span].count("百万")))
    pos = sorted(set(pos), key=score, reverse=True)
    out, used = [], set()
    for i in pos:
        block = max(0, i - 1500)
        if any(abs(block - u) < span for u in used):
            continue
        out.append(text[block:block + span])
        used.add(block)
        if len(out) >= n:
            break
    return "\n[…]\n".join(out)


def _corpus(ticker, brands):
    """Routed corpus from the company's EDINET filings (largest first) + the 2 most-recent transcripts."""
    d = _company_dir(ticker)
    if not d:
        return "", None
    edinet = sorted(glob.glob(os.path.join(d, "EDINET*", "*.md")), key=lambda p: -os.path.getsize(p))
    trans = sorted(glob.glob(os.path.join(d, "Transcripts*", "*.md")), reverse=True)
    fin = glob.glob(os.path.join(d, "Financials*", "*.md"))
    parts, src = [], []
    for p in (edinet[:1] + trans[:2] + fin[:1]):
        t = _read(p)
        if t:
            parts.append(f"=== SOURCE: {os.path.basename(p)} ===\n" + _revenue_windows(t, brands))
            src.append(os.path.basename(p))
    corpus = "\n\n".join(parts)[:WINDOW]
    return corpus, "; ".join(src)


PROMPT = """You are extracting WORLDWIDE annual product revenue for the Japanese pharmaceutical company
{company} from its EDINET annual report (有価証券報告書) and earnings-call transcripts below. The TEXT
mixes Japanese and English; Japanese figures use 億円 (=100 million yen) and 百万円 (=million yen);
English may say e.g. "JPY 152.2 billion". Japanese drug names: Xtandi=イクスタンジ, Enhertu=エンハーツ,
Rexulti=レキサルティ, Veozah=ベオーザ, Izervay, etc.

For EACH drug below, find its MOST-RECENT full-year WORLDWIDE revenue as stated, convert it to
US-dollar MILLIONS (use ≈150 JPY per USD for yen figures: ¥152.2 billion ≈ $1,015M; ¥2,000億 = ¥200bn
≈ $1,333M), and copy the exact `quote` — a substring lifted CHARACTER-FOR-CHARACTER from the TEXT
(Japanese or English) — that contains the drug name AND its native revenue figure. If a drug's revenue
is NOT in the TEXT, OMIT it. NEVER invent a figure.

Output ONLY a JSON object mapping each drug name EXACTLY as given to
{{"value_musd":<USD millions>,"native":"<the native figure, e.g. JPY 152.2 billion>","quote":"<verbatim>"}}.

DRUGS: {drugs}

TEXT:
{text}
"""


def _norm(s):
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def _qnums(s):
    """Numbers in a quote, format-agnostic incl. Japanese 億/百万 markers handled by the caller."""
    from . import report_analyze as R
    return R._qnums(s)


def extract(ticker, company, drugs):
    brands = [b for b, _ in drugs]
    corpus, src = _corpus(ticker, brands)
    if not corpus:
        return {}
    srcn = _norm(corpus)
    out = {}
    for _ in range(2):
        prompt = PROMPT.format(company=company, drugs=", ".join(brands), text=corpus)
        try:
            r = subprocess.run([CLAUDE, "-p"], input=prompt, capture_output=True, text=True, cwd="/tmp", timeout=240)
            m = re.search(r"\{.*\}", r.stdout or "", re.S)
            d = json.loads(m.group(0)) if m else {}
        except Exception:
            d = {}
        for brand, _inn in drugs:
            if brand in out:
                continue
            rec = d.get(brand) or next((v for k, v in d.items() if k.lower().split(" (")[0].strip() == brand.lower()), None) or {}
            v, native, q = rec.get("value_musd"), (rec.get("native") or ""), rec.get("quote", "")
            if not v or not q or float(v) < 5 or _norm(q) not in srcn:    # quote must be in the source (anti-fabrication)
                continue
            if not re.search(r"\d", q) or not re.search(r"円|億|百万|billion|million|¥|jpy|usd|\$", q, re.I):
                continue                                      # the quote must carry a real revenue figure + unit
            jpy = bool(re.search(r"円|億|百万|jpy|¥", q, re.I)) and not re.search(r"usd|\$", q)
            out[brand] = {"value_musd": round(float(v), 1), "currency": "JPY" if jpy else "USD",
                          "value_native": native, "quote": q[:220], "source": src,
                          # date the rate basis so a stale FX assumption is visible (the rate drifts; the
                          # figure is labelled ESTIMATED, the conversion is reproducible from the basis).
                          "fx": (f"≈{JPY_USD:.0f} JPY/USD (FY2025 avg)" if jpy else None)}
        if len(out) >= len(drugs):
            break
    return out


def enrich(path):
    """Fill revenue for the Japanese companies' at-risk drugs from EDINET/transcripts. Idempotent."""
    if not JP_DIR:
        print(
            "jpdrugrev: JP_PHARMA_DIR is not set, so no Japanese filings were read. "
            "This is NOT the same as finding none — set it to the transcript corpus "
            "(see this module's docstring) or the Japanese majors stay unenriched."
        )
        return None
    if not os.path.isdir(JP_DIR):
        print(f"jpdrugrev: JP_PHARMA_DIR points at {JP_DIR}, which does not exist — skipping.")
        return None
    uni = L.read_json(path)
    mols = uni.get("molecules", [])
    by_tkr = {}
    for m in mols:
        jp = _jp_company(m)
        if jp and not (m.get("filing") or {}).get("extraction"):
            by_tkr.setdefault(jp[0], []).append(m)
    print(f"jpdrugrev: {sum(len(v) for v in by_tkr.values())} JP drugs missing revenue across {len(by_tkr)} companies.", flush=True)
    done = 0
    for tkr, drugs in sorted(by_tkr.items()):
        company = drugs[0]["company"]
        res = extract(tkr, company, [(m["brand"], m.get("molecule")) for m in drugs])
        for m in drugs:
            m["ticker"] = tkr                                # assign the ADR ticker (public-filer identity)
            r = res.get(m["brand"])
            if r:
                m["filing"] = {"form": "EDINET 有価証券報告書", "accession": r["source"], "fiscal_year": 2025,
                               "currency": r["currency"], "value_native": r["value_native"], "fx": r.get("fx"),
                               "source_excerpt": r["quote"],
                               "extraction": {"value_musd": r["value_musd"], "unit": "USD_millions",
                                              "quote": r["quote"], "label": "ESTIMATED" if r["currency"] == "JPY" else "CONFIRMED"}}
                done += 1
        L.write_json(path, uni)
        print(f"  {tkr} ({company[:18]}): +{len(res)}/{len(drugs)} "
              + (", ".join(f"{k} ${int(v['value_musd']):,}M" for k, v in list(res.items())[:3]) if res else "(none found)"), flush=True)
    print(f"jpdrugrev: extracted {done} JP drug revenues from EDINET/transcripts.")
    return uni


if __name__ == "__main__":
    cfg = L.load_config()
    if "--all" in sys.argv:
        enrich(L.ROOT / "run" / "discovered" / "universe.pipeline.json")
    else:
        from . import stages as S
        tk = sys.argv[1].upper()
        drugs = [(m["brand"], m.get("molecule")) for m in S.load_universe(cfg) if (_jp_company(m) or (None,))[0] == tk]
        print(f"{tk} drugs:", [b for b, _ in drugs])
        print(json.dumps(extract(tk, TICKER_FOLDER.get(tk, tk), drugs), indent=1, ensure_ascii=False))
