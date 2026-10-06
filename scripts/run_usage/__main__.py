"""run_usage: capture per-attempt token usage from Claude Code transcripts into ``task.usage`` events, and export them as ``dk.run.v3`` lines.

Repo-only tooling, never shipped in the wheel. Run it from a dkify project with::

    uv run --project <dkify checkout> python <dkify checkout>/scripts/run_usage capture|export|show ...

``export`` is the hand-off to dkify-ops run-sync (``contracts/run-usage-export.md``): record lines
only on stdout (or ``--out``), every diagnostic on stderr.

It is a stopgap until capture moves into core: data-kinetic/dkify#615 (after dkify#546 frees the
core line budget). That PR deletes this directory.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dkify import emit, paths  # noqa: E402

from run_usage import capture  # noqa: E402
from run_usage import project as run_v3  # noqa: E402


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

    exp = sub.add_parser("export", help="print one dk.run.v3 line per attempt and task.usage revision (NDJSON)",
                         description="Project each attempt and each of its task.usage revisions to a validated "
                                     "dk.run.v3 document: record lines only on stdout (or --out), diagnostics and "
                                     "the summary on stderr. Exit 1 when an attempt is withheld (invalid or "
                                     "cohort-unknown), 2 on a usage or precondition error.")
    exp.add_argument("--since", help="only attempts at or after this time (YYYY-MM-DD is UTC midnight, or RFC 3339)")
    exp.add_argument("--feature", help="only attempts of this feature")
    exp.add_argument("--out", metavar="FILE",
                     help="write the lines to FILE instead of stdout (a temp file beside it, then renamed over it)")

    show = sub.add_parser("show", help="print the latest task.usage record per run")
    show.add_argument("--run", help="only this run_id (exit 1 when it has no record)")
    show.add_argument("--json", action="store_true", help="print the records as JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    project = paths.find_project()
    if args.command == "export":
        # stdout carries record lines only and export writes nothing under .dk/, so not one line of it
        # goes through emit (which prints to stdout and appends to events.jsonl).
        if project is None:
            print("export: not inside a dkify project (no .dk/config.toml found)", file=sys.stderr)
            return 2
        return run_v3.export(project, since=args.since, feature=args.feature,
                             out=Path(args.out) if args.out else None)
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
