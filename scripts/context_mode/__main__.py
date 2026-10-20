"""context_mode: bootstrap, check and launch the Context Mode opt-in (feature 004-context-mode-36, FR-017 ... FR-023).

Repo-only tooling, never shipped in the wheel, and per session (R2 = C): nothing here changes the project's
settings or dkify core's rendered surfaces. Run it with::

    DK=<dkify checkout>
    uv run --project $DK python $DK/scripts/context_mode bootstrap   # once per machine and node ABI; the only network step
    uv run --project $DK python $DK/scripts/context_mode check       # no network, no install
    uv run --project $DK python $DK/scripts/context_mode run [--arm on|off] [--lanes <pilot/lanes.json>] \\
        [--no-capture] -- <claude args>
    uv run --project $DK python $DK/scripts/context_mode replay --tasks <dk-os pilot/replay-tasks.json> \\
        --repo <dk-os checkout> --root <replay root> --out <dir> [--max-runs N] [--wall-s 3600] \\
        [--expect-workspace <uuid> --expect-api-base <url>]    # contracts/replay.md

`run` exports DKIFY_VERSION=<major.minor of this dkify> into Claude's environment, so the session's `dkify` is this line.

Producer version (dkify-ops T067): `dk.run.v3` carries no dkify version, so `dkify ops run-sync` stamps the
version of the dkify it dispatches with. When the records come from a dkify that is not the installed one
(this branch's checkout or a worktree venv), pass `--producer-version <semver>` to `run-sync`, set to the
version of the dkify that ran `dkify usage export`:
`uv run --project <dkify checkout> python -c 'import dkify; print(dkify.__version__)'`.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dkify import emit, paths, proc  # noqa: E402

from context_mode import launch, replay, runtime  # noqa: E402


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="context_mode", description=__doc__.split("\n\n")[0])
    parser.add_argument("--json", action="store_true", help="NDJSON output")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("bootstrap", help="install and verify the pinned runtime (the only network step)")
    sub.add_parser("check", help="verify the runtime without installing; exit 1 when it is missing or mismatched")
    run = sub.add_parser(
        "run",
        help="launch one Claude session, with or without Context Mode",
        description="Launch one Claude session. Put every Claude argument after `--`.",
    )
    run.add_argument("--arm", choices=("on", "off"), help="the arm; without it --lanes decides by flip.on_from")
    run.add_argument("--lanes", type=Path, metavar="PATH", help="a pilot/lanes.json whose flip.on_from picks the arm by today's date")
    run.add_argument("--no-capture", action="store_true", help="do not run `dkify usage capture` after Claude exits")
    run.add_argument("claude_args", nargs=argparse.REMAINDER, metavar="-- CLAUDE_ARGS", help="passed to claude unchanged")
    rp = sub.add_parser(
        "replay",
        help="replay dk-os tasks with and without Context Mode under forced compaction, one run at a time",
        description="Replay each task of a dk.pilot.replay-tasks.v1 file once per arm (off, on) from its base_sha, "
        "one agent process at a time, then write <out>/matrix.json and <out>/records.ndjson. "
        + replay.NOTE,
    )
    rp.add_argument("--tasks", type=Path, required=True, metavar="PATH",
                    help="dk-os's dk.pilot.replay-tasks.v1 file: the only source of cases")
    rp.add_argument("--repo", type=Path, required=True, metavar="PATH",
                    help="the dk-os checkout each run's detached worktree is added from (its own working tree is not touched)")
    rp.add_argument("--root", type=Path, required=True, metavar="DIR",
                    help="where each run's worktree and state directory go; both are removed after the run")
    rp.add_argument("--out", type=Path, required=True, metavar="DIR",
                    help="a fresh directory for matrix.json and records.ndjson (never the checkout's .dk/runs/)")
    rp.add_argument("--max-runs", type=int, metavar="N",
                    help="stop after N agent runs (default: 2 x tasks; no retries)")
    rp.add_argument("--wall-s", type=float, default=3600.0, metavar="SECONDS",
                    help="one run's wall limit; past it the run's whole process group is killed and its row says "
                    "timeout (default: 3600)")
    rp.add_argument("--expect-workspace", metavar="UUID",
                    help="when the checkout is connected to DK-OS: the workspace `dkify --json ops status` must "
                    "report, else the replay refuses to start")
    rp.add_argument("--expect-api-base", metavar="URL",
                    help="when the checkout is connected to DK-OS: the API base it must report, else the replay "
                    "refuses to start")
    rp.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="NDJSON output")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "replay":
        emit.configure(json_mode=args.json, project=None)  # a replay's events belong to no project's log
        return replay.main(args)
    project = paths.find_project()
    emit.configure(json_mode=args.json, project=project)
    if args.command == "bootstrap":
        try:
            return runtime.bootstrap()
        except proc.Signalled as exc:  # its step's group is ended and the generation removed
            return exc.status
    if args.command == "check":
        problems = runtime.check()
        for problem in problems:
            emit.warn(problem)
        if not problems:
            emit.say("context-mode runtime ready")
        return 1 if problems else 0
    if project is None:
        emit.warn("not inside a dkify project (no .dk/config.toml found)")
        return 2
    rest = args.claude_args[1:] if args.claude_args[:1] == ["--"] else args.claude_args
    return launch.launch(project, rest, arm=args.arm, lanes=args.lanes, no_capture=args.no_capture)


if __name__ == "__main__":
    sys.exit(main())
