"""run_usage: capture per-attempt token usage from Claude Code transcripts into ``task.usage`` events.

Repo-only tooling, never shipped in the wheel. Run it from a dkify project with::

    uv run --project <dkify checkout> python <dkify checkout>/scripts/run_usage capture|show ...

It is a stopgap until capture moves into core (issue filed in T015).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dkify import emit, paths  # noqa: E402

from run_usage import capture  # noqa: E402


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="run_usage", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    cap = sub.add_parser("capture", help="append one task.usage record per attempt that has none")
    cap.add_argument("--since", help="only attempts at or after this time (YYYY-MM-DD is UTC midnight, or RFC 3339)")
    cap.add_argument("--feature", help="only attempts of this feature")
    cap.add_argument("--session", help="only attempts of this agent session id")
    cap.add_argument("--recompute", action="store_true",
                     help="append a new revision for every attempt in scope, keeping the earlier ones")
    cap.add_argument("--json", action="store_true", help="NDJSON output, the last line is the result")

    show = sub.add_parser("show", help="print the latest task.usage record per run")
    show.add_argument("--run", help="only this run_id (exit 1 when it has no record)")
    show.add_argument("--json", action="store_true", help="print the records as JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    project = paths.find_project()
    emit.configure(json_mode=args.json, project=project)
    if project is None:
        emit.warn("not inside a dkify project (no .dk/config.toml found)")
        return 2
    if args.command == "capture":
        return capture.capture(project, since=args.since, feature=args.feature,
                               session=args.session, recompute=args.recompute)
    return capture.show(project, run=args.run)


if __name__ == "__main__":
    sys.exit(main())
