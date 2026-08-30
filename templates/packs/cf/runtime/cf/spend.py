"""Spend management for a period.

Categorizes outflows, rolls up by category and vendor, compares to budget, and flags
likely duplicate charges (same amount + merchant within a few days). Writes
outputs/spend/<YYYY-MM>/spend-report.md plus by-category.csv and by-vendor.csv.

Run:  python -m cf.spend [YYYY-MM]
"""
from __future__ import annotations

import csv
import datetime as dt
from collections import defaultdict

from . import store
from .categorize import categorize
from ._ctx import config, practice_dir
from .report import money, render, write_period, rel


def _period_bounds(period: str) -> tuple[str, str]:
    y, m = (int(x) for x in period.split("-"))
    start = dt.date(y, m, 1)
    end = (dt.date(y + (m == 12), (m % 12) + 1, 1) - dt.timedelta(days=1))
    return start.isoformat(), end.isoformat()


def _latest_period() -> str:
    with store.connect() as conn:
        _, hi = store.date_range(conn)
    return (hi or dt.date.today().isoformat())[:7]


def compute(period: str) -> dict:
    start, end = _period_bounds(period)
    with store.connect() as conn:
        outflows = [dict(r) for r in store.outflows_between(conn, start, end)]

    by_cat: dict[str, float] = defaultdict(float)
    by_vendor: dict[str, float] = defaultdict(float)
    seen: dict[tuple, list] = defaultdict(list)
    dupes = []
    for r in outflows:
        cat = categorize(r["name"], r["merchant_name"], r["pfc_primary"])
        vendor = r["merchant_name"] or r["name"] or "(unknown)"
        by_cat[cat] += r["amount"]
        by_vendor[vendor] += r["amount"]
        key = (round(r["amount"], 2), vendor.lower())
        for prev in seen[key]:
            if abs((dt.date.fromisoformat(r["date"]) -
                    dt.date.fromisoformat(prev["date"])).days) <= 3:
                dupes.append((prev, r))
        seen[key].append(r)

    return {"period": period, "start": start, "end": end, "outflows": outflows,
            "by_cat": dict(by_cat), "by_vendor": dict(by_vendor), "dupes": dupes,
            "total": sum(by_cat.values())}


def _cat_table(by_cat, budgets) -> str:
    rows = ["| Category | Actual | Budget | Variance |", "|---|---|---|---|"]
    for cat in sorted(by_cat, key=lambda c: -by_cat[c]):
        actual = by_cat[cat]
        budget = budgets.get(cat)
        var = money(budget - actual) if budget is not None else "—"
        rows.append(f"| {cat} | {money(actual)} | "
                    f"{money(budget) if budget is not None else '—'} | {var} |")
    return "\n".join(rows)


def _vendor_table(by_vendor) -> str:
    rows = ["| Vendor | Spend |", "|---|---|"]
    for v in sorted(by_vendor, key=lambda v: -by_vendor[v])[:20]:
        rows.append(f"| {v} | {money(by_vendor[v])} |")
    return "\n".join(rows)


def _dupes_list(dupes) -> str:
    if not dupes:
        return "_None detected._"
    out = []
    for a, b in dupes[:20]:
        out.append(f"- {money(b['amount'])} × **{b['merchant_name'] or b['name']}** on "
                   f"{a['date']} and {b['date']} (`{a['transaction_id']}`, "
                   f"`{b['transaction_id']}`)")
    return "\n".join(out)


def _write_csvs(period: str, result) -> None:
    base = practice_dir("spend") / period
    base.mkdir(parents=True, exist_ok=True)
    with open(base / "by-category.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["category", "actual"])
        for c, v in sorted(result["by_cat"].items(), key=lambda kv: -kv[1]):
            w.writerow([c, f"{v:.2f}"])
    with open(base / "by-vendor.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["vendor", "spend"])
        for c, v in sorted(result["by_vendor"].items(), key=lambda kv: -kv[1]):
            w.writerow([c, f"{v:.2f}"])


def main(argv=None):
    period = (argv[0] if argv else None) or _latest_period()
    r = compute(period)
    budgets = config()["spend"].get("budgets_usd", {})

    content = render("spend-report-template.md", {
        "PERIOD": period,
        "RANGE": f"{r['start']} → {r['end']}",
        "TOTAL": money(r["total"]),
        "N_TXN": str(len(r["outflows"])),
        "CAT_TABLE": _cat_table(r["by_cat"], budgets),
        "VENDOR_TABLE": _vendor_table(r["by_vendor"]),
        "DUPES": _dupes_list(r["dupes"]),
    })
    path = write_period("spend", period, "spend-report.md", content)
    _write_csvs(period, r)
    print(f"  {period}: {money(r['total'])} across {len(r['outflows'])} outflows; "
          f"{len(r['dupes'])} possible duplicates.")
    print(f"  Report: {rel(path)}")
    return 0


if __name__ == "__main__":
    import sys
    raise SystemExit(main(sys.argv[1:]))
