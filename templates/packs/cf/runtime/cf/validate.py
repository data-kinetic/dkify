"""Validate finance key numbers against bank actuals.

Checks the figures the finance story rests on (seeded into config.yaml) against what the bank
actually shows:

  - cash position:   config financing.cash_expected_usd  vs  summed depository balances
  - monthly burn:    config financing.monthly_burn_usd    vs  computed trailing burn
  - financing inflows: executed total (docs)              vs  bank-matched deposits

Each check gets a severity (OK / LOW / MEDIUM / HIGH) by how far actual drifts from claimed.
Writes outputs/validation/fundraising-validation-<date>.md.

Run:  python -m cf.validate
"""
from __future__ import annotations

import datetime as dt

from . import reconcile, runway
from ._ctx import config
from .report import money, render, write, rel


def _severity(claimed: float, actual: float) -> str:
    if claimed in (None, 0):
        return "MEDIUM"
    drift = abs(actual - claimed) / abs(claimed)
    if drift <= 0.02:
        return "OK"
    if drift <= 0.10:
        return "LOW"
    if drift <= 0.25:
        return "MEDIUM"
    return "HIGH"


def validate() -> dict:
    fin = config()["financing"]
    rec = reconcile.reconcile()
    rw = runway.compute()

    cash_claimed = fin.get("cash_expected_usd")
    cash_actual = rec["cash"]
    burn_claimed = fin.get("monthly_burn_usd")
    burn_actual = rw["gross"]   # gross operating spend — comparable to a modeled monthly burn

    executed = sum(s["amount_usd"] for s in fin["safes"]
                   if s.get("amount_usd") is not None and s.get("status") == "executed")
    matched_total = sum(-m["txn"]["amount"] for m in rec["matched"])

    checks = [
        {"name": "Cash position", "claimed": cash_claimed, "actual": cash_actual,
         "sev": _severity(cash_claimed, cash_actual),
         "note": f"as-of {fin.get('as_of')}; live balances summed across depository accounts"},
        {"name": "Monthly burn", "claimed": burn_claimed, "actual": burn_actual,
         "sev": _severity(burn_claimed, burn_actual),
         "note": f"trailing {rw['trailing_months']}mo gross operating spend (transfers excluded)"},
        {"name": "Executed financing inflows", "claimed": executed, "actual": matched_total,
         "sev": _severity(executed, matched_total),
         "note": f"{len(rec['matched'])} tranches matched to bank deposits"},
    ]
    return {"checks": checks, "rec": rec, "rw": rw,
            "runway": rw["gross_runway"], "recovered": rec["recovered"]}


def _checks_table(checks) -> str:
    rows = ["| Check | Claimed (docs) | Actual (bank) | Drift | Severity |",
            "|---|---|---|---|---|"]
    for c in checks:
        claimed, actual = c["claimed"], c["actual"]
        drift = "—"
        if claimed:
            drift = f"{(actual - claimed) / claimed * 100:+.0f}%"
        rows.append(f"| {c['name']} | {money(claimed)} | {money(actual)} | {drift} | "
                    f"**{c['sev']}** — {c['note']} |")
    return "\n".join(rows)


def _findings(result) -> str:
    out = []
    for c in result["checks"]:
        if c["sev"] != "OK":
            out.append(f"- **{c['name']} [{c['sev']}]** — docs say {money(c['claimed'])}, "
                       f"bank shows {money(c['actual'])}. Reconcile before quoting to investors.")
    for r in result["recovered"]:
        out.append(f"- **{r['safe']['holder']} amount recovered** as {money(r['amount'])} "
                   f"(`{r['txn']['transaction_id']}`) — update the upstream open item.")
    if not out:
        out.append("- All finance figures are within tolerance of bank actuals.")
    return "\n".join(out)


def main():
    today = dt.date.today().isoformat()
    result = validate()
    runway_s = f"{result['runway']:.1f} months" if result["runway"] else "n/a"

    content = render("fundraising-validation-template.md", {
        "DATE": today,
        "AS_OF": config()["financing"].get("as_of"),
        "CHECKS_TABLE": _checks_table(result["checks"]),
        "FINDINGS": _findings(result),
        "RUNWAY": runway_s,
        "CASH": money(result["rec"]["cash"]),
    })
    path = write("validation", f"fundraising-validation-{today}.md", content)
    worst = max((c["sev"] for c in result["checks"]),
                key=lambda s: ["OK", "LOW", "MEDIUM", "HIGH"].index(s))
    print(f"  Validated 3 figures vs bank actuals — worst severity: {worst}.")
    print(f"  Report: {rel(path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
