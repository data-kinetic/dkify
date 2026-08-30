"""`ops` / `python -m ops` dispatcher — corporate records: entities, insurance, vendors, HR.

Usage: ops <command> [--today YYYY-MM-DD]
  vendors    the vendor and contract book — active count, priced spend, what is unpriced
  insurance  the insurance programme — bound cover, premium, what is expiring
  entities   the corporate entity register — filings due, good standing
  renewals   everything falling due across all three ledgers, soonest first
  facts      emit .dk/packs/ops/facts.json from the ledgers (the pack's published feed)
  show       read .dk/packs/ops/facts.json back through dk_runtime and print every figure

`--today` pins the date the renewal windows are measured from and, for `facts`, the ledger's
`generated` stamp. It exists so a dated report can be reproduced; it is validated rather than
tolerated, because falling back to the real today on a bad value would make a dated report
quietly undated.

Every command that reads a ledger prints the warnings the read produced. That is not a
courtesy: a summary printed over an empty or half-priced register, with a zero exit code, is
the same silent degradation as a figure rendered from a missing feed — one layer further out,
where nobody is looking for it.
"""
from __future__ import annotations

import datetime as dt
import sys

from . import config, facts as factsmod, ledgers
from .ledgers import OpsLedgerError


def _print_warnings(warnings) -> None:
    for w in warnings:
        print(f"  ⚠ {w}")


def _money(x) -> str:
    return "—" if x is None else f"${x:,.0f}"


def _money_total(spec, active, column):
    """This pack's one answer to "what do these active rows record under this money column?".

    A one-line pass-through to `facts.money_total` so the two commands cannot plumb it
    differently, and so the label column comes off the spec rather than being typed out beside
    each call — the same slip that put a second copy of `spec.plural` in `facts.py`.
    """
    return factsmod.money_total(active, column=column, label_column=spec.label_column)


def _print_no_total(spec, total, unpriced, column) -> None:
    """Say why the headline has no money figure, when `money_total` has decided it has none.

    In the emitter's words, from the emitter's function: `ops facts` prints this same sentence
    as a warning over the same register, and a reader who runs both commands must not be given
    two accounts of one absence.
    """
    if total is not None:
        return
    print("  ⚠ " + factsmod.no_total_warning(
        unpriced, column=column, subject=spec.subject, plural=spec.plural,
        consequence="the headline above has no figure to print"))


def cmd_vendors(today: dt.date) -> int:
    spec = ledgers.SPECS["vendors"]
    rows = ledgers.read("vendors")
    live = ledgers.active(rows)
    # `facts.money_total`, not a sum written out here. This command asks the emitter's question
    # of the emitter's register, so it has to get the emitter's answer: summing `priced`
    # unconditionally made `sum([])` print "$0/yr across 0 priced" over two unpriced active
    # vendors — with a zero exit code — while `ops facts` over the same file omitted the figure
    # and warned. Two commands, one register, opposite answers.
    total, priced, unpriced = _money_total(spec, live, "annual_cost_usd")
    window = config.expiring_days()

    print(f"  Vendors: {len(live)} active of {len(rows)} on the register · "
          f"{_money(total)}/yr across {len(priced)} priced")
    for r in sorted(live, key=lambda r: -(r["annual_cost_usd"] or 0)):
        term = r["contract_end"].isoformat() if r["contract_end"] else "no term recorded"
        auto = " · auto-renews" if r["auto_renew"] == "yes" else ""
        print(f"    {r['vendor']:<40} {_money(r['annual_cost_usd']):>12}  {term}{auto}")
    due = ledgers.expiring(live, "contract_end", today=today, within_days=window)
    print(f"  {len(due)} contract(s) ending within {window} days of {today.isoformat()}.")
    _print_no_total(spec, total, unpriced, "annual_cost_usd")
    if ledgers.has_examples(rows):
        print("  ⚠ this register still contains example rows — see record_status.")
    return 0


def cmd_insurance(today: dt.date) -> int:
    spec = ledgers.SPECS["insurance"]
    rows = ledgers.read("insurance")
    bound = ledgers.active(rows)
    # As in `cmd_vendors`, through the same function. An unpriced policy is left out of the sum
    # and counted separately, so a headline standing on SOME of the programme is a floor and
    # says how many policies that is. Standing on none of it there is no floor left to print:
    # `money_total` returns None rather than `sum([])`'s 0, `_money` renders it `—`, and
    # `_print_no_total` says why. `facts.build` omits the figure over that same register —
    # which is the point of both reading one function, since the two used to disagree.
    premium, priced, unpriced = _money_total(spec, bound, "annual_premium_usd")
    window = config.expiring_days()

    print(f"  Insurance: {len(bound)} bound polic(ies) of {len(rows)} on the register · "
          f"{_money(premium)}/yr in premium across {len(priced)} priced")
    for r in rows:
        # Quoted and lapsed rows are printed too, and labelled. A programme review is exactly
        # when "we have a quote we never bound" needs to be visible.
        #
        # `expires —` beside `active` reads as "does not lapse"; what it means is that nobody
        # wrote the date down, on the one register whose own header says silent lapse is the
        # failure it exists to prevent. `cmd_vendors` has said "no term recorded" for the same
        # gap all along. A quote keeps the dash: it has no dates on purpose, because a quote
        # with an effective date in it reads as cover that exists.
        expiry = (r["expiry_date"].isoformat() if r["expiry_date"]
                  else "no expiry recorded" if r["status"] == "active" else "—")
        print(f"    {r['policy']:<34} {r['status']:<8} {_money(r['coverage_limit_usd']):>12} "
              f"limit  expires {expiry}")
    lapsing = ledgers.expiring(bound, "expiry_date", today=today, within_days=window)
    print(f"  {len(lapsing)} polic(ies) expiring within {window} days of {today.isoformat()}.")
    # Named on their own line as well as in the register above, because the register is what a
    # reader skims and a missing date is the one row in it that shows nothing to notice.
    undated = sorted(r["policy"] for r in bound if r["expiry_date"] is None)
    if undated:
        print(f"  ⚠ {len(undated)} bound polic(ies) carry no expiry date "
              f"({', '.join(undated)}) — they can never appear in the window above, and cover "
              f"that lapses silently is the failure this ledger exists to prevent.")
    _print_no_total(spec, premium, unpriced, "annual_premium_usd")
    if ledgers.has_examples(rows):
        print("  ⚠ this register still contains example rows — see record_status.")
    return 0


def cmd_entities(today: dt.date) -> int:
    rows = ledgers.read("entities")
    live = ledgers.active(rows)

    print(f"  Entities: {len(live)} active of {len(rows)} on the register")
    for r in live:
        # `unknown` is a real answer in this register — entities.csv's header says so, and the
        # enum carries it precisely so a curator who has looked and cannot get a certificate has
        # somewhere honest to put that. So it cannot also be what a never-filled cell prints:
        # the default made "nobody has looked at this row" indistinguishable from "somebody
        # looked and could not confirm it", and it is the first of those that needs doing.
        standing = r["good_standing"] or "not recorded"
        print(f"    {r['entity']:<44} {r['jurisdiction']:<12} standing: {standing}")
    unconfirmed = [r["entity"] for r in live if r["good_standing"] != "yes"]
    if unconfirmed:
        print(f"  {len(unconfirmed)} entit(ies) with unconfirmed good standing: "
              f"{', '.join(unconfirmed)}")
    if ledgers.has_examples(rows):
        print("  ⚠ this register still contains example rows — see record_status.")
    return 0


def cmd_renewals(today: dt.date) -> int:
    """The to-do list, and therefore the command that most needs to say what it is made of.

    This was the only ledger-reading command that printed no example-rows warning. It is also
    the one whose output nobody merely reads: `vendors`, `insurance` and `entities` print a
    register, `renewals` prints dates that go into a calendar and get chased. A scaffolded row
    saying cover lapses in July, printed unmarked, is the shortest route this pack has for
    example data to escape into the real world, and it was the one left unguarded.

    The registers are named individually because this command spans three of them. "Some
    ledger here is scaffolded" leaves the reader to work out which of the dates in front of
    them they are allowed to act on, which is the work the warning is supposed to save.
    """
    window = config.expiring_days()
    rows = ledgers.read_all()
    due = factsmod.renewals(rows=rows, today=today, window=window)
    print(f"  Due within {window} days of {today.isoformat()}:")
    if not due:
        # An empty list rendered as nothing reads as "the command did not run".
        print("    nothing falls due in this window.")
    for item in due:
        overdue = " (OVERDUE)" if item["due"] < today else ""
        print(f"    {item['due'].isoformat()}  {item['kind']:<16} {item['subject']:<40} "
              f"{item['detail']}{overdue}")
    # After the empty case too, and that is the case that needs it most: "nothing falls due"
    # over a register of placeholders is a clean bill of health issued about a company nobody
    # has written down yet, with no odd-looking row on screen to prompt anyone to check.
    scaffolded = [ledgers.SPECS[n].name for n in sorted(rows) if ledgers.has_examples(rows[n])]
    if scaffolded:
        print(f"  ⚠ the {', '.join(scaffolded)} register(s) still contain example rows, so "
              f"some dates above are placeholders — see record_status.")
    return 0


def cmd_facts(today: dt.date) -> int:
    res = factsmod.write(today=today)
    print(f"  Ops ledger emitted: {res['path']} "
          f"({res['figures']} figures, {res['tables']} tables)")
    _print_warnings(res["warnings"])
    return 0


def cmd_show(today: dt.date) -> int:
    """Read the emitted ledger back through `dk_runtime.facts`.

    The round trip is the point: this is the same call any other pack would make to quote an
    ops figure, so if the envelope we write is not one the shared reader accepts, it fails
    here rather than in somebody else's report.
    """
    from dk_runtime.facts import LedgerError

    try:
        led = factsmod.ledger()
    except LedgerError as e:
        print(f"  ✗ {e}")
        return 1
    print(f"  {led.spec.name} · {led.entity()} · generated {led.generated()}")
    for key in led.data.get("figures", {}):
        print(f"    {key:<34} {led.display(key):<28} {led.confidence(key)}")
    _print_warnings(led.warnings())
    return 0


_COMMANDS = {
    "vendors": cmd_vendors, "insurance": cmd_insurance, "entities": cmd_entities,
    "renewals": cmd_renewals, "facts": cmd_facts, "show": cmd_show,
}


def _parse_today(argv: list[str]) -> tuple[dt.date | None, str | None]:
    """Pull `--today YYYY-MM-DD` out of argv. Returns (date, error)."""
    if "--today" not in argv:
        return dt.date.today(), None
    i = argv.index("--today")
    raw = argv[i + 1] if i + 1 < len(argv) else ""
    del argv[i:i + 2]
    try:
        return dt.date.fromisoformat(raw), None
    except ValueError:
        return None, (f"--today wants an ISO date (YYYY-MM-DD); got {raw!r}. It is not "
                      f"defaulted on a bad value, because a report that silently used a "
                      f"different day from the one it was asked for is worse than no report.")


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    today, err = _parse_today(argv)
    if err:
        print(f"  ✗ {err}")
        return 2
    if not argv:
        print(__doc__)
        return 0
    if argv[0] not in _COMMANDS:
        print(f"  ✗ unknown command {argv[0]!r}. Known: {', '.join(sorted(_COMMANDS))}.")
        return 2
    try:
        return _COMMANDS[argv[0]](today)
    except OpsLedgerError as e:
        # The ledgers are hand-edited, so an unreadable one is an ordinary Tuesday, not a
        # crash to report. The message already names the file, the row and the cell; what a
        # traceback would add is noise. A non-zero exit is what stops a caller believing it.
        print(f"  ✗ {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
