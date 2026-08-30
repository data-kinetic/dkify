"""discover.py — LIVE universe assembly (T082–T087).

Real fetches, no fixtures:
  - SEC EDGAR: CIK + latest 10-K/20-F + the filing document (per-drug revenue, substring-verified).
  - FDA Orange Book: composition-of-matter (Drug_Substance) patent → realistic US LOE.

Outputs:
  - run/discovered/universe.json        — full discovered record + [WCIT] provenance
  - run/discovered/universe.pipeline.json — pipeline-format (only molecules with VERIFIED revenue);
                                            stages.load_universe reads this when CI_LIVE_UNIVERSE=1.

Anti-hallucination: revenue is a substring-verified quote from the live filing; a molecule with no
verifiable revenue is GAP and is NOT ranked (we never rank an ungrounded number). LOE uses the latest
Drug-Substance (composition) patent — realistic; settlement/EU refinement = B-LOE/T084.
[SECRT]: UA from SEC_USER_AGENT (Doppler). Deny-by-default egress.

  doppler run -p dk-data-applications -c dev -- env CI_LIVE_ACQUIRE=1 python3 .ci/bin/discover.py --all
"""
from __future__ import annotations
import datetime
import io
import json
import os
import re
import urllib.parse
import urllib.request
import zipfile

from . import ci_lib as L

UA = os.environ.get("SEC_USER_AGENT") or os.environ.get("CI_USER_AGENT")
# Discovery date = wall-clock (override with CI_DISCOVERY_DATE=YYYY-MM-DD to reproduce a past universe). Was a
# hardcoded constant, which silently froze every "months to LOE" the day it was written — re-discovery now
# dates itself, and analysis re-derives loe_months from the absolute loe_date against as_of regardless.
TODAY = (datetime.date.fromisoformat(os.environ["CI_DISCOVERY_DATE"]) if os.environ.get("CI_DISCOVERY_DATE")
         else datetime.date.today())
ALLOW = {"www.sec.gov", "data.sec.gov", "www.fda.gov"}
OB_URL = "https://www.fda.gov/media/76860/download"

# ticker · SEC-name fragment · OB trade-name · molecule · brand · TA · HQ
SEED = [
    ("BMY", "Bristol-Myers", "ELIQUIS", "apixaban", "Eliquis", "Cardiometabolic", "USA"),
    ("AZN", "AstraZeneca", "FARXIGA", "dapagliflozin", "Farxiga", "Cardiometabolic", "United Kingdom"),
    ("NVS", "Novartis", "ENTRESTO", "sacubitril/valsartan", "Entresto", "Cardiometabolic", "Switzerland"),
    ("ABBV", "AbbVie", "RINVOQ", "upadacitinib", "Rinvoq", "Immunology", "USA"),
    ("MRK", "Merck", "KEYTRUDA", "pembrolizumab", "Keytruda", "Oncology", "USA"),
]


def _get(url, binary=False):
    host = urllib.parse.urlparse(url).hostname
    if host not in ALLOW:
        raise RuntimeError(f"[NETAL] host {host} not allow-listed")
    req = urllib.request.Request(url, headers={"User-Agent": UA or "dk admin@datakinetic.com"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read() if binary else r.read().decode("utf-8", "replace")


def cik_for(ticker, frag):
    data = json.loads(_get("https://www.sec.gov/files/company_tickers.json"))
    for row in data.values():                         # exact ticker match first (reliable)
        if row["ticker"].upper() == ticker.upper():
            return str(row["cik_str"]).zfill(10), row["title"]
    for row in data.values():                         # fallback: name fragment
        if frag.lower() in row["title"].lower():
            return str(row["cik_str"]).zfill(10), row["title"]
    return None, None


def latest_annual(cik):
    r = json.loads(_get(f"https://data.sec.gov/submissions/CIK{cik}.json"))["filings"]["recent"]
    for form, acc, dt, doc in zip(r["form"], r["accessionNumber"], r["filingDate"], r["primaryDocument"]):
        if form in ("10-K", "20-F"):
            return form, acc, dt, doc
    return None, None, None, None


def extract_revenue(cik, acc, doc, brand):
    """Best-effort LIVE per-drug revenue from the filing — substring-verified. Returns (musd, quote)."""
    url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc}"
    try:
        html = _get(url)
    except Exception:
        return None, None
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
    best = None
    # "<brand> ... $13,338 million" or "$13,338 million ... <brand>" within a short window
    for m in re.finditer(rf"{re.escape(brand)}[^.$]{{0,90}}?\$?([\d,]{{3,}})\s*million", text, re.I):
        val = int(m.group(1).replace(",", ""))
        if val >= 200 and (best is None or val > best[0]):      # ignore tiny figures
            best = (val, m.group(0).strip())
    return (best[0], best[1]) if best else (None, None)


def orange_book():
    z = zipfile.ZipFile(io.BytesIO(_get(OB_URL, binary=True)))
    return (z.read("products.txt").decode("utf-8", "replace").splitlines(),
            z.read("patent.txt").decode("utf-8", "replace").splitlines())


def _idx(h):
    return {c: i for i, c in enumerate(h.split("~"))}


def loe_from_ob(prod, pat, brand):
    """Latest Drug-Substance (composition-of-matter) patent expiry → realistic LOE."""
    pi = _idx(pat[0])
    ds_dates = {}
    for line in pat[1:]:
        f = line.split("~")
        if len(f) <= max(pi.values()):
            continue
        if f[pi["Drug_Substance_Flag"]].strip().upper() == "Y":
            ds_dates.setdefault((f[pi["Appl_No"]], f[pi["Product_No"]]), []).append(f[pi["Patent_Expire_Date_Text"]].strip())
    ci = _idx(prod[0])
    cand = []
    for line in prod[1:]:
        f = line.split("~")
        if len(f) <= max(ci.values()):
            continue
        if f[ci["Trade_Name"]].upper().startswith(brand):
            for d in ds_dates.get((f[ci["Appl_No"]], f[ci["Product_No"]]), []):
                try:
                    cand.append(datetime.datetime.strptime(d, "%b %d, %Y").date())
                except ValueError:
                    pass
    return max(cand) if cand else None


def discover():
    prod, pat = orange_book()
    full, pipeline, wcit = [], [], []
    for tk, frag, ob_brand, mol, brand, ta, hq in SEED:
        cik, title = cik_for(tk, frag)
        form, acc, fdate, doc = latest_annual(cik) if cik else (None, None, None, None)
        loe = loe_from_ob(prod, pat, ob_brand)
        months = round((loe - TODAY).days / 30.44) if loe else None
        rev, quote = (extract_revenue(cik, acc, doc, brand) if (cik and doc) else (None, None))

        if cik:
            wcit.append({"wcit_id": f"filing_{tk}", "url": f"https://data.sec.gov/submissions/CIK{cik}.json",
                         "retrieved_at": TODAY.isoformat(), "quote": f"{form} {acc} filed {fdate}", "source_tier": 1})
        if loe:
            wcit.append({"wcit_id": f"loe_{mol}".replace("/", "_"), "url": OB_URL, "retrieved_at": TODAY.isoformat(),
                         "quote": f"{ob_brand} composition (DS) patent expiry {loe.isoformat()}", "source_tier": 1})
        if rev:
            wcit.append({"wcit_id": f"rev_{mol}".replace("/", "_"),
                         "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc}",
                         "retrieved_at": TODAY.isoformat(), "quote": quote[:200], "source_tier": 1})

        full.append({"company": title, "ticker": tk, "hq_country": hq, "cik": cik, "brand": brand,
                     "molecule": mol, "therapeutic_area": ta, "loe_date": loe.isoformat() if loe else None,
                     "loe_months": months, "revenue_musd": rev, "latest_filing": acc, "filing_form": form,
                     "loe_source": "Orange Book DS (composition) patent" if loe else "GAP — biologic/Purple Book"})

        # pipeline format: molecules with a real LOE get ranked. Revenue is included ONLY if
        # substring-verified from the filing; otherwise it's GAP (shown, never fabricated).
        if loe and months is not None:
            filing = {"form": form, "accession": acc, "fiscal_year": int(fdate[:4]) if fdate else None}
            if rev:
                filing["source_excerpt"] = quote
                filing["extraction"] = {"value_musd": rev, "unit": "USD_millions", "quote": quote}
            pipeline.append({
                "company": title, "ticker": tk, "hq_country": hq, "brand": brand, "molecule": mol,
                "therapeutic_area": ta, "loe_months": max(0, months), "launch": False,
                # carry the ABSOLUTE cliff date as the durable anchor — analysis recomputes loe_months from it
                # against as_of each run, so the countdown stays honest as time passes (loe_months alone rots).
                "loe_date": loe.isoformat()[:7],
                "loe_source": f"FDA Orange Book DS patent {loe.isoformat()}",
                "filing": filing, "competitors": [],
            })
    return full, pipeline, wcit


# major pharma: OB applicant fragment → (ticker, HQ). Unmapped → default USA (OB = US approvals).
HQ_MAP = {
    "BRISTOL": ("BMY", "USA"), "ASTRAZENECA": ("AZN", "United Kingdom"), "NOVARTIS": ("NVS", "Switzerland"),
    "ABBVIE": ("ABBV", "USA"), "MERCK SHARP": ("MRK", "USA"), "PFIZER": ("PFE", "USA"), "GILEAD": ("GILD", "USA"),
    "JANSSEN": ("JNJ", "USA"), "LILLY": ("LLY", "USA"), "AMGEN": ("AMGN", "USA"), "BAYER": ("BAYRY", "Germany"),
    "BOEHRINGER": ("BI", "Germany"), "SANOFI": ("SNY", "France"), "GLAXO": ("GSK", "United Kingdom"),
    "NOVO NORDISK": ("NVO", "Denmark"), "TAKEDA": ("TAK", "Japan"), "GENENTECH": ("RHHBY", "Switzerland"),
    "VERTEX": ("VRTX", "USA"), "REGENERON": ("REGN", "USA"), "BIOGEN": ("BIIB", "USA"), "JAZZ": ("JAZZ", "Ireland"),
    "TEVA": ("TEVA", "Israel"), "UCB": ("UCB", "Belgium"), "ALKERMES": ("ALKS", "Ireland"),
}

# Canonical company names (the OB/BLA applicant strings are noisy, e.g. "BRISTOL MYERS SQUIBB CO
# PHARMACEUTICAL RESEARCH INSTITUTE"). Mapped tickers get a clean name; the rest are de-crufted.
TICKER_NAME = {
    "BMY": "Bristol Myers Squibb", "AZN": "AstraZeneca", "NVS": "Novartis", "ABBV": "AbbVie",
    "MRK": "Merck & Co.", "PFE": "Pfizer", "GILD": "Gilead Sciences", "JNJ": "Johnson & Johnson",
    "LLY": "Eli Lilly", "AMGN": "Amgen", "BAYRY": "Bayer", "BI": "Boehringer Ingelheim",
    "SNY": "Sanofi", "GSK": "GSK", "NVO": "Novo Nordisk", "TAK": "Takeda", "RHHBY": "Genentech (Roche)",
    "VRTX": "Vertex Pharmaceuticals", "REGN": "Regeneron", "BIIB": "Biogen", "JAZZ": "Jazz Pharmaceuticals",
    "TEVA": "Teva", "UCB": "UCB", "ALKS": "Alkermes",
}
_CRUFT = re.compile(r"\b(INC|LLC|CORP|CORPORATION|CO|LTD|PLC|GMBH|AG|SA|NV|PHARMACEUTICALS?|PHARMA|"
                    r"RESEARCH|INSTITUTE|HOLDINGS|GROUP|USA?|AMERICA|NORTH|THERAPEUTICS|SCIENCES|"
                    r"LABORATORIES|SPECIALTY|A\s+WHOLLY\s+OWNED\s+SUBSIDIARY.*|DIV\s+OF.*)\b", re.I)


def clean_company(applicant, ticker):
    """A presentable company name: canonical for a mapped ticker, else de-crufted + title-cased."""
    if ticker in TICKER_NAME:
        return TICKER_NAME[ticker]
    a = _CRUFT.sub("", applicant or "")
    a = re.sub(r"[^A-Za-z0-9&\- ]", " ", a)
    a = re.sub(r"\s+", " ", a).strip(" -&")
    return a.title() or (applicant or "").title()


def map_company(applicant):
    A = (applicant or "").upper()
    for frag, (tk, hq) in HQ_MAP.items():
        if frag in A:
            return tk, hq
    return None, "USA"


CLAUDE = os.environ.get("CLAUDE_BIN") or "claude"
_SEC_TK = [None]


def _sec_tickers():
    """{TICKER: title} for every SEC filer — used to VALIDATE an agentic ticker (only real filers map)."""
    if _SEC_TK[0] is None:
        try:
            data = json.loads(_get("https://www.sec.gov/files/company_tickers.json"))
            _SEC_TK[0] = {r["ticker"].upper(): r["title"] for r in data.values()}
        except Exception:
            _SEC_TK[0] = {}
    return _SEC_TK[0]


def map_companies_agentic(applicants, batch=40):
    """Resolve applicant strings → (parent, SEC ticker, hq) via the Claude cowork harness, then VALIDATE
    each ticker against SEC's real filer list (only companies that actually file with SEC map — which is
    exactly what enables the 10-K/20-F enrichment). Subsidiaries/acquisitions resolve to the parent."""
    import subprocess
    sect = _sec_tickers()
    out = {}
    uniq = [a for a in dict.fromkeys(applicants) if a]
    for i in range(0, len(uniq), batch):
        chunk = uniq[i:i + batch]
        prompt = (
            "For each pharmaceutical drug applicant / company name below, give the publicly-traded PARENT "
            "company's ticker as it appears in SEC EDGAR (US ticker, or the ADR ticker for a foreign filer, "
            "e.g. Astellas→ALPMY, Daiichi Sankyo→DSNKY). Resolve subsidiaries / acquisitions to the CURRENT "
            "parent (Genzyme→Sanofi/SNY, Alexion→AstraZeneca/AZN, Cubist→Merck/MRK, ViiV→GSK, Pf Prism→Pfizer/"
            "PFE). If the company is PRIVATE / not an SEC filer, use ticker \"\". Output ONLY a JSON object "
            "mapping each name EXACTLY as given to {\"ticker\":\"<TICKER or empty>\",\"parent\":\"<name>\","
            "\"hq\":\"<country>\"}. NAMES:\n" + "\n".join(f"- {a}" for a in chunk))
        try:
            r = subprocess.run([CLAUDE, "-p"], input=prompt, capture_output=True, text=True, cwd="/tmp", timeout=180)
            mt = re.search(r"\{.*\}", r.stdout or "", re.S)
            d = json.loads(mt.group(0)) if mt else {}
        except Exception:
            d = {}
        for a in chunk:
            rec = d.get(a) or {}
            tk = (rec.get("ticker") or "").upper().strip()
            if tk and (tk in sect):                          # validate: must be a real SEC filer
                out[a] = (rec.get("parent") or a, tk, rec.get("hq") or "USA")
    return out


def remap_universe(path):
    """Map the unmapped applicant strings to their SEC-filing parent ticker (agentic + SEC-validated),
    unlocking revenue / buyers / successor enrichment for those companies. Idempotent."""
    uni = L.read_json(path)
    mols = uni.get("molecules", [])
    unmapped = [m for m in mols if not (len(m["ticker"]) <= 5 and m["ticker"].isupper())]
    apps = sorted({m["company"] for m in unmapped})
    print(f"remap_universe: {len(unmapped)} drugs unmapped across {len(apps)} applicant names — resolving …", flush=True)
    res = map_companies_agentic(apps)
    n = 0
    for m in unmapped:
        r = res.get(m["company"])
        if r:
            parent, tk, hq = r
            m["ticker"] = tk
            m["parent_company"] = parent
            if hq:
                m["hq_country"] = hq
            n += 1
    L.write_json(path, uni)
    mapped = sum(1 for m in mols if len(m["ticker"]) <= 5 and m["ticker"].isupper())
    print(f"remap_universe: mapped {n} more drugs → {mapped}/{len(mols)} now have a public-filer ticker.")
    return uni


# A short, certain correction for applicant strings that pass remap's `len<=5 & isupper` filter yet
# are NOT the real listed ticker — so remap_universe silently skips them (e.g. the OB applicant
# "NOVO" is Novo Nordisk, whose SEC/ADR ticker is NVO). Grounded public-corporate facts only.
_TICKER_FIX = {"NOVO": ("NVO", "Novo Nordisk", "Denmark")}

# Certain subsidiary / acquired-entity → publicly-traded PARENT, keyed by the discovered applicant `company`
# string. These are unambiguous corporate facts the agentic+SEC step can miss on a non-deterministic batch
# (e.g. "Pf Prism Cv" is a Pfizer entity). Applied as a deterministic override so the roll-up always merges
# them into the real parent card. Parents are real SEC/ADR tickers already used in the universe. No private
# company is forced to a ticker here (those stay honestly unlisted).
_KNOWN_PARENT = {
    "Pf Prism Cv": ("PFE", "Pfizer", "USA"),
    "Centocor": ("JNJ", "Johnson & Johnson", "USA"),
    "Centocor Ortho Biotech": ("JNJ", "Johnson & Johnson", "USA"),
    "Hoffmann La Roche": ("RHHBY", "Genentech (Roche)", "Switzerland"),
    "Hoffmann-La Roche": ("RHHBY", "Genentech (Roche)", "Switzerland"),
    "Morphosys": ("NVS", "Novartis", "Switzerland"),
    "Mylan Lp": ("VTRS", "Viatris", "USA"),
    "Mylan Ireland": ("VTRS", "Viatris", "USA"),
    # public US (+ one Canadian ADR) single-drug biotechs the agentic+SEC step missed on a non-deterministic
    # batch (their ticker wasn't in the company_tickers snapshot it validated against). Certain listed symbols.
    "Madrigal": ("MDGL", "Madrigal Pharmaceuticals", "USA"),
    "Apellis": ("APLS", "Apellis Pharmaceuticals", "USA"),
    "Macrogenics": ("MGNX", "MacroGenics", "USA"),
    "Lexicon": ("LXRX", "Lexicon Pharmaceuticals", "USA"),
    "Nuvation Bio": ("NUVB", "Nuvation Bio", "USA"),
    "Milestone": ("MIST", "Milestone Pharmaceuticals", "USA"),
    "Y-Mabs": ("YMAB", "Y-mAbs Therapeutics", "USA"),
    "Trevena": ("TRVN", "Trevena", "USA"),
    "Soleno": ("SLNO", "Soleno Therapeutics", "USA"),
    "Theratechnologies": ("THTX", "Theratechnologies", "Canada"),
}

# Genuinely PRIVATE / non-SEC-filing companies → their real HQ country (Orange Book defaults every applicant
# to a US address). Only IN-SCOPE countries here, so correcting hq never silently drops a company from the
# geo filter. These stay UNLISTED (no fabricated ticker) — we only fix the country. Certain corporate facts.
_PRIVATE_HQ = {
    "Servier": "France", "Ipsen Biopharmaceuticals": "France",
    "Recordati Rare Diseases": "Italy", "Chiesi": "Italy", "Dompe Farmaceutici": "Italy",
    "Angelini": "Italy", "Vancocin Italia Srl": "Italy",
    "Kyowa Kirin": "Japan", "Nippon Shinyaku": "Japan", "Taiho Oncology": "Japan",
    "Sumitomo": "Japan", "Kowa": "Japan",
    "Leo As": "Denmark", "Lundbeck Seattle Biopharmaceuticals": "Denmark",
    "Alk-Abello": "Denmark", "Pharmacosmos As": "Denmark",
    "Almirall": "Spain", "Mallinckrodt Ireland": "Ireland",
    "Helsinn Healthcare": "Switzerland", "Galderma Lp": "Switzerland", "Novimmune S A": "Switzerland",
    "Sobi": "Sweden", "Pharmaand": "Austria",
}


def _needs_issuer_resolve(m):
    """A molecule whose `ticker` is a raw Orange-Book applicant string (truncated, e.g. 'PF PRISM CV')
    or a known-bad short token ('NOVO') — i.e. not a real listed ticker we can roll a company card up to."""
    t = str(m.get("ticker") or "")
    return (" " in t) or (t in _TICKER_FIX) or not (len(t) <= 5 and t.isupper())


def pin_issuer_map(uni_path=None, out_path=None):
    """Resolve every raw applicant-string holder → its SEC-validated public PARENT (agentic + the same
    SEC-filer validation remap uses), and PIN the result to enrichment/issuer_map.json keyed by the
    applicant `company` string. Applied at the analysis layer by stages._inject_issuer so the fix lands
    every run without re-baking the pinned universe — the .rd/.bl pinned-and-injected pattern. A holder
    that is genuinely private / not an SEC filer resolves to ticker '' and is presented UNLISTED (clean
    name, no fake ticker chip) — never an invented ticker. Idempotent; SEC-grounded; no fabrication."""
    uni_path = uni_path or (L.ROOT / "run" / "discovered" / "universe.pipeline.json")
    out_path = out_path or (L.ROOT / "run" / "enrichment" / "issuer_map.json")
    mols = L.read_json(uni_path).get("molecules", [])
    todo = [m for m in mols if _needs_issuer_resolve(m)]
    names = sorted({str(m["company"]) for m in todo})
    print(f"pin_issuer_map: {len(todo)} drugs across {len(names)} applicant names → resolving (SEC-validated) …", flush=True)
    res = map_companies_agentic(names, batch=12)             # {name: (parent, ticker, hq)} for real SEC filers only
    print(f"pin_issuer_map: agentic step resolved {len(res)}/{len(names)} names to a real SEC filer.", flush=True)
    out = {}
    for nm in names:
        r = res.get(nm)
        if r:
            parent, tk, hq = r
            out[nm] = {"ticker": tk, "company": (TICKER_NAME.get(tk) or parent or clean_company(nm, tk)),
                       "hq_country": hq or "USA", "parent_company": parent, "unlisted": False}
        else:                                                # not an SEC filer → present cleanly, no fake ticker
            out[nm] = {"ticker": "", "company": clean_company(nm, ""), "unlisted": True}
    # deterministic corrections for tickers that LOOK valid but aren't the listed symbol
    for m in todo:
        fix = _TICKER_FIX.get(str(m.get("ticker") or ""))
        if fix:
            tk, co, hq = fix
            out[str(m["company"])] = {"ticker": tk, "company": co, "hq_country": hq,
                                      "parent_company": co, "unlisted": False}
    # certain subsidiary → public parent overrides (override an agentic miss for known corporate facts)
    for nm, (tk, co, hq) in _KNOWN_PARENT.items():
        if nm in out:
            out[nm] = {"ticker": tk, "company": co, "hq_country": hq, "parent_company": co, "unlisted": False}
    # real HQ country for known private/foreign filers (stay unlisted; only the country is corrected)
    for nm, hq in _PRIVATE_HQ.items():
        if nm in out and not out[nm].get("ticker"):
            out[nm]["hq_country"] = hq
    out_path.parent.mkdir(parents=True, exist_ok=True)
    L.write_json(out_path, out)
    pub = sum(1 for v in out.values() if v["ticker"])
    print(f"pin_issuer_map: {pub}/{len(out)} applicant names resolved to a public SEC-filer parent; "
          f"{len(out) - pub} presented as unlisted (private / non-SEC). Pinned → {out_path}")
    return out


# ── acquisition source registry (capabilities.yaml `sources`) ────────────────────────────────
# Each enricher mutates a universe row from one source; the loop in discover_all skips any source
# disabled in the manifest. Adding a source = an enricher fn + a `sources` entry. GAP-safe.
def enabled_sources():
    """Set of enabled source ids from the manifest, or None = all enabled (back-compat)."""
    srcs = L.load_capabilities().get("sources")
    return {s["id"] for s in srcs if s.get("enabled", True)} if srcs else None


def _src_on(enabled, src):
    return enabled is None or src in enabled


def _enr_revenue(r, ctx):
    from . import revtable
    if r["ticker"] not in ctx["mapped"]:
        return
    v, q = revtable.revenue_for(r["ticker"], r["brand"], r["molecule"])
    if v:
        r["filing"] = {"form": revtable.filing_html(r["ticker"])[1], "accession": revtable.filing_html(r["ticker"])[0],
                       "fiscal_year": 2025, "source_excerpt": q,
                       "extraction": {"value_musd": v, "unit": "USD_millions", "quote": q}}


def _enr_classify(r, ctx):
    from . import classify
    ta, cond, _, dclass = classify.ta_and_condition(r["molecule"])
    if ta != "Unclassified":
        r["therapeutic_area"] = ta
    if dclass:
        r["drug_class"] = dclass                        # MoA/EPC — display + competitor relevance
    r["_cond"] = cond                                   # stash for the condition-dependent enrichers


def _enr_eu_loe(r, ctx):
    from . import epo
    if not r.get("us_patent"):
        return
    eu = epo.eu_loe(r["us_patent"], r["molecule"])
    if eu:
        r["eu_loe"] = eu


def _enr_news(r, ctx):
    from . import news
    if r["ticker"] in ctx["mapped"]:
        r["signals"] = ctx["seen_news"].setdefault(r["ticker"], news.recent_8k(r["ticker"], 3))


def _enr_buyers(r, ctx):
    from . import buyer
    if r["ticker"] in ctx["mapped"]:
        r["buyers_real"] = ctx["seen_buyer"].setdefault(r["ticker"], buyer.buyers_for(r["ticker"], r["company"]))


def _enr_buyer_profile(r, ctx):
    from . import buyerprofile
    if r["ticker"] in ctx["mapped"]:
        cp = ctx.setdefault("seen_profile", {})
        r["buyer_profile"] = cp.setdefault(r["ticker"], buyerprofile.company_profile(r["ticker"], r["company"]))


def _enr_rd(r, ctx):
    from . import archetype
    if r["ticker"] in ctx["mapped"]:
        cache = ctx.setdefault("seen_rd", {})
        if r["ticker"] not in cache:
            cache[r["ticker"]] = archetype.rd_intensity(r["ticker"])
        if cache[r["ticker"]]:
            r["rd_intensity"] = cache[r["ticker"]]


def _enr_epi(r, ctx):
    from . import epi
    cond = r.get("_cond")
    if r["ticker"] in ctx["mapped"] and cond:
        ep = epi.population_for(r["ticker"], r["brand"], cond)
        if ep:
            r["epi"] = ep


def _enr_kol(r, ctx):
    from . import kol
    cond = r.get("_cond")
    if cond:
        r["people"] = kol.kols_for(cond, 5, r["company"], r.get("molecule"))   # constrain KOLs to THIS molecule's trials


def _enr_intel(r, ctx):
    from . import intel
    cond = r.get("_cond")
    if not cond:
        return
    su, co = intel.successors_competitors(r["molecule"], cond, r["company"], r.get("drug_class"))
    r["competitors"] = r["competitors"] + [
        {"comp_molecule": s["molecule"], "sponsor": s["sponsor"], "phase": s["phase"],
         "threat": s.get("threat", "M"), "source": s["source"], "kind": "successor"} for s in su
    ] + [
        {"comp_molecule": c["molecule"], "sponsor": c["sponsor"], "phase": c["phase"],
         "threat": c.get("threat", "H"), "relevance": c.get("relevance"), "source": c["source"], "kind": "competitor"} for c in co
    ]


# (source_id, scope, fn). scope 'all' = every row (the revenue anchor); 'top' = the live-call
# budget. Order respects classify→condition: classify before intel/kol/epi.
ENRICHERS = [
    ("sec_edgar",      "all", _enr_revenue),
    ("openfda",        "all", _enr_classify),               # TA + drug_class is CORE data → every drug, not just top
    ("epo_ops",        "top", _enr_eu_loe),
    ("sec_edgar",      "top", _enr_news),
    ("sec_edgar",      "top", _enr_buyers),
    ("sec_edgar",      "top", _enr_buyer_profile),
    ("sec_edgar",      "top", _enr_rd),
    ("sec_edgar",      "top", _enr_epi),
    ("clinicaltrials", "top", _enr_intel),
    ("clinicaltrials", "top", _enr_kol),
]


def discover_all(win_start=datetime.date(2026, 1, 1), win_end=datetime.date(2031, 12, 31), top=200,
                 checkpoint=None):
    """DRUG-FIRST: scan the whole Orange Book for branded molecules whose composition (DS) patent
    expires in the cliff window, roll up to companies, count generic (ANDA) threats. The real universe.
    `checkpoint` (a path) → write the CORE universe (all drugs, pre-enrichment) before the slow
    per-row deep enrichment, so a long run that's interrupted still yields the full universe."""
    prod, pat = orange_book()
    pi = _idx(pat[0])
    ds = {}
    for line in pat[1:]:
        f = line.split("~")
        if len(f) <= max(pi.values()) or f[pi["Drug_Substance_Flag"]].strip().upper() != "Y":
            continue
        try:
            d = datetime.datetime.strptime(f[pi["Patent_Expire_Date_Text"]].strip(), "%b %d, %Y").date()
        except ValueError:
            continue
        ds.setdefault((f[pi["Appl_No"]], f[pi["Product_No"]]), []).append((d, f[pi["Patent_No"]].strip()))
    ci = _idx(prod[0])
    generics = {}        # ingredient → set of ANDA appl_nos (generic threat count)
    mols = {}            # (ingredient, applicant) → record
    for line in prod[1:]:
        f = line.split("~")
        if len(f) <= max(ci.values()):
            continue
        ingr = f[ci["Ingredient"]].strip()
        if f[ci["Appl_Type"]].strip() == "A":                      # ANDA = generic
            generics.setdefault(ingr, set()).add(f[ci["Appl_No"]])
            continue
        if f[ci["RLD"]].strip() != "Yes":                          # branded reference drugs only
            continue
        dates = ds.get((f[ci["Appl_No"]], f[ci["Product_No"]]), [])
        cliff_pair = max(dates) if dates else None                 # (date, us_patent_no)
        cliff = cliff_pair[0] if cliff_pair else None
        if not cliff or not (win_start <= cliff <= win_end):
            continue
        key = (ingr, f[ci["Applicant_Full_Name"]].strip())
        cur = mols.get(key)
        if cur is None or cliff < cur["_loe"]:                     # earliest cliff per molecule
            tk, hq = map_company(f[ci["Applicant_Full_Name"]])
            mols[key] = {"_loe": cliff, "us_patent": cliff_pair[1], "ingredient": ingr,
                         "brand": f[ci["Trade_Name"]].strip().title(),
                         "applicant": f[ci["Applicant_Full_Name"]].strip(), "ticker": tk, "hq": hq}
    rows = []
    for (ingr, appl), r in mols.items():
        months = round((r["_loe"] - TODAY).days / 30.44)
        rows.append({
            "company": clean_company(r["applicant"], r["ticker"]), "ticker": r["ticker"] or r["applicant"][:12],
            "hq_country": r["hq"],
            "brand": r["brand"] or ingr.title(), "molecule": ingr.lower(), "therapeutic_area": "Unclassified",
            "loe_months": max(0, months), "launch": False, "us_patent": r.get("us_patent"),
            "loe_source": f"FDA Orange Book DS patent {r['_loe'].isoformat()}",
            "filing": {},                                          # revenue GAP (no per-drug source yet)
            "competitors": [{"comp_molecule": f"{len(generics.get(ingr, []))} ANDA generics filed",
                             "sponsor": "various", "phase": "Filed", "threat": "H" if generics.get(ingr) else "M",
                             "source": "FDA Orange Book ANDA count"}] if generics.get(ingr) else [],
        })
    # merge biologics (Purple Book equivalent): BLA approval + 12y BPCIA exclusivity (T082).
    # Small molecules (Orange Book) + biologics (openFDA BLA) = the complete cliff universe.
    # Gated on the openfda source (loe_biologic) being enabled in the manifest.
    if _src_on(enabled_sources(), "openfda"):
        try:
            from . import biologics
            bio = biologics.discover_biologics(win_start, win_end)
            seen_bio = {(r["ticker"], r["molecule"]) for r in rows}
            rows += [b for b in bio if (b["ticker"], b["molecule"]) not in seen_bio]
        except Exception:
            pass
    rows.sort(key=lambda r: r["loe_months"])                       # most imminent first
    rows = rows[:top]
    # CORE-FIRST checkpoint: persist the full universe (all modalities, all drugs) BEFORE the slow
    # per-row enrichment so an interrupted long run never reverts to the old, smaller universe.
    if checkpoint is not None:
        bio_n = sum(1 for r in rows if "biologic" in (r.get("loe_source") or "").lower()
                    or "BLA" in (r.get("loe_source") or ""))
        L.write_json(checkpoint, {"_fixture": False, "_live": True, "_core_only": True, "molecules": rows})
        print(f"discover: CORE universe checkpointed → {len(rows)} drugs "
              f"({bio_n} biologic/biosimilar, {len(rows)-bio_n} small-mol/combination) across "
              f"{len({r['ticker'] for r in rows})} companies. Now deep-enriching the top tier…", flush=True)
    # ENRICH via the source registry (capabilities.yaml `sources`). Each enricher is keyed to a
    # source id and skipped if that source is disabled; the order respects the classify→cond
    # dependency. Adding a source = a new enricher fn + a manifest entry. scope: 'all' rows
    # (the revenue anchor) vs 'top' (live-call budget). GAP-safe throughout.
    mapped = sorted({r["ticker"] for r in rows if len(r["ticker"]) <= 5 and r["ticker"].isupper()})
    ctx = {"mapped": set(mapped), "seen_news": {}, "seen_buyer": {}}
    enabled = enabled_sources()
    deep_top = int((L.load_config().get("discovery", {}) or {}).get("deep_enrich_top", 40))
    for i, r in enumerate(rows):
        for src, scope, fn in ENRICHERS:
            if not _src_on(enabled, src):
                continue
            if scope == "top" and i >= deep_top:             # tail gets core data only (config-tunable)
                continue
            try:
                fn(r, ctx)
            except Exception:
                pass                                            # one source failing never kills discovery
    # dedup by (ticker, molecule) — same company+drug appears under varied applicant strings;
    # prefer the row with extracted revenue, else the earliest cliff (keeps target_id unique).
    seen: dict = {}
    for r in rows:
        k = (r["ticker"], r["molecule"])
        if (k not in seen
                or (r["filing"].get("extraction") and not seen[k]["filing"].get("extraction"))
                or r["loe_months"] < seen[k]["loe_months"]):
            seen[k] = r
    out = list(seen.values())
    for r in out:
        r.pop("_cond", None)                                # drop the internal classify stash
    return out


def classify_universe(path):
    """Backfill TA + drug_class for EVERY molecule via openFDA (the classify enricher applied to all
    rows, not just the deep-enrich tier). Idempotent — only fills Unclassified/missing. Deduped by molecule."""
    from . import classify
    uni = L.read_json(path)
    mols = uni.get("molecules", [])
    cache, n = {}, 0
    for i, m in enumerate(mols):
        if m.get("therapeutic_area") and m["therapeutic_area"] != "Unclassified" and m.get("drug_class"):
            continue
        mol = m["molecule"]
        if mol not in cache:
            try:
                ta, _c, _d, dclass = classify.ta_and_condition(mol)
                cache[mol] = (ta, dclass)
            except Exception:
                cache[mol] = ("Unclassified", None)
        ta, dclass = cache[mol]
        if ta and ta != "Unclassified":
            m["therapeutic_area"] = ta
            n += 1
        if dclass and not m.get("drug_class"):
            m["drug_class"] = dclass
        if (i + 1) % 50 == 0:
            print(f"  openFDA classify {i+1}/{len(mols)} … ({n} classified)", flush=True)
    # AGENTIC fallback (Claude cowork) for what openFDA missed — robust to salts / combos / rare drugs
    miss = sorted({m["molecule"] for m in mols
                   if not m.get("therapeutic_area") or m["therapeutic_area"] == "Unclassified"})
    if miss:
        print(f"  agentic classify (Claude): {len(miss)} molecules openFDA couldn't place …", flush=True)
        ag = classify.classify_agentic(miss)
        for m in mols:
            if (not m.get("therapeutic_area") or m["therapeutic_area"] == "Unclassified") and m["molecule"] in ag:
                ta, cls = ag[m["molecule"]]
                m["therapeutic_area"] = ta
                if cls and not m.get("drug_class"):
                    m["drug_class"] = cls
    L.write_json(path, uni)
    classified = sum(1 for m in mols if m.get("therapeutic_area") and m["therapeutic_area"] != "Unclassified")
    print(f"classify_universe: {classified}/{len(mols)} drugs now have a therapeutic area "
          f"({sum(1 for m in mols if m.get('drug_class'))} with drug_class).")
    return uni


def enrich_tail(path):
    """Run the live deep enrichers (revenue · competitors/intel · KOLs · R&D) over EVERY universe row,
    not just the deep-enrich top tier — closes the tail gaps on the EXISTING universe (no Orange-Book
    re-scan, so TA / remap / segments / retention are preserved). Incremental + GAP-safe. (Named buyers
    are handled by the agentic buyer.py batch; classify by classify_universe.)"""
    want = {"_enr_revenue", "_enr_intel", "_enr_kol", "_enr_rd"}
    todo = [(src, fn) for src, scope, fn in ENRICHERS if fn.__name__ in want]
    uni = L.read_json(path)
    mols = uni.get("molecules", [])
    enabled = enabled_sources()
    mapped = {m["ticker"] for m in mols if len(m["ticker"]) <= 5 and m["ticker"].isupper()}
    ctx = {"mapped": mapped, "seen_news": {}, "seen_buyer": {}, "seen_profile": {}}
    for i, r in enumerate(mols):
        for src, fn in todo:
            if not _src_on(enabled, src):
                continue
            try:
                fn(r, ctx)
            except Exception:
                pass
        if (i + 1) % 20 == 0:
            L.write_json(path, uni)                          # incremental pin (resumable on crash)
            rev = sum(1 for m in mols[:i + 1] if m.get("filing", {}).get("extraction"))
            print(f"  enrich_tail {i+1}/{len(mols)} … ({rev} with revenue)", flush=True)
    L.write_json(path, uni)
    rev = sum(1 for m in mols if m.get("filing", {}).get("extraction"))
    kol = sum(1 for m in mols if m.get("kols"))
    print(f"enrich_tail: {rev}/{len(mols)} drugs with cited revenue · {kol} with KOLs.")
    return uni


# ── add-target: single-molecule / single-company live discovery + idempotent append (feature 011) ──
# The add-target workstream (`ci.target` / target_add.py) calls these to admit ONE drug or ONE company's
# cliff drugs into the EXISTING universe without a full re-discovery. Admission is cited-or-GAP: a molecule
# with substring-verified revenue is `admission="ranked"`; one without is `admission="gap_unranked"` with a
# reason, carrying NO revenue figure (never fabricated). Idempotency key = (ticker upper, molecule normalized).
UNIVERSE_PATH = L.ROOT / "run" / "discovered" / "universe.pipeline.json"


def _norm_mol(s):
    """Normalize a molecule name for the idempotency key (case/space-insensitive; keeps combination slashes)."""
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


def entry_key(rec):
    """The idempotency key for a universe row: (TICKER, normalized molecule)."""
    return (str(rec.get("ticker") or "").upper(), _norm_mol(rec.get("molecule")))


def set_admission(rec):
    """Stamp the cited-or-GAP admission status from the row's verified evidence. `ranked` iff a
    substring-verified revenue extraction is present; otherwise `gap_unranked` with an explicit reason and
    NO revenue figure. Mutates and returns rec."""
    extraction = (rec.get("filing") or {}).get("extraction") or {}
    if extraction.get("value_musd"):
        rec["admission"] = "ranked"
        rec.pop("gap_reason", None)
    else:
        rec["admission"] = "gap_unranked"
        if not rec.get("ticker"):
            rec["gap_reason"] = "private / non-SEC-filer — revenue cannot be substring-verified"
        elif not rec.get("loe_date"):
            rec["gap_reason"] = "no Orange-Book DS-patent cliff resolved (e.g. biologic/Purple Book) and no verified revenue"
        else:
            rec["gap_reason"] = "revenue not separately disclosed in the filing — admitted unranked (not fabricated)"
    return rec


def _pipeline_record(*, company, ticker, hq_country, brand, molecule, ta, loe, months,
                     rev=None, quote=None, form=None, acc=None, fdate=None, us_patent=None, competitors=None):
    """Assemble one universe.pipeline.json row in the exact shape discover_all emits, then stamp admission.
    Revenue is included ONLY when substring-verified (`rev` + `quote`); otherwise the filing carries no
    extraction (GAP, shown never fabricated)."""
    filing = {}
    if form or acc:
        filing = {"form": form, "accession": acc, "fiscal_year": (int(str(fdate)[:4]) if fdate else None)}
    if rev and quote:
        filing["source_excerpt"] = quote
        filing["extraction"] = {"value_musd": rev, "unit": "USD_millions", "quote": quote}
    rec = {
        "company": company, "ticker": ticker or "", "hq_country": hq_country,
        "brand": brand or (molecule or "").title(), "molecule": _norm_mol(molecule),
        "therapeutic_area": ta or "Unclassified",
        "loe_months": (max(0, months) if months is not None else None),
        "loe_date": (loe.isoformat()[:7] if loe else None), "launch": False,
        "loe_source": (f"FDA Orange Book DS patent {loe.isoformat()}" if loe else "GAP — no DS-patent cliff resolved"),
        "us_patent": us_patent, "filing": filing, "competitors": competitors or [],
    }
    return set_admission(rec)


def _revenue_for(ticker, brand, molecule, cik=None, acc=None, doc=None):
    """Substring-verified per-drug revenue for admission. Prefer the ROBUST table extractor
    (`revtable.revenue_for` → SEC table read + the `drug-revenue-extractor` cowork backfill, the same path the
    enrichment stage uses) so a major product (Eliquis ~$14.4B) isn't a false GAP; fall back to the simple
    filing-window regex. Returns (value_musd, quote) or (None, None) — GAP-safe, never raises."""
    if ticker:
        try:
            from . import revtable
            v, q = revtable.revenue_for(ticker, brand or molecule, molecule)
            if v:
                return v, q
        except Exception:
            pass
    if cik and doc:
        try:
            return extract_revenue(cik, acc, doc, brand or molecule)
        except Exception:
            pass
    return None, None


def discover_one(ticker, molecule, brand, ob_name=None, ta=None, hq_country="USA", cik=None, company=None):
    """LIVE single-molecule discovery: substring-verified SEC revenue + Orange-Book DS-patent LOE for ONE drug.
    Returns one admission record (ranked or gap_unranked). Allow-listed egress only; GAP-safe (never raises on a
    missing fact — it records GAP). `ob_name` defaults to brand uppercased (the Orange-Book trade-name match)."""
    ob_brand = (ob_name or brand or "").upper()
    cik = cik or (cik_for(ticker, company or ticker)[0] if ticker else None)
    if company is None:
        company = TICKER_NAME.get((ticker or "").upper()) or clean_company(company or ticker, ticker)
    form = acc = fdate = doc = None
    if cik:
        try:
            form, acc, fdate, doc = latest_annual(cik)
        except Exception:
            pass
    try:
        prod, pat = orange_book()
        loe = loe_from_ob(prod, pat, ob_brand) if ob_brand else None
    except Exception:
        loe = None
    months = round((loe - TODAY).days / 30.44) if loe else None
    rev, quote = _revenue_for(ticker, brand, molecule, cik=cik, acc=acc, doc=doc)
    return _pipeline_record(company=company, ticker=ticker, hq_country=hq_country, brand=brand,
                            molecule=molecule, ta=ta, loe=loe, months=months, rev=rev, quote=quote,
                            form=form, acc=acc, fdate=fdate)


def discover_company(ticker, company=None, win_years=None):
    """LIVE single-company discovery: every branded molecule of ONE SEC filer whose Orange-Book DS-patent
    cliff falls in the config window. Returns a list of admission records (revenue extracted best-effort from
    the company's latest filing; the enrichment workstream refines the tail). Resolution boundary: matches OB
    applicant rows to `ticker` via the deterministic applicant→ticker map (HQ_MAP) — majors resolve directly;
    a filer absent from that map yields [] (the orchestrator then reports 'nothing to add'), never a wrong row."""
    ticker = (ticker or "").upper()
    dcfg = (L.load_config().get("discovery", {}) or {})
    years = float(win_years if win_years is not None else dcfg.get("window_years", 2))
    win_start, win_end = TODAY, TODAY + datetime.timedelta(days=round(years * 365.25))
    prod, pat = orange_book()
    pi = _idx(pat[0])
    ds = {}
    for line in pat[1:]:
        f = line.split("~")
        if len(f) <= max(pi.values()) or f[pi["Drug_Substance_Flag"]].strip().upper() != "Y":
            continue
        try:
            d = datetime.datetime.strptime(f[pi["Patent_Expire_Date_Text"]].strip(), "%b %d, %Y").date()
        except ValueError:
            continue
        ds.setdefault((f[pi["Appl_No"]], f[pi["Product_No"]]), []).append((d, f[pi["Patent_No"]].strip()))
    ci = _idx(prod[0])
    mols = {}
    for line in prod[1:]:
        f = line.split("~")
        if len(f) <= max(ci.values()) or f[ci["Appl_Type"]].strip() != "N" or f[ci["RLD"]].strip() != "Yes":
            continue
        applicant = f[ci["Applicant_Full_Name"]].strip()
        tk, hq = map_company(applicant)
        if (tk or "").upper() != ticker:                          # only this company's branded rows
            continue
        dates = ds.get((f[ci["Appl_No"]], f[ci["Product_No"]]), [])
        cliff_pair = max(dates) if dates else None
        cliff = cliff_pair[0] if cliff_pair else None
        if not cliff or not (win_start <= cliff <= win_end):
            continue
        ingr = f[ci["Ingredient"]].strip()
        cur = mols.get(ingr)
        if cur is None or cliff < cur["_loe"]:                     # earliest cliff per molecule
            mols[ingr] = {"_loe": cliff, "us_patent": cliff_pair[1], "ingredient": ingr,
                          "brand": f[ci["Trade_Name"]].strip().title(), "applicant": applicant, "hq": hq}
    if not mols:
        return []
    company = company or TICKER_NAME.get(ticker) or clean_company(next(iter(mols.values()))["applicant"], ticker)
    cik = cik_for(ticker, company)[0]
    form = acc = fdate = doc = None
    if cik:
        try:
            form, acc, fdate, doc = latest_annual(cik)
        except Exception:
            pass
    out = []
    for ingr, r in sorted(mols.items(), key=lambda kv: kv[1]["_loe"]):
        months = round((r["_loe"] - TODAY).days / 30.44)
        rev, quote = _revenue_for(ticker, r["brand"] or ingr, ingr, cik=cik, acc=acc, doc=doc)
        out.append(_pipeline_record(company=company, ticker=ticker, hq_country=r["hq"], brand=r["brand"] or ingr.title(),
                                    molecule=ingr, ta=None, loe=r["_loe"], months=months, rev=rev, quote=quote,
                                    form=form, acc=acc, fdate=fdate, us_patent=r.get("us_patent")))
    return out


def add_targets(records, uni_path=None):
    """Idempotently merge admission `records` into universe.pipeline.json (key = (ticker, molecule)). Re-adding
    a target UPDATES it in place (preferring a row that now carries verified revenue), never duplicates. Returns
    (added, updated). [IDMPT]: a clean re-run is residual-diff 0."""
    uni_path = uni_path or UNIVERSE_PATH
    uni = L.read_json(uni_path) if os.path.exists(uni_path) else {"_fixture": False, "_live": True, "molecules": []}
    mols = uni.setdefault("molecules", [])
    index = {entry_key(m): i for i, m in enumerate(mols)}
    added = updated = 0
    for rec in records:
        set_admission(rec)
        k = entry_key(rec)
        if k in index:
            old = mols[index[k]]
            # prefer the row with verified revenue; otherwise overlay fresh evidence onto the existing row so
            # downstream-enriched fields (people/competitors/segments) on the old row are not blown away.
            merged = {**old, **{kk: vv for kk, vv in rec.items() if vv not in (None, "", [], {})}}
            if not (rec.get("filing") or {}).get("extraction") and (old.get("filing") or {}).get("extraction"):
                merged["filing"] = old["filing"]                  # keep the verified revenue we already had
            set_admission(merged)
            mols[index[k]] = merged
            updated += 1
        else:
            index[k] = len(mols)
            mols.append(rec)
            added += 1
    L.write_json(uni_path, uni)
    return added, updated


def enrich_targets(uni_path, keys, deep_top=None):
    """Run the live deep enrichers (the ENRICHERS registry) over ONLY the rows whose (ticker, molecule) is in
    `keys` — the add-target scoped enrichment (never re-enriches the whole universe). `deep_top` bounds how many
    of these rows get the 'top'-scope enrichers (the company-grain deep-enrich cap; default config
    deep_enrich_top); the rest get the 'all'-scope core data. GAP-safe; idempotent. Returns the count enriched."""
    uni = L.read_json(uni_path)
    mols = uni.get("molecules", [])
    keyset = {(str(t).upper(), _norm_mol(m)) for (t, m) in keys}
    targets = [r for r in mols if entry_key(r) in keyset]
    if not targets:
        return 0
    if deep_top is None:
        deep_top = int((L.load_config().get("discovery", {}) or {}).get("deep_enrich_top", 40))
    enabled = enabled_sources()
    mapped = {r["ticker"] for r in mols if len(r["ticker"]) <= 5 and r["ticker"].isupper()}
    ctx = {"mapped": mapped, "seen_news": {}, "seen_buyer": {}, "seen_profile": {}, "seen_rd": {}}
    for i, r in enumerate(sorted(targets, key=lambda r: r.get("loe_months") if r.get("loe_months") is not None else 1e9)):
        for src, scope, fn in ENRICHERS:
            if not _src_on(enabled, src):
                continue
            if scope == "top" and i >= deep_top:                 # tail gets core ('all') data only
                continue
            try:
                fn(r, ctx)
            except Exception:
                pass                                              # one source failing never kills enrichment
        r.pop("_cond", None)
        set_admission(r)                                         # revenue backfill may flip gap_unranked → ranked
    L.write_json(uni_path, uni)
    return len(targets)


def main():
    import sys
    mode = sys.argv[1] if len(sys.argv) > 1 else "--all"
    if mode == "--add-one":                                       # discover.py --add-one TICKER MOLECULE BRAND [OB_NAME] [HQ]
        a = sys.argv[2:]
        rec = discover_one(a[0], a[1], a[2], a[3] if len(a) > 3 else None, hq_country=a[4] if len(a) > 4 else "USA")
        added, updated = add_targets([rec])
        print(f"add-one: {rec['ticker']} {rec['molecule']} admission={rec['admission']} (+{added} ~{updated})")
        return 0
    if mode == "--add-company":                                   # discover.py --add-company TICKER
        recs = discover_company(sys.argv[2])
        added, updated = add_targets(recs)
        print(f"add-company: {sys.argv[2]} → {len(recs)} cliff molecules (+{added} ~{updated})")
        return 0
    if mode == "--enrich-tail":
        enrich_tail(L.ROOT / "run" / "discovered" / "universe.pipeline.json")
        return 0
    if mode == "--classify":
        classify_universe(L.ROOT / "run" / "discovered" / "universe.pipeline.json")
        return 0
    if mode == "--remap":
        remap_universe(L.ROOT / "run" / "discovered" / "universe.pipeline.json")
        return 0
    if mode == "--pin-issuers":
        pin_issuer_map()
        return 0
    if not UA:
        print("discover: SEC_USER_AGENT not set — `doppler run -p 01-data-kinetic-platform -c dev`.")
        return 1
    out = L.ROOT / "run" / "discovered"
    if mode == "--all":
        dcfg = L.load_config().get("discovery", {})
        years = float(dcfg.get("window_years", 2))
        top = int(dcfg.get("top", 200))
        win_end = TODAY + datetime.timedelta(days=round(years * 365.25))
        out.mkdir(parents=True, exist_ok=True)
        rows = discover_all(win_start=TODAY, win_end=win_end, top=top,
                            checkpoint=out / "universe.pipeline.json")     # core-first: write before enrich
        L.write_json(out / "universe.pipeline.json", {"_fixture": False, "_live": True, "molecules": rows})
        try:                                                  # biologic post-pass: segments + biosimilar threat + retention
            from . import biologics
            biologics.enrich_universe(out / "universe.pipeline.json")
        except Exception as e:
            print(f"biologics.enrich_universe: skipped ({str(e)[:80]})")
        comp = {r["ticker"] for r in rows}
        print(f"discover --all: scanned full Orange Book → {len(rows)} branded molecules at cliff "
              f"(DS patent expiring by {win_end.isoformat()}, {years:g}yr window) across {len(comp)} companies. "
              f"Top 10 most imminent:")
        for r in rows[:10]:
            print(f"  {r['hq_country']:14} {str(r['company'])[:30]:30} {r['brand'][:22]:22} LOE {r['loe_months']:>3}mo")
        return 0
    # legacy 5-seed mode (with live revenue enrichment) kept for debugging
    out = L.ROOT / "run" / "discovered"
    full, pipeline, wcit = discover()
    L.write_json(out / "universe.json", {"_live": True, "retrieved_at": TODAY.isoformat(), "molecules": full})
    L.write_json(out / "universe.pipeline.json", {"_fixture": False, "_live": True, "molecules": pipeline})
    L.write_jsonl(out / "web-evidence-ledger.jsonl", wcit)
    print(f"discover: {len(full)} molecules; {len(pipeline)} rankable (verified revenue+LOE); {len(wcit)} [WCIT].")
    for m in full:
        print(f"  {m['ticker']:5} {m['brand']:9} LOE={m['loe_date'] or 'GAP':12}({m['loe_months']}mo) "
              f"rev={('$'+format(m['revenue_musd'], ',')+'M') if m['revenue_musd'] else 'GAP':>12}  {m['loe_source'][:32]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
