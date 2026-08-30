"""`cf` / `python -m cf` dispatcher.

Usage: cf <command> [args]
  link        launch the local Plaid Link server
  sync        pull balances + transactions
  reconcile   match deposits to expected financing inflows
  validate    check finance figures vs bank actuals
  close       [YYYY-MM] month-end close
  spend       [YYYY-MM] spend report
  runway      [--months N] cash & runway forecast

Each subcommand is also runnable directly, e.g. `python -m cf.sync`.
"""
from __future__ import annotations

import sys

_COMMANDS = {"link", "unlink", "sync", "ingest", "reconcile", "validate", "close", "spend", "runway"}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in _COMMANDS:
        print(__doc__)
        return 0 if not argv else 2
    cmd, rest = argv[0], argv[1:]

    if cmd == "link":
        from . import link_server
        return link_server.main()
    if cmd == "unlink":
        from . import unlink
        return unlink.main(rest)
    if cmd == "ingest":
        from . import ingest
        return ingest.main(rest)
    if cmd == "sync":
        from . import sync
        return sync.main()
    if cmd == "reconcile":
        from . import reconcile
        return reconcile.main()
    if cmd == "validate":
        from . import validate
        return validate.main()
    if cmd == "close":
        from . import close
        return close.main(rest)
    if cmd == "spend":
        from . import spend
        return spend.main(rest)
    if cmd == "runway":
        from . import runway
        return runway.main(rest)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
