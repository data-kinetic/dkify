"""Delegate development access to an installed operator extension."""


def run(args):
    from dkify import cli, emit

    handler = cli.extension("access")
    if handler is None:
        emit.warn("Install the operator access extension to manage development sessions.")
        return 2
    return handler(args)


def register(sub):
    parser = sub.add_parser("access", help="manage a development session through the access extension")
    parser.add_argument("action", choices=["status", "connect", "disconnect", "peers"])
    parser.add_argument("target", nargs="?")
    parser.set_defaults(fn=run)
