"""Month-end close for a period.

Reconstructs opening and closing cash balances from the current balance and transaction
movements (Plaid returns point-in-time balances, so we roll them backward):

    balance_effect(txn) = -amount            # a debit (amount>0) lowers the balance
    closing(end)  = current_cash + sum(amount for depository txns dated AFTER end)
    opening(start)= current_cash + sum(amount for depository txns dated >= start)

Produces categorized totals, a balance tie-out (opening + net == closing), and a close
checklist. Writes outputs/month-end/<YYYY-MM>/{close.md,close-checklist.md,balances.csv}.

Run:  python -m cf.close [YYYY-MM]
"""
from __future__ import annotations

import csv
import datetime as dt
from collections import defaultdict

from . import store
from .categorize import categorize
from ._ctx import practice_dir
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


def _dep_amount_sum(conn, where: str, params: tuple) -> float:
    row = conn.execute(
        "SELECT COALESCE(SUM(t.amount),0) AS s FROM transactions t "
        "JOIN accounts a ON a.account_id = t.account_id "
        f"WHERE a.type='depository' AND t.pending=0 AND {where}", params).fetchone()
    return float(row["s"] or 0.0)


def _depository_accounts(conn):
    return conn.execute(
        "SELECT account_id, name, mask, current FROM accounts WHERE type='depository'"
    ).fetchall()


def _account_amount_sum(conn, account_id: str, *, after: str) -> float:
    """Signed amount total for one account, for settled rows dated after `after`."""
    row = conn.execute(
        "SELECT COALESCE(SUM(amount),0) AS s FROM transactions "
        "WHERE account_id=? AND pending=0 AND date > ?", (account_id, after)).fetchone()
    return float(row["s"] or 0.0)


def compute(period: str) -> dict:
    start, end = _period_bounds(period)
    with store.connect() as conn:
        cash = store.total_cash(conn)
        after_end = _dep_amount_sum(conn, "t.date > ?", (end,))
        from_start = _dep_amount_sum(conn, "t.date >= ?", (start,))
        in_period_amt = _dep_amount_sum(conn, "t.date >= ? AND t.date <= ?", (start, end))
        rows = [dict(r) for r in store.transactions_between(conn, start, end)]
        per_account = []
        for a in _depository_accounts(conn):
            cur = float(a["current"] or 0.0)
            per_account.append({
                "account_id": a["account_id"], "name": a["name"], "mask": a["mask"],
                "opening": cur + _account_amount_sum(conn, a["account_id"], after=start),
                "closing": cur + _account_amount_sum(conn, a["account_id"], after=end),
            })

    closing = cash + after_end
    opening = cash + from_start
    net_inflow = -in_period_amt          # credits minus debits

    inflow = sum(-r["amount"] for r in rows if r["amount"] < 0)
    outflow = sum(r["amount"] for r in rows if r["amount"] > 0)
    by_cat: dict[str, float] = defaultdict(float)
    for r in rows:
        if r["amount"] > 0:
            by_cat[categorize(r["name"], r["merchant_name"], r["pfc_primary"])] += r["amount"]

    # WHAT CAN AND CANNOT BE VERIFIED HERE.
    #
    # `opening + net == closing` is NOT evidence, however it is computed. This function
    # originally set `opening = closing - net_inflow` and then reported
    # `abs((opening + net_inflow) - closing) < 0.01` as the tie — which is `abs(x - x)`, a ✓
    # that is arithmetically incapable of failing, in the one artifact whose entire purpose is
    # the tie.
    #
    # Deriving `opening` from its own query (as it now is) does NOT fix that. The three WHERE
    # clauses partition the same rows — `>= start` splits exactly into `<= end` and `> end` —
    # so the identity still holds by construction; it just moves the tautology into SQL. Plaid
    # returns a point-in-time balance and no historical one, so a true tie-out is not available
    # from this data at all. Saying so is better than printing a tick for it.
    #
    # What IS falsifiable: these are depository accounts, so a derived balance below zero
    # cannot have happened, and means the transaction history for that account is incomplete.
    # Checked PER ACCOUNT, because a negative on one account is routinely masked by a positive
    # on another once summed.
    tie_delta = (opening + net_inflow) - closing
    negative = [a for a in per_account
                if a["opening"] < -0.01 or a["closing"] < -0.01]

    return {"period": period, "start": start, "end": end, "opening": opening,
            "closing": closing, "inflow": inflow, "outflow": outflow,
            "net": net_inflow, "by_cat": dict(by_cat), "n_txn": len(rows),
            "per_account": per_account,
            "negative_accounts": negative,
            # Published so a failure is diagnosable rather than just red.
            "tie_delta": round(tie_delta, 2),
            "tie_out": not negative}


def _cat_table(by_cat) -> str:
    if not by_cat:
        return "_No categorized outflows in the period._"
    rows = ["| Category | Outflow |", "|---|---|"]
    for c in sorted(by_cat, key=lambda c: -by_cat[c]):
        rows.append(f"| {c} | {money(by_cat[c])} |")
    return "\n".join(rows)


def _write_csv(period: str, r) -> None:
    base = practice_dir("month-end") / period
    base.mkdir(parents=True, exist_ok=True)
    with open(base / "balances.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["metric", "amount"])
        for k in ("opening", "inflow", "outflow", "net", "closing"):
            w.writerow([k, f"{r[k]:.2f}"])


def main(argv=None):
    period = (argv[0] if argv else None) or _latest_period()
    r = compute(period)
    # The report says what was actually checked. "✓ balances tie out" was a claim this data
    # cannot support — see the note in `compute`. The pass line therefore states the limit
    # rather than implying a reconciliation that did not happen; a reader who believes a tie
    # was verified will not go looking for the history that is missing.
    if r["negative_accounts"]:
        who = ", ".join(f"{a['name']} ({a['mask']}) opening {money(a['opening'])} / "
                        f"closing {money(a['closing'])}" for a in r["negative_accounts"])
        tie = (f"✗ {len(r['negative_accounts'])} account(s) roll back to a NEGATIVE balance "
               f"— {who}. A depository account cannot go below zero, so the transaction "
               f"history for it is incomplete and these figures cannot be relied on.")
    else:
        tie = ("✓ no account rolls back to a negative balance. Note: balances are "
               "reconstructed from the current balance, so `opening + net = closing` holds "
               "by construction and is **not** an independent tie-out — Plaid exposes no "
               "historical balance to reconcile against.")

    close_md = render("month-end-close-template.md", {
        "PERIOD": period, "RANGE": f"{r['start']} → {r['end']}",
        "OPENING": money(r["opening"]), "CLOSING": money(r["closing"]),
        "INFLOW": money(r["inflow"]), "OUTFLOW": money(r["outflow"]),
        "NET": money(r["net"]), "N_TXN": str(r["n_txn"]),
        "TIE_OUT": tie, "CAT_TABLE": _cat_table(r["by_cat"]),
    })
    checklist_md = render("close-checklist-template.md", {
        "PERIOD": period, "TIE_OUT": tie,
        "CLOSING": money(r["closing"]), "N_TXN": str(r["n_txn"]),
    })
    p1 = write_period("month-end", period, "close.md", close_md)
    write_period("month-end", period, "close-checklist.md", checklist_md)
    _write_csv(period, r)
    print(f"  {period}: opening {money(r['opening'])} → closing {money(r['closing'])} "
          f"(net {money(r['net'])}). {tie}.")
    print(f"  Report: {rel(p1)}")
    return 0


if __name__ == "__main__":
    import sys
    raise SystemExit(main(sys.argv[1:]))
