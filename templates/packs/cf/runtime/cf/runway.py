"""Cash & runway forecast from actual balances + burn.

Burn = average monthly net outflow (money out minus non-financing money in) over a trailing
window. Runway = current cash / monthly burn. Excludes financing inflows so the burn reflects
operations, not fundraising.

Run:  python -m cf.runway [--months N]
"""
from __future__ import annotations

import datetime as dt
from collections import defaultdict

from . import store
from .categorize import categorize
from ._ctx import config
from .report import money, render, write, rel


def _month_key(date_str: str) -> str:
    return str(date_str)[:7]


def compute(trailing_months: int = 6) -> dict:
    with store.connect() as conn:
        cash = store.total_cash(conn)
        lo, hi = store.date_range(conn)
        if not hi:
            return {"cash": cash, "months": {}, "burn": 0.0, "runway": None,
                    "trailing_months": trailing_months, "lo": lo, "hi": hi}
        end = dt.date.fromisoformat(hi)
        start = (end.replace(day=1) - dt.timedelta(days=1))
        for _ in range(trailing_months - 1):
            start = (start.replace(day=1) - dt.timedelta(days=1))
        start = start.replace(day=1)
        rows = [dict(r) for r in store.transactions_between(conn, start.isoformat(), hi)]

    months: dict[str, dict[str, float]] = defaultdict(lambda: {"out": 0.0, "op_in": 0.0})
    for r in rows:
        m = _month_key(r["date"])
        cat = categorize(r["name"], r["merchant_name"], r["pfc_primary"])
        # Internal transfers (between your own accounts) and financing (investment inflows /
        # loan repayments) are NOT operating burn — exclude both directions, or inter-account
        # refreshes massively overstate it.
        if cat in ("transfer", "financing"):
            continue
        if r["amount"] > 0:  # money out — operating spend
            months[m]["out"] += r["amount"]
        else:                # money in — operating income only
            months[m]["op_in"] += -r["amount"]

    net = {m: v["out"] - v["op_in"] for m, v in months.items()}
    burn = (sum(x for x in net.values()) / len(net)) if net else 0.0
    runway = (cash / burn) if burn > 0 else None
    # Conservative view: gross operating spend only (ignores lumpy revenue). Net burn can be
    # flattered by a single big-revenue month, so report both.
    gross = (sum(v["out"] for v in months.values()) / len(months)) if months else 0.0
    gross_runway = (cash / gross) if gross > 0 else None
    return {"cash": cash, "months": months, "net": net, "burn": burn, "runway": runway,
            "gross": gross, "gross_runway": gross_runway,
            "trailing_months": trailing_months, "lo": lo, "hi": hi}


def _months_table(result) -> str:
    if not result["months"]:
        return "_No transactions in the window._"
    rows = ["| Month | Out | Operating in | Net burn |", "|---|---|---|---|"]
    for m in sorted(result["months"]):
        v = result["months"][m]
        rows.append(f"| {m} | {money(v['out'])} | {money(v['op_in'])} | "
                    f"{money(result['net'][m])} |")
    return "\n".join(rows)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--months", type=int, default=6)
    args = ap.parse_args(argv)

    today = dt.date.today().isoformat()
    r = compute(args.months)
    runway_months = f"{r['runway']:.1f} months" if r["runway"] else "n/a (net cash-positive)"
    gross_runway = f"{r['gross_runway']:.1f} months" if r["gross_runway"] else "n/a"
    cash_out = "—"
    if r["gross_runway"]:
        out_date = dt.date.today() + dt.timedelta(days=int(r["gross_runway"] * 30.4))
        cash_out = out_date.isoformat()

    content = render("runway-forecast-template.md", {
        "DATE": today,
        "WINDOW": str(r["trailing_months"]),
        "CASH": money(r["cash"]),
        "BURN": money(r["burn"]),
        "GROSS": money(r["gross"]),
        "RUNWAY": runway_months,
        "GROSS_RUNWAY": gross_runway,
        "CASH_OUT_DATE": cash_out,
        "EXPECTED_CASH": money(config()["financing"].get("cash_expected_usd")),
        "MONTHS_TABLE": _months_table(r),
        "RANGE": f"{r['lo']} → {r['hi']}",
    })
    path = write("runway", f"runway-forecast-{today}.md", content)
    print(f"  Cash {money(r['cash'])} · gross spend {money(r['gross'])}/mo "
          f"(conservative runway {gross_runway}) · net burn {money(r['burn'])}/mo.")
    print(f"  Report: {rel(path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
