"""`cap` — command line for the cap-table engine.

The TypeScript had no CLI: its entry points were a Next.js UI, four API routes, and an MCP
server. Depending on it from this harness would have meant writing this file anyway, against
untracked source. So it lives here, and scenario-JSON-in / numbers-out is the interface.

Read-only by construction. Nothing here writes to the scenario store.
"""
from __future__ import annotations

import argparse
import json
import sys

from . import scenario as scenario_mod
from .captable import build_cap_table
from .types import as_dict


def _pct(x: float) -> str:
    return f"{x * 100:.2f}%"


def _money(x: float) -> str:
    return f"${x:,.0f}"


def cmd_scenarios(args) -> int:
    rows = scenario_mod.list_scenarios()
    if not rows:
        print(f"  no scenarios in {scenario_mod.scenarios_dir()}")
        return 1
    width = max(len(r["id"]) for r in rows)
    for r in rows:
        print(f"  {r['id']:<{width}}  {r['label']}")
    print(f"\n  {len(rows)} scenarios in {scenario_mod.scenarios_dir()}")
    return 0


def cmd_run(args) -> int:
    result = build_cap_table(scenario_mod.load_scenario(args.scenario_id))

    if args.json:
        print(json.dumps(as_dict(result), indent=2, default=str))
        return 0

    print(f"\n  {result.label}\n")
    for r in result.rounds:
        print(f"  Round {r.round_id}: {_money(r.pre_money)} pre / {_money(r.post_money)} post "
              f"@ ${r.price_per_share:,.4f}/share")
        print(f"    new money {_money(r.price_per_share * r.new_shares)} for "
              f"{r.new_shares:,} shares = {_pct(r.new_investor_pct)}")
        print(f"    pool {_pct(r.pool.post_pct)} post ({r.pool.timing}, "
              f"+{r.pool.added_shares:,} authorised)")
        print(f"    converged in {r.iterations} iterations, residual {r.residual:.2e}")
        for c in r.conversions:
            print(f"      {c.instrument_id:<20} {c.basis_used:<9} "
                  f"{c.shares_issued:>10,} sh @ ${c.conversion_price:,.4f}")
        print()

    print(f"  {'Holder':<34} {'Shares':>12} {'FD %':>9}")
    print(f"  {'-' * 34} {'-' * 12} {'-' * 9}")
    for row in result.ownership:
        print(f"  {row.holder_name[:34]:<34} {row.fully_diluted_shares:>12,} "
              f"{_pct(row.fully_diluted_pct):>9}")
    total = sum(row.fully_diluted_pct for row in result.ownership)
    print(f"  {'TOTAL':<34} {'':>12} {_pct(total):>9}")

    if result.valuation and result.valuation.reconciliation:
        rec = result.valuation.reconciliation
        mark = "OK" if rec["consistent"] else "OUTSIDE ±15%"
        print(f"\n  Valuation: ARR-implied {_money(rec['arr_implied_valuation'])} vs round post "
              f"{_money(rec['round_post_money'])} — {_pct(rec['delta_pct'])} [{mark}]")

    for w in result.warnings:
        print(f"  WARN  {w}")

    # A cap table whose fully-diluted column does not sum to 100% has lost or invented shares.
    # Exit non-zero rather than printing it as though it were fine.
    if abs(total - 1.0) > 1e-6:
        print(f"\n  FAIL — fully-diluted ownership sums to {_pct(total)}, not 100%.",
              file=sys.stderr)
        return 1
    return 0


_COMMANDS = {
    "scenarios": (cmd_scenarios, "list every scenario in the store"),
    "run": (cmd_run, "build one scenario and print the resulting cap table"),
}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="cap", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("scenarios", help=_COMMANDS["scenarios"][1])

    run = sub.add_parser("run", help=_COMMANDS["run"][1])
    run.add_argument("scenario_id")
    run.add_argument("--json", action="store_true", help="emit the full result as JSON")

    args = parser.parse_args(argv)
    return _COMMANDS[args.command][0](args)


if __name__ == "__main__":
    sys.exit(main())
