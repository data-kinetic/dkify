"""`dkify connect | disconnect | ops …`: the DK-OS connector is dkify-ops (plan §5), never core.

Core finds it through the `dkify.extensions` entry point named `ops` (loaded by
`cli.extension`, only when one of these commands runs) and hands it the command line:
`main(["connect", *args])`. Without it, these commands say how to install it and exit 2.
"""

from __future__ import annotations

import argparse

from dkify import emit

INSTALL = ("dkify-ops is not installed (it is not published yet). Install it with:\n"
           "  uv tool install dkify-ops\n"
           "or, into the environment of a uv-installed dkify:\n"
           "  uv tool install --reinstall dkify --with dkify-ops\n"
           "then run `dkify connect` again.")
COMMANDS = {
    "connect": "connect this repo to DK-OS (auth, enrolment, run sync) through dkify-ops",
    "disconnect": "stop syncing this repo to DK-OS (dkify-ops)",
    "ops": "run a dkify-ops command (sync, mesh, fleet, …)",
}


def run(args: argparse.Namespace) -> int:
    from dkify import cli

    try:
        main = cli.extension("ops")
    except Exception as exc:  # installed but broken: say so, never a traceback
        emit.event("error", f"dkify-ops is installed but failed to load: {type(exc).__name__}: {exc}", log=False)
        return 2
    if main is None:
        emit.event("error", INSTALL, log=False, install="uv tool install dkify-ops")
        return 2
    return int(main([args.command, *(["--json"] if emit.JSON else []), *args.rest]) or 0)


def register(sub: argparse._SubParsersAction) -> None:
    for name, text in COMMANDS.items():
        sub.add_parser(name, help=text, description=text + ". Everything after it goes to dkify-ops.",
                       add_help=False).set_defaults(fn=run, rest=[])
