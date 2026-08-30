"""hta_ingest.py — reimbursement / market-access from FREE, machine-readable HTA bulk data (D017).

The cowork `reimbursement-researcher` correctly GAPs HTA decisions it can't verbatim-cite; the right fill
is DETERMINISTIC ingestion of the free, drug-indexed HTA datasets the research verified (see
`.ci/reference/hta-sources.md`). This ingests them and matches by molecule → the `reimbursement` field
(same shape as the cowork agent's output), cited to the dataset, label ATTRIBUTED. No paid source, no key.

  NICE  (UK) — bulk Excel, ~1,642 appraisal rows, free                    [BUILT]
  G-BA  (DE) — bulk XML (AMNOG)                                           [stub — add]
  HAS   (FR) — data.gouv.fr REST/CSV                                      [stub — add]

  CI_LIVE_UNIVERSE=1 doppler run -p dk-data-applications -c dev -- python3 .ci/bin/hta_ingest.py --nice
"""
from __future__ import annotations
import io
import json
import re
import sys
import urllib.request

from . import ci_lib as L

_UA = {"User-Agent": "dk-ci/1.0 (research; reimbursement ingest)"}
NICE_PAGE = ("https://www.nice.org.uk/what-nice-does/our-guidance/about-technology-appraisal-guidance/"
             "technology-appraisal-data-appraisal-recommendations")

# NICE "Categorisation" → our normalized reimbursement status.
_NICE_STATUS = [
    (re.compile(r"not recommended", re.I), "not-recommended"),
    (re.compile(r"only in research|in research", re.I), "restricted"),
    (re.compile(r"optimi[sz]ed", re.I), "restricted"),
    (re.compile(r"cancer drugs fund|managed access|caf|cdf", re.I), "restricted"),
    (re.compile(r"recommended", re.I), "recommended"),
]


def _norm_status(cat: str) -> str:
    for rx, s in _NICE_STATUS:
        if rx.search(cat or ""):
            return s
    return "under-review"


def _resolve_nice_xlsx() -> str | None:
    """Re-resolve the (versioned) NICE bulk-Excel CDN link from the page each run (never hardcode)."""
    try:
        html = urllib.request.urlopen(urllib.request.Request(NICE_PAGE, headers=_UA), timeout=30).read().decode("utf-8", "replace")
    except Exception:
        return None
    m = re.search(r"https://[a-z0-9.]+storyblok[^\"'\s]+ta-recommendations[^\"'\s]*\.xlsx", html) \
        or re.search(r"https://[^\"'\s]+ta-recommendations[^\"'\s]*\.xlsx", html)
    return m.group(0) if m else None


def ingest_nice() -> dict:
    """Return {molecule_lower: [ {status, decision, year, source, url} ]} from the NICE bulk Excel."""
    import openpyxl
    url = _resolve_nice_xlsx()
    if not url:
        print("hta_ingest[NICE]: could not resolve the bulk-Excel link from the page.", flush=True)
        return {}
    raw = urllib.request.urlopen(urllib.request.Request(url, headers=_UA), timeout=60).read()
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = list(ws.iter_rows(values_only=True))
    hdr = [str(c or "").strip().lower() for c in rows[0]]

    def col(*names):
        for n in names:
            for i, h in enumerate(hdr):
                if n in h:
                    return i
        return None
    ci_tech, ci_type = col("technology"), col("technology type", "type")
    ci_ind, ci_cat = col("indication"), col("categori")
    ci_ta, ci_year = col("ta id", "ta no", "rec no"), col("year")
    out = {}
    for r in rows[1:]:
        if not r or ci_tech is None:
            continue
        ttype = str(r[ci_type] or "") if ci_type is not None else ""
        if ttype and "pharma" not in ttype.lower():            # keep drugs; drop devices/procedures
            continue
        tech = str(r[ci_tech] or "").strip()
        if not tech:
            continue
        cat = str(r[ci_cat] or "") if ci_cat is not None else ""
        rec = {"market": "UK", "body": "NICE", "status": _norm_status(cat),
               "decision": (f"{cat}" + (f" — {r[ci_ind]}" if ci_ind is not None and r[ci_ind] else ""))[:160],
               "year": (int(r[ci_year]) if ci_year is not None and str(r[ci_year] or "").isdigit() else None),
               "source": f"NICE {r[ci_ta]}" if ci_ta is not None and r[ci_ta] else "NICE technology appraisal",
               "url": NICE_PAGE}
        # index by each molecule token in the technology name (handles 'pembrolizumab', combos)
        for mol in re.split(r"[,/+;]| with | and | plus ", tech.lower()):
            mol = mol.strip()
            if len(mol) >= 5:
                out.setdefault(mol, []).append(rec)
    print(f"hta_ingest[NICE]: {sum(len(v) for v in out.values())} drug-rows across {len(out)} molecules.", flush=True)
    return out


# ── Germany G-BA (AMNOG §35a added-benefit) — free bulk XML via ais.g-ba.de ─────────────────────────
GBA_POST = "https://ais.g-ba.de/aktuelle-version"


def _gba_status(zn_a: str) -> str:
    """Map the G-BA Zusatznutzen verdict to our normalized status. (Germany reimburses approved drugs;
    the assessment drives PRICE — a proven added benefit ⇒ premium/recommended; none ⇒ reference price.)
    Order matters: 'geringerer' (lesser) and 'nicht belegt' (not proven) before 'gering' (minor)."""
    z = zn_a.lower()
    if "geringerer" in z:
        return "not-recommended"                              # lesser benefit than the comparator
    if "nicht belegt" in z:
        return "restricted"                                   # no added benefit proven → reference price
    if any(k in z for k in ("erheblich", "beträchtlich", "betraechtlich", "gering",
                            "quantifizierbar", "gilt als belegt")):
        return "recommended"                                  # proven added benefit
    return "under-review"


_HTML = re.compile(r"<[^>]+>")
_ZN_LEVEL = re.compile(r"(erheblich\w*|betr[äa]chtlich\w*|geringere\w*|gering\w*|nicht\s+quantifizierbar|"
                       r"nicht\s+belegt|kein\w*\s+zusatznutzen|gilt\s+als\s+(?:nicht\s+)?belegt)", re.I)


def ingest_gba() -> list:
    """[(text_blob_lower, rec)] from the G-BA AMNOG bulk XML — REVERSE-MATCHABLE. The real XML carries the
    verdict as free-text (ZN_TEXT) and the drug in the indication text (AWG/QGA), not coded fields, so we
    blob the BE text + extract the Zusatznutzen level, and enrich() matches OUR molecule/brand into the blob.
    Two-step: POST accept-terms → 302 pre-signed S3 → GET (no auto-redirect, which re-POSTs → 403)."""
    import requests
    import xml.etree.ElementTree as ET
    try:
        r = requests.post(GBA_POST, data={"nutzungsbedingungenAkzeptiert": "1"}, headers=_UA,
                          allow_redirects=False, timeout=60)
        loc = r.headers.get("Location")
        if not loc:
            print("hta_ingest[G-BA]: no S3 redirect from accept-terms POST.", flush=True)
            return []
        root = ET.fromstring(requests.get(loc, headers=_UA, timeout=120).content)
    except Exception as e:
        print(f"hta_ingest[G-BA]: {str(e)[:100]}", flush=True)
        return []

    def _txt(be, tag):
        return " ".join(_HTML.sub(" ", (e.text or "")) for e in be.iter(tag) if e.text)
    out = []
    for be in root.iter("BE"):
        akz = be.findtext("ID_BE_AKZ") or ""
        url = be.findtext("URL") or "https://www.g-ba.de"
        awg = _txt(be, "AWG")                                 # indication text — the (German) brand leads it
        qga = _txt(be, "QGA")                                 # therapy text — the active substance appears here
        zn = _txt(be, "ZN_TEXT")                              # the added-benefit verdict, free text
        date = ""
        for e in be.iter("DATUM_BE_VOM"):
            date = e.text or date
        m = _ZN_LEVEL.search(zn)
        if not (awg or qga):
            continue
        level = m.group(1) if m else ""
        rec = {"market": "DE", "body": "G-BA", "status": _gba_status(level) if level else "under-review",
               "decision": (f"Zusatznutzen: {level}" if level else "G-BA AMNOG assessment")
                           + (f" — {awg.strip()[:70]}" if awg.strip() else ""),
               "year": int(date[:4]) if date[:4].isdigit() else None,
               "source": f"G-BA {akz}", "url": url}
        blob = f"{awg} {qga}".lower()
        out.append((blob, rec))
    print(f"hta_ingest[G-BA]: {len(out)} AMNOG decisions (reverse-matchable).", flush=True)
    return out


# ── France HAS (Commission de la Transparence SMR/ASMR) — free CSV on data.gouv.fr ──────────────────
HAS_DATASET = "https://www.data.gouv.fr/api/1/datasets/evaluation-des-medicaments/"


def _has_status(smr: str) -> str:
    s = smr.lower()
    if "important" in s:
        return "recommended"                                  # SMR important → ~65% reimbursed
    if "insuffisant" in s:
        return "not-recommended"                              # SMR insuffisant → not reimbursed
    if "modér" in s or "moder" in s or "faible" in s:
        return "restricted"                                   # SMR modéré/faible → 30%/15%
    return "under-review"


def ingest_has() -> list:
    """[(denomination_lower, rec)] from the HAS SMR CSV (+ joined ASMR). cp1252 + ';' delim + '$' quote."""
    import io
    import requests
    import pandas as pd
    try:
        meta = requests.get(HAS_DATASET, headers=_UA, timeout=60).json()
        smr_url = asmr_url = None
        for res in meta.get("resources", []):
            t = (res.get("title") or "").lower()
            if t.startswith("smr") or "smr-" in t:
                smr_url = res["url"]
            elif t.startswith("asmr") or "asmr-" in t:
                asmr_url = res["url"]
        smr_url = smr_url or "https://www.data.gouv.fr/api/1/datasets/r/4da2d811-1c29-4f73-9805-83ae710be6d7"

        def _csv(u):
            raw = requests.get(u, headers=_UA, timeout=120).content
            return pd.read_csv(io.BytesIO(raw), sep=";", quotechar="$", encoding="cp1252",
                               dtype=str, on_bad_lines="skip")
        smr = _csv(smr_url)
        asmr_map = {}
        if asmr_url:
            asmr = _csv(asmr_url)
            ac = [c for c in asmr.columns if "valeur" in c.lower() and "asmr" in c.lower()]
            if ac:
                for _, row in asmr.iterrows():
                    asmr_map.setdefault(str(row.get("Code Evamed", "")).strip(), str(row.get(ac[0], "")).strip())
    except Exception as e:
        print(f"hta_ingest[HAS]: {str(e)[:100]}", flush=True)
        return []
    den_c = next((c for c in smr.columns if "nomination" in c.lower()), "Dénomination")
    val_c = next((c for c in smr.columns if "valeur" in c.lower() and "smr" in c.lower()), "Valeur SMR")
    out = []
    for _, row in smr.iterrows():
        den = str(row.get(den_c, "") or "").strip()
        smr_v = str(row.get(val_c, "") or "").strip()
        if not den or not smr_v or smr_v.lower() in ("nan", "commentaires"):
            continue
        evamed = str(row.get("Code Evamed", "") or "").strip()
        date = str(row.get("Date avis définitif", "") or "")
        asmr_v = asmr_map.get(evamed, "")
        rec = {"market": "FR", "body": "HAS", "status": _has_status(smr_v),
               "decision": (f"SMR {smr_v}" + (f", ASMR {asmr_v}" if asmr_v and asmr_v.lower() != "nan" else ""))[:170],
               "year": int(date[-4:]) if date[-4:].isdigit() else None,
               "source": f"HAS {evamed}", "url": "https://www.data.gouv.fr/datasets/evaluation-des-medicaments/"}
        out.append((den.lower(), rec))
    print(f"hta_ingest[HAS]: {len(out)} SMR rows.", flush=True)
    return out


def enrich(sources=("nice", "gba", "has")):
    ao = L.PROJECT / L.load_config()["paths"]["analysis_out"]
    T = L.read_json(ao / "targets.json")
    pin_path = L.ROOT / "run" / "enrichment" / "reimbursement.json"
    pin = L.read_json(pin_path) if pin_path.exists() else {}
    nice = ingest_nice() if "nice" in sources else {}        # {molecule: [rec]}
    gba = ingest_gba() if "gba" in sources else []           # [(blob, rec)] — reverse-matched
    has = ingest_has() if "has" in sources else []           # [(denom, rec)] — substring-matched

    def _body_summary(markets):
        by = {}
        for m in markets:
            by.setdefault(m["body"], set()).add(m["status"])
        labels = {"NICE": "UK", "G-BA": "DE", "HAS": "FR"}
        return " · ".join(f"{labels.get(b, b)} {b}: {', '.join(sorted(s))}" for b, s in by.items())

    filled = 0
    for t in T:
        mol = (t.get("molecule") or "").lower().strip()
        brand = (t.get("brand") or "").lower().strip()
        markets = []
        if nice:                                              # NICE: molecule/brand-keyed exact match
            hits = (nice.get(mol, []) if mol else []) or (nice.get(brand, []) if brand else [])
            markets += sorted(hits, key=lambda h: -(h.get("year") or 0))[:4]
        # G-BA + HAS: substring-match OUR molecule/brand into the source text blob / French denomination
        keys = [k for k in (brand if len(brand) >= 4 else "", mol if len(mol) >= 6 else "") if k]
        for blob_list in ((gba, "G-BA"), (has, "HAS")):
            src, _body = blob_list
            if not src or not keys:
                continue
            hh = [rec for blob, rec in src if any(k in blob for k in keys)]
            markets += sorted(hh, key=lambda h: -(h.get("year") or 0))[:4]
        if not markets:
            continue
        bodies = {m["body"] for m in markets}
        rec = pin.get(t["target_id"]) or {"markets": [], "label": "ATTRIBUTED"}
        rec["markets"] = [m for m in rec["markets"] if m.get("body") not in bodies] + markets  # idempotent
        rec["summary"] = _body_summary(rec["markets"])
        pin[t["target_id"]] = rec
        filled += 1
    L.write_json(pin_path, pin)
    print(f"hta_ingest: {filled} targets carry a cited reimbursement read (sources: {','.join(sources)}) → {len(pin)} total.")
    return pin


if __name__ == "__main__":
    srcs = [s.lstrip("-") for s in sys.argv[1:] if s.startswith("--")] or ["nice", "gba", "has"]
    enrich(sources=tuple(srcs))
