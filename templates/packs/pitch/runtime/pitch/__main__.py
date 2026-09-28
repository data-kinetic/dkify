"""pitch — reconciled Series A deck + supporting materials, every figure from the gtm ledger.

usage: python -m pitch <command>

  deck        pitch deck → HTML + editable PPTX + spec.json  → outputs/series-a/pitch-deck/
  exec        executive summary                              → outputs/series-a/exec-summary.md
  teaser      one-page investor teaser                       → outputs/series-a/one-pager/teaser.md
  faq         investor FAQ (objection handling)              → outputs/series-a/faq.md
  board       board pack + two-scenario one-pager            → outputs/series-a/board/
  dataroom    diligence index                                → outputs/series-a/data-room/INDEX.md
  team        leadership + advisor bios                       → outputs/series-a/team/bios.md
  termsheet   term-sheet skeleton                            → outputs/series-a/term-sheet/
  all         regenerate everything (each builder in order)
  validate    reconcile every output to the ledger; logo export gate (--export for an external send)
  facts       print the loaded ledger feed (debug)
"""
from __future__ import annotations

import sys


def cmd_facts():
    from . import bridge
    f = bridge.load()
    print(f"  ledger feed: {bridge.generated()} · entity: {bridge.entity()}")
    for k in ("raise_amount_usd", "post_money_usd", "dilution_pct", "m24_base_arr_usd",
              "ntm_arr_usd", "win_rate", "ltv_cac"):
        if bridge.has(k):
            print(f"    {k:22} {bridge.fig(k):>14}  [{bridge.confidence(k)}]")
    for w in bridge.warnings():
        print(f"  ⚠ {w}")
    return 0


def cmd_deck():
    from . import deck
    return deck.generate()


def cmd_exec():
    from . import docs
    return docs.run("exec_summary")


def cmd_teaser():
    from . import docs
    return docs.run("teaser")


def cmd_faq():
    from . import docs
    return docs.run("faq")


def cmd_board():
    from . import docs
    return docs.run("board")


def cmd_dataroom():
    from . import docs
    return docs.run("dataroom")


def cmd_team():
    from . import docs
    return docs.run("team")


def cmd_termsheet():
    from . import docs
    return docs.run("termsheet")


def cmd_all():
    from . import deck, docs
    rc = 0
    for fn in (docs.exec_summary, docs.teaser, docs.faq, docs.board, docs.dataroom,
               docs.team, docs.termsheet):
        rc |= docs.emit(fn)
    rc |= deck.generate()
    print("\n  All Series A assets regenerated. Next: /pitch-validate")
    return rc


def cmd_validate(rest):
    from . import validate
    return validate.run(export="--export" in rest)


_COMMANDS = {
    "deck": lambda rest: cmd_deck(),
    "exec": lambda rest: cmd_exec(),
    "teaser": lambda rest: cmd_teaser(),
    "faq": lambda rest: cmd_faq(),
    "board": lambda rest: cmd_board(),
    "dataroom": lambda rest: cmd_dataroom(),
    "team": lambda rest: cmd_team(),
    "termsheet": lambda rest: cmd_termsheet(),
    "all": lambda rest: cmd_all(),
    "validate": lambda rest: cmd_validate(rest),
    "facts": lambda rest: cmd_facts(),
}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in _COMMANDS:
        print(__doc__)
        return 0 if not argv else 2
    return _COMMANDS[argv[0]](argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
