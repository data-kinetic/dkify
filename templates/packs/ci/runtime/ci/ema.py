"""ema.py — EU biosimilar loss-of-exclusivity via the EMA public medicines table (GAP-2 closer).

The EPO OPS key is invalid, so EU LOE is null for every biologic. But EU biosimilar TIMING is the
value: EU biosimilars frequently PRECEDE the US (Humira: EU Mar-2017 vs US Sep-2016 approval, EU
launch 2018 vs US launch 2023). The EMA publishes — at a stable public URL, no key — a downloadable
"medicines output" spreadsheet listing EVERY centrally-authorised human medicine, including a
`Biosimilar` flag and the `Marketing authorisation date`. We download it once, keep only the rows
flagged Biosimilar + Authorised, and per active-substance (INN) take the EARLIEST EU marketing
authorisation date — the EU effective LOE for that reference biologic.

Source: EMA "Download medicine data" → Medicines output report (.xlsx). Public, keyless.
  https://www.ema.europa.eu/en/medicines/download-medicine-data
  https://www.ema.europa.eu/en/documents/report/medicines-output-medicines-report_en.xlsx

Pure stdlib (zip + ElementTree — the xlsx is a zip of XML; no pandas/openpyxl needed). Uses the
project's netcache when CI_CACHE_DIR is set. GAP-safe: any failure → empty map, callers stay None,
nothing is fabricated.

  python3 .ci/bin/ema.py adalimumab pembrolizumab        # smoke-test a few INNs
"""
from __future__ import annotations
import datetime
import io
import re
import sys
import urllib.request
import zipfile
from xml.etree import ElementTree as ET

EMA_XLSX = "https://www.ema.europa.eu/en/documents/report/medicines-output-medicines-report_en.xlsx"
EMA_PAGE = "https://www.ema.europa.eu/en/medicines/download-medicine-data"
_NS = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}

# Column indices in the EMA medicines-output sheet (0-based, verified 2026-06 against the live file).
# The sheet ships without an in-cell header row; these positions are stable across the report.
_COL_NAME = 1          # medicine (brand) name
_COL_STATUS = 3        # 'Authorised' | 'Withdrawn' | …
_COL_INN = 6           # active substance (INN), ';'-joined for combinations
_COL_BIOSIMILAR = 19   # 'Yes' for a biosimilar medicine, else 'No'
_COL_MA_DATE = 31      # Marketing authorisation date (DD/MM/YYYY)

_DATE = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")
_cache: list = [None]   # process-level memo of the parsed {inn: (date, brand)} map


def _fetch_xlsx_bytes():
    """Download the EMA medicines-output xlsx (bytes). Uses netcache (base64) when CI_CACHE_DIR is
    set so a full run doesn't re-pull the ~1 MB file. GAP-safe (None on any failure)."""
    import base64
    def _net():
        req = urllib.request.Request(EMA_XLSX, headers={"User-Agent": "dk admin@datakinetic.com"})
        return base64.b64encode(urllib.request.urlopen(req, timeout=60).read()).decode("ascii")
    try:
        try:
            from . import netcache
            b64 = netcache.get(EMA_XLSX, _net)
        except Exception:
            b64 = _net()
        return base64.b64decode(b64) if b64 else None
    except Exception:
        return None


def _shared_strings(z):
    root = ET.fromstring(z.read("xl/sharedStrings.xml"))
    out = []
    for si in root:
        out.append("".join(t.text or "" for t in si.iter(
            "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")))
    return out


def _colnum(ref):
    m = re.match(r"([A-Z]+)", ref or "")
    n = 0
    for c in (m.group(1) if m else ""):
        n = n * 26 + (ord(c) - 64)
    return n - 1


def _parse_date(s):
    m = _DATE.match((s or "").strip())
    if not m:
        return None
    try:
        return datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def _earliest_by_inn():
    """Parse the EMA xlsx → {base_inn: (earliest_authorised_biosimilar_date, brand)}. GAP-safe ({})."""
    if _cache[0] is not None:
        return _cache[0]
    raw = _fetch_xlsx_bytes()
    out: dict = {}
    if not raw:
        _cache[0] = out
        return out
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        ss = _shared_strings(z)
        sheet = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        rows = sheet.find("a:sheetData", _NS)
        for r in (rows if rows is not None else []):
            rv = {}
            for c in r.findall("a:c", _NS):
                v = c.find("a:v", _NS)
                if v is None:
                    continue
                rv[_colnum(c.get("r"))] = ss[int(v.text)] if c.get("t") == "s" else v.text
            if str(rv.get(_COL_BIOSIMILAR, "")).strip() != "Yes":
                continue
            if str(rv.get(_COL_STATUS, "")).strip() != "Authorised":
                continue                                   # withdrawn biosimilars don't set EU LOE
            d = _parse_date(rv.get(_COL_MA_DATE))
            if not d:
                continue
            for inn in re.split(r"[;,]", str(rv.get(_COL_INN, "")).lower()):
                inn = inn.strip()
                if not inn:
                    continue
                cur = out.get(inn)
                if cur is None or d < cur[0]:
                    out[inn] = (d, str(rv.get(_COL_NAME, "")).strip())
    except Exception:
        out = {}
    _cache[0] = out
    return out


def eu_first_biosimilar(inn):
    """Earliest EU biosimilar marketing-authorisation for a reference biologic's INN.
    Returns {date, brand, source} or None (no EU biosimilar / data unavailable). Never fabricates."""
    if not inn:
        return None
    key = (inn or "").lower().split(",")[0].strip()
    key = re.sub(r"-[a-z]{4}$", "", key)                   # strip any biosimilar suffix → reference INN
    hit = _earliest_by_inn().get(key)
    if not hit:
        return None
    d, brand = hit
    return {
        "date": d.isoformat(),
        "brand": brand,
        "source": (f"EMA medicines output report — earliest EU biosimilar of {key} authorised "
                   f"{d.isoformat()} ({brand}); {EMA_PAGE}"),
    }


if __name__ == "__main__":
    inns = sys.argv[1:] or ["adalimumab", "pembrolizumab", "bevacizumab", "trastuzumab"]
    m = _earliest_by_inn()
    print(f"ema: parsed {len(m)} reference INNs with ≥1 authorised EU biosimilar")
    for inn in inns:
        r = eu_first_biosimilar(inn)
        print(f"  {inn:16} {'EU biosim ' + r['date'] + ' (' + r['brand'] + ')' if r else 'GAP — no EU biosimilar'}")
