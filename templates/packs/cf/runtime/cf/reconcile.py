"""Reconcile bank deposits against expected financing inflows.

Matches credits in the local store to the inflows in config.yaml: financing.safes. Matching is
**name-first**: bank wires carry an `ORIG:`/sender field, which is the strongest signal. A
match is classified by its evidence:

  - name+amount : sender name AND amount agree    -> strongest (confirmed)
  - name        : sender name agrees, amount off  -> confirmed sender, review amount
  - amount+date : amount AND date agree, no name   -> probable, name not visible
  - (unknown-amount inflows)  recovered ONLY when the sender name matches — never by date alone,
                              so a revenue wire near the expected date can't be mistaken for one.

Date is reported (and flagged when it drifts past the window) but does not by itself make or
break a name match — documented inflow dates and settlement dates often differ by months.

Writes outputs/reconciliation/reconciliation-<date>.md and updates memory/.

Run:  python -m cf.reconcile
"""
from __future__ import annotations

import datetime as dt
import re

from . import store
from ._ctx import config
from .report import money, render, write, rel

# Entity/suffix words that don't identify a holder — excluded from name tokens.
_STOP = {
    "the", "and", "llc", "lp", "inc", "corp", "ltd", "ag", "trust", "rev", "ventures",
    "iv", "co", "fund", "family", "capital", "partners", "holdings", "group", "limited",
    "revocable", "of",
}


def _deposit_amount(row) -> float:
    return -float(row["amount"])  # Plaid: credit is negative; magnitude = money in


def _text(row) -> str:
    return f"{row['name'] or ''} {row['merchant_name'] or ''}".lower()


def _name_tokens(safe: dict) -> set[str]:
    """Distinctive name tokens for a holder, plus any explicit config aliases."""
    toks = set()
    for w in re.split(r"[^a-z0-9]+", safe["holder"].lower()):
        if len(w) > 2 and w not in _STOP and not w.isdigit():
            toks.add(w)
    for a in safe.get("aliases", []) or []:
        toks.add(str(a).lower())
    return toks


def _name_hit(safe: dict, row) -> bool:
    text = _text(row)
    return any(tok in text for tok in _name_tokens(safe))


def _parse_date(s: str) -> dt.date:
    return dt.date.fromisoformat(str(s)[:10])


def reconcile() -> dict:
    cfg = config()
    fin = cfg["financing"]
    tol = fin["match"]["amount_tolerance_usd"]
    window = fin["match"]["date_window_days"]
    safes = fin["safes"]

    with store.connect() as conn:
        deposits = [dict(r) for r in store.deposits(conn)]
        cash = store.total_cash(conn)
        n_txn = store.count_transactions(conn)

    used: set[str] = set()
    matched, unmatched_safes, recovered = [], [], []

    known = [s for s in safes if s.get("amount_usd") is not None]
    unknown = [s for s in safes if s.get("amount_usd") is None]

    def _amt_ok(d, target):
        return abs(_deposit_amount(d) - target) <= tol

    def _record_match(safe, d, basis):
        used.add(d["transaction_id"])
        exp = _parse_date(safe["expected_date"])
        ddays = abs((_parse_date(d["date"]) - exp).days)
        matched.append({"safe": safe, "txn": d, "basis": basis, "date_diff": ddays,
                        "date_flag": ddays > window})

    # Pass 1 — name + amount (strongest). Largest inflows first.
    for safe in sorted(known, key=lambda s: -s["amount_usd"]):
        cands = [d for d in deposits if d["transaction_id"] not in used
                 and _name_hit(safe, d) and _amt_ok(d, safe["amount_usd"])]
        if cands:
            cands.sort(key=lambda d: abs(_deposit_amount(d) - safe["amount_usd"]))
            _record_match(safe, cands[0], "name+amount")

    # Pass 2 — name only (sender matches, amount differs): confirm sender, flag amount.
    pending = [s for s in known if s not in [m["safe"] for m in matched]]
    for safe in sorted(pending, key=lambda s: -s["amount_usd"]):
        cands = [d for d in deposits if d["transaction_id"] not in used and _name_hit(safe, d)]
        if cands:
            cands.sort(key=lambda d: abs(_deposit_amount(d) - safe["amount_usd"]))
            _record_match(safe, cands[0], "name-only (amount differs)")

    # Pass 3 — amount + date, no name (for wires whose sender isn't in the description).
    pending = [s for s in known if s not in [m["safe"] for m in matched]]
    for safe in sorted(pending, key=lambda s: -s["amount_usd"]):
        exp = _parse_date(safe["expected_date"])
        cands = [d for d in deposits if d["transaction_id"] not in used
                 and _amt_ok(d, safe["amount_usd"])
                 and abs((_parse_date(d["date"]) - exp).days) <= window]
        if cands:
            cands.sort(key=lambda d: (abs(_deposit_amount(d) - safe["amount_usd"]),
                                      abs((_parse_date(d["date"]) - exp).days)))
            _record_match(safe, cands[0], "amount+date (name not confirmed)")
        else:
            unmatched_safes.append(safe)

    # Unknown-amount inflows: recover ONLY on a sender-name match. No name → not found
    # (never grab a nearby deposit, which is how a revenue wire becomes a false "recovery").
    for safe in unknown:
        cands = [d for d in deposits if d["transaction_id"] not in used and _name_hit(safe, d)]
        if cands:
            exp = _parse_date(safe["expected_date"])
            cands.sort(key=lambda d: abs((_parse_date(d["date"]) - exp).days))
            best = cands[0]
            used.add(best["transaction_id"])
            recovered.append({"safe": safe, "txn": best, "amount": _deposit_amount(best),
                              "alternatives": len(cands) - 1})
        else:
            unmatched_safes.append(safe)

    floor = max(tol * 2, 10000)
    unmatched_deposits = [d for d in deposits
                          if d["transaction_id"] not in used and _deposit_amount(d) >= floor]
    unmatched_deposits.sort(key=lambda d: -_deposit_amount(d))

    return {
        "matched": matched, "unmatched_safes": unmatched_safes,
        "recovered": recovered, "unmatched_deposits": unmatched_deposits,
        "cash": cash, "n_txn": n_txn, "n_deposits": len(deposits),
    }


# ─── Rendering ────────────────────────────────────────────────────────
def _orig(row) -> str:
    """Pull the sender from a wire description's ORIG: field, if present."""
    m = re.search(r"ORIG:\s*(?:\d+/)?([^I]+?)(?:\s+ID:|\s+SND BK:|$)", row["name"] or "")
    return m.group(1).strip() if m else (row["merchant_name"] or "")


def _matched_table(matched) -> str:
    if not matched:
        return "_No financing deposits matched._"
    rows = ["| Inflow | Expected | Deposit | Date | Δdays | Evidence | Sender |",
            "|---|---|---|---|---|---|---|"]
    for m in matched:
        s, t = m["safe"], m["txn"]
        flag = " ⚠" if m["date_flag"] else ""
        rows.append(f"| {s['holder']} | {money(s['amount_usd'])} | {money(-t['amount'])} | "
                    f"{t['date']} | {m['date_diff']}{flag} | {m['basis']} | "
                    f"{_orig(t)[:28]} |")
    return "\n".join(rows)


def _recovered_table(recovered) -> str:
    if not recovered:
        return "_No unknown-amount inflows recovered (none had a matching sender in the feed)._"
    rows = ["| Inflow | Recovered amount | Deposit date | Sender | transaction_id |",
            "|---|---|---|---|---|"]
    for r in recovered:
        s = r["safe"]
        rows.append(f"| {s['holder']} | **{money(r['amount'])}** | {r['txn']['date']} | "
                    f"{_orig(r['txn'])[:28]} | `{r['txn']['transaction_id']}` |")
    return "\n".join(rows)


def _unmatched_safes_list(unmatched) -> str:
    if not unmatched:
        return "_None — every expected inflow was found._"
    out = []
    for s in unmatched:
        amt = money(s["amount_usd"]) if s.get("amount_usd") is not None else "unknown amount"
        out.append(f"- **{s['holder']}** — {amt}, expected ≈ {s['expected_date']} "
                   f"({s.get('status', '')}) — **no matching deposit found** "
                   f"(likely pre-dates the synced window or sits in another account)")
    return "\n".join(out)


def _unmatched_deposits_list(deposits) -> str:
    if not deposits:
        return "_None above the materiality floor._"
    out = []
    for d in deposits[:25]:
        out.append(f"- {money(-d['amount'])} on {d['date']} — {_orig(d)[:40]} "
                   f"(`{d['transaction_id']}`)")
    return "\n".join(out)


def _discrepancy(result) -> str:
    """Report computed reconciliation facts (no hard-coded narrative — it goes stale)."""
    fin = config()["financing"]
    safes = fin["safes"]
    executed = sum(s["amount_usd"] for s in safes if s.get("amount_usd") is not None
                   and s.get("status") == "executed")
    not_received = [s for s in safes if s.get("status") == "not_received"]
    not_received_total = sum(s["amount_usd"] for s in not_received if s.get("amount_usd"))
    matched_total = sum(-m["txn"]["amount"] for m in result["matched"])

    lines = [
        f"- **Bank-confirmed financing deposits: {money(matched_total)} across "
        f"{len(result['matched'])} tranche(s).** This is the total actually received.",
        f"- **Executed roster (status=executed): {money(executed)}** · "
        f"bank-confirmed: {money(matched_total)}.",
    ]
    if not_received:
        names = ", ".join(f"{s['holder']} {money(s['amount_usd'])} ({s.get('expected_date')})"
                          for s in not_received)
        lines.append(f"- **Documented but NOT received: {money(not_received_total)}** — {names}. "
                     "No matching wire exists in the feed. Confirm with the counterparty "
                     "before any cap table or deck relies on it.")
    if result["recovered"]:
        for r in result["recovered"]:
            lines.append(f"- **{r['safe']['holder']} — recovered {money(r['amount'])}** "
                         f"(`{r['txn']['transaction_id']}`).")
    if result["unmatched_safes"]:
        lines.append(f"- {len(result['unmatched_safes'])} expected inflow(s) still unmatched "
                     "(see below) — pre-date the data floor or were not received.")
    return "\n".join(lines)


def main():
    today = dt.date.today().isoformat()
    result = reconcile()

    content = render("reconciliation-report-template.md", {
        "DATE": today,
        "AS_OF": config()["financing"]["as_of"],
        "N_TXN": str(result["n_txn"]),
        "N_DEPOSITS": str(result["n_deposits"]),
        "CASH": money(result["cash"]),
        "N_MATCHED": str(len(result["matched"])),
        "N_UNMATCHED_SAFES": str(len(result["unmatched_safes"])),
        "N_UNMATCHED_DEPOSITS": str(len(result["unmatched_deposits"])),
        "MATCHED_TABLE": _matched_table(result["matched"]),
        "RECOVERED_TABLE": _recovered_table(result["recovered"]),
        "UNMATCHED_SAFES": _unmatched_safes_list(result["unmatched_safes"]),
        "UNMATCHED_DEPOSITS": _unmatched_deposits_list(result["unmatched_deposits"]),
        "DISCREPANCY": _discrepancy(result),
    })
    path = write("reconciliation", f"reconciliation-{today}.md", content)

    print(f"  Matched {len(result['matched'])} financing deposit(s); "
          f"{len(result['unmatched_safes'])} unmatched; "
          f"{len(result['recovered'])} recovered.")
    print(f"  Report: {rel(path)}")
    print("\n  Review the discrepancy section, then log decisions in "
          ".dk-cf/memory/decisions.md.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
