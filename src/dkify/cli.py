"""dkify command line. Stdlib argparse; each command's module is imported only when run,
so `dkify --version` and the hooks stay fast."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dkify import __version__, build_sha, emit, paths


# ----------------------------------------------------------------------------- commands


def cmd_setup(args: argparse.Namespace) -> int:
    from dkify import scaffold

    return scaffold.setup(sync_all=args.sync_all, strict=getattr(args, "strict", False))


def cmd_clean(args: argparse.Namespace) -> int:
    from dkify import scaffold

    home = paths.dk_home()
    names = scaffold.purge_legacy(home, dry_run=args.dry_run)
    verb = "would remove" if args.dry_run else "removed"
    emit.result({"home": str(home), "dry_run": args.dry_run, "paths": names},
                f"{verb} {len(names)} dkify 3.0 leftover(s) from {home}" if names else f"no dkify 3.0 leftovers in {home}")
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    from dkify import scaffold

    agents = [a.strip() for a in args.agents.split(",")] if args.agents else None
    return scaffold.init(Path(args.path), agents, force=args.force, ci=args.ci, docs=args.docs)


def cmd_sync(args: argparse.Namespace) -> int:
    from dkify import emit, scaffold

    if args.all:
        return scaffold.sync_registered()
    project = paths.require_project()
    code = scaffold.sync(project, check=args.check, force=args.force)
    drift = scaffold.source_drift(project)  # a dir: source changed; sync renders the pinned content by design
    if drift:
        for line in drift:
            emit.event("sync.source_drift", line)
        if args.check:
            return 1
    if code == 0 and not args.check:  # a project the registry dropped, or never had, comes back
        scaffold.register(project, quiet=True)
    return code


def cmd_config(args: argparse.Namespace) -> int:
    from dkify import config

    project = paths.find_project()
    try:
        if args.action in (None, "show"):
            cfg, origin = config.load(project)
            if emit.JSON:
                emit.result({"config": cfg, "origin": origin})
            else:
                width = max(map(len, origin), default=0)
                for key in sorted(origin):
                    emit.say(f"{key:<{width}}  {config.get(cfg, key)!r:<32}  [{origin[key]}]")
                for problem in config.unknown_keys(project):
                    emit.warn(f"unknown key {problem}")
                for problem in config.wrong_values(project):
                    emit.warn(problem)
            return 0
        if args.action == "get":
            cfg, origin = config.load(project)
            if bad := config.wrong_values(project, args.key):  # a script or skill reading it must not act on it
                raise config.ConfigError("; ".join(bad))
            value = config.get(cfg, args.key)
            import json as _json

            human = value if isinstance(value, str) else _json.dumps(value)
            emit.result({"key": args.key, "value": value, "layer": origin.get(args.key)}, human)
            return 0 if value is not None else 1
        if args.action == "explain":
            docs = config.explanations()
            text = docs.get(args.key) or docs.get(args.key.rsplit(".", 1)[0])
            keys = [] if text else config.explain(args.key)[1]
            if keys:  # a table with no comment of its own: one line per documented key, not one long line
                emit.result(
                    {"key": args.key, "doc": None, "keys": [{"key": name, "doc": doc} for name, doc in keys]},
                    "\n".join(f"{name}: {doc}" for name, doc in keys),
                )
                return 0
            emit.result({"key": args.key, "doc": text}, text or f"no documentation for {args.key}")
            return 0 if text else 1
        target = paths.dk_home() / "config.toml" if args.machine else None
        if target is None:
            if project is None:
                emit.event("error", "not inside a dkify project; use --machine for the machine layer", log=False)
                return 2
            target = project / ".dk" / ("config.local.toml" if args.local else "config.toml")
        value = None if args.action == "unset" else config.parse_value(args.value)
        config.set_value(target, args.key, value)
        emit.event("config.set", f"{args.key} = {value!r} in {target}", key=args.key, value=value, file=str(target))
        return 0
    except config.ConfigError as exc:
        emit.event("error", str(exc), log=False)
        return 2


def cmd_doctor(args: argparse.Namespace) -> int:
    from dkify import doctor

    if args.self_check:
        return doctor.run_self()
    return doctor.run(paths.find_project())


def cmd_feature(args: argparse.Namespace) -> int:
    from dkify import features, intent

    if getattr(args, "brief", None) and args.action != "new":
        emit.event("error", f"--brief belongs to `feature new`, not `feature {args.action}`; nothing was changed", log=False)
        return 2
    project = paths.require_project()
    try:
        if args.action == "new":
            info = features.create(project, args.name, branch=not args.no_branch,
                                   brief=Path(args.brief) if args.brief else None)
        elif args.action == "use":
            name = features.resolve(project, args.name).name
            features.set_active(project, name)
            info = {"feature": name, "active": True}
            emit.event("feature.use", f"active feature: {name}", feature=name)
        elif args.action == "rename":
            info = features.rename(project, args.name, args.new)
            emit.say(info.get("note") or f"feature {info['old']} was already moved to {info['feature']} here; carried {info['carried']} task record(s)")
            if any(info.get("matches", {}).values()):
                emit.say("left as they are; change or keep each one by hand:\n" + "\n".join(f"  {g}\n" + "\n".join(f"    {h['path']}:{h['line']}: {h['text']}" for h in hs) for g, hs in info["matches"].items() if hs))
            if info.get("commands"):
                emit.say((f"branch {info['branch']} is unchanged (a pull request's head ref cannot be renamed). " if info["branch"] else "") + "Next:\n" + "\n".join(f"  {c}" for c in info["commands"]))
        else:
            info = {"feature": features.active(project), "features": features.all_features(project)}
            emit.say(f"active: {info['feature'] or '(none)'}   all: {', '.join(info['features']) or '(none)'}")
    except intent.IntentError as exc:  # the contract: a --brief that cannot be read exits 2, a refusal exits 1
        emit.event("error", str(exc), log=False)
        return 2
    except (features.FeatureError, FileExistsError) as exc:
        emit.event("error", str(exc), log=False)
        return 1
    emit.result(info)
    return 0


def cmd_onboard(args: argparse.Namespace) -> int:
    from dkify import onboard

    return onboard.run(args)


def cmd_api(args: argparse.Namespace) -> int:
    """`dkify api connect|status|clear`: where the credential is, never what it is."""
    from dkify import api

    if args.api_action == "connect":
        url = args.url.strip().rstrip("/")
        key = args.key or os.environ.get(api.KEY_ENV)
        if not key:
            emit.event("error", f"no API key: pass --key, or set {api.KEY_ENV} (it is stored 0600 in "
                                f"{api.config_path()})", log=False)
            return 2
        host = url.split("://", 1)[-1].split("/", 1)[0]
        if not url.startswith(("http://", "https://")) or not host:
            emit.event("error", f"--url must be an absolute http(s) URL, not {url!r}", log=False)
            return 2
        org = args.org or os.environ.get(api.ORG_ENV)
        try:
            path = api.save_config(url, key, org)
        except api.ApiConfigError as exc:
            emit.event("error", str(exc), log=False)
            return 2
        emit.result({"url": url, "org": org, "path": str(path), "mode": "0600"},
                    f"stored the URL and the API key for {url} in {path} (0600)" +
                    (f", org {org}" if org else " (no org: pass --org for org API calls)"))
        return 0
    if args.api_action == "clear":
        try:
            removed = api.clear_config()
        except api.ApiConfigError as exc:
            emit.event("error", str(exc), log=False)
            return 2
        path = api.config_path()
        note = f"; {api.URL_ENV}/{api.KEY_ENV} in the environment still apply" \
            if os.environ.get(api.URL_ENV) or os.environ.get(api.KEY_ENV) else ""
        emit.result({"path": str(path), "removed": removed},
                    (f"removed {path}" if removed else f"nothing stored at {path}") + note)
        return 0
    try:  # status
        stored = api.load_config()
    except api.ApiConfigError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    path = api.config_path()
    url = os.environ.get(api.URL_ENV) or stored.get("url")
    key = os.environ.get(api.KEY_ENV) or stored.get("key")
    url_source = "environment" if os.environ.get(api.URL_ENV) else ("file" if stored.get("url") else None)
    key_source = "environment" if os.environ.get(api.KEY_ENV) else ("file" if stored.get("key") else None)
    org = os.environ.get(api.ORG_ENV) or stored.get("org")
    org_source = "environment" if os.environ.get(api.ORG_ENV) else ("file" if stored.get("org") else None)
    mode = oct(path.stat().st_mode & 0o777) if path.exists() else None
    payload = {"url": url, "url_source": url_source, "key": "set" if key else "unset", "key_source": key_source,
               "org": org, "org_source": org_source, "config": str(path), "config_mode": mode}
    lines = [f"url: {url or '(none)'}" + (f"  [{url_source}]" if url_source else ""),
             f"key: {'set' if key else '(none)'}" + (f"  [{key_source}]" if key_source else ""),
             f"org: {org or '(none)'}" + (f"  [{org_source}]" if org_source else ""),
             f"config: {path}" + ("" if mode is None else f"  ({mode})")]
    if mode not in (None, "0o600"):
        emit.warn(f"{path} is {mode}, not 0600: `dkify api connect` rewrites it privately")
    emit.result(payload, "\n".join(lines))
    return 0 if url and key else 1


def cmd_ci(args: argparse.Namespace) -> int:
    from dkify import checkset

    return checkset.run_checkset(args)


def cmd_path(args: argparse.Namespace) -> int:
    found = ("packaged", paths.PACKAGE_SHARE / args.rel) if args.packaged else paths.resolve(args.rel, paths.find_project())
    if not found or not found[1].is_file():
        emit.event("error", f"no layer provides {args.rel}", log=False)
        return 1
    emit.result({"rel": args.rel, "layer": found[0], "path": str(found[1])}, str(found[1]))
    return 0


def cmd_hook(args: argparse.Namespace) -> int:
    from dkify import hooks

    return hooks.run(args.name, args.agent)


def extension(name: str):
    """The `dkify.extensions` entry point `name` (dkify-ops registers `ops`), loaded, or None.
    Only the commands that need one call this, so `--version` and the hooks never pay for it."""
    from importlib.metadata import entry_points

    for ep in entry_points(group="dkify.extensions", name=name):
        return ep.load()
    return None


# ----------------------------------------------------------------------------- parser

# Each module exposes register(subparsers) and keeps its heavy imports inside functions.
COMMAND_MODULES = (
    "upgrade",         # upgrade --check|--ref|--path: reinstall, or report the difference
    "intent",          # intent create|check|split|submit
    "factory",         # factory plan|status
    "tasks_cli",       # tasks, graph
    "stage",           # stage status|next|close
    "taskrun",         # task begin|verify|abandon
    "swarm",           # swarm prepare|merge|status
    "tags",            # tag check|list
    "constitution",    # constitution show|recommend|apply
    "app",             # app check (dkav3.app.v1, #792)
    "telemetry",       # telemetry check: a collector config against dk.telemetry.v1
    "registry",        # registry render: a tenant's row and declaration into infra/generated/tenants/
    "access",          # hardware-authenticated development session
    "secrets",         # secrets check|list|inventory|request|set|edit|rotate (intent 930)
    "release",         # release propose|status|record|rollback (deployment ledger)
    "report",          # report review|log|issue|prune, dashboard
    "watch",           # watch pr|ci|feature|session
    "land",            # land issues|pr: a feature's last step (feature 021)
    "nudge",           # nudge
    "harness",         # harness new|verify|add|update|eject|list
    "workflow",        # workflow plan|run (dk.app-workflow.v1)
    "plugin",          # plugin add|update|remove|list|exec
    "check",           # check (CI)
    "preflight",       # preflight: single-process intent check + sweep + board + graphs + check
    "connect",         # connect|disconnect|ops (dkify-ops)
    "feedback",        # feedback add|list|show|fix|wontfix|reopen (#552)
    "routine",         # routine begin|source|action|finding|finish|abandon|show|marker|triage (dk#719)
    "evals",           # eval check|run|show|compare|history|list (dk#724)
    "usage",           # usage capture|export|show (#615)
    "heal",            # heal <run_id> [--patch] [--apply] (FR-030)
    "health",          # health: report-only hygiene, six sections (intent 860)
    "ground",          # ground status, model init|render|show (#710, #711)
)
BUILTIN_COMMANDS = frozenset({
    "setup", "clean", "init", "sync", "config", "doctor", "feature", "ci", "onboard", "api", "path", "hook",
})
COMMAND_MODULES_BY_VERB: dict[str, str] = {
    "upgrade": "upgrade",
    "intent": "intent",
    "factory": "factory",
    "tasks": "tasks_cli",
    "graph": "tasks_cli",
    "stage": "stage",
    "task": "taskrun",
    "gates": "taskrun",
    "swarm": "swarm",
    "tag": "tags",
    "constitution": "constitution",
    "app": "app",
    "telemetry": "telemetry",
    "registry": "registry",
    "access": "access",
    "secrets": "secrets",
    "release": "release",
    "report": "report",
    "dashboard": "report",
    "watch": "watch",
    "land": "land",
    "nudge": "nudge",
    "harness": "harness",
    "workflow": "workflow",
    "plugin": "plugin",
    "check": "check",
    "preflight": "preflight",
    "connect": "connect",
    "disconnect": "connect",
    "ops": "connect",
    "feedback": "feedback",
    "routine": "routine",
    "eval": "evals",
    "usage": "usage",
    "heal": "heal",
    "health": "health",
    "ground": "ground",
    "model": "ground",
}
PASSTHROUGH = ("connect", "disconnect", "ops")  # argv goes to the dkify-ops extension untouched
# Python < 3.13 argparse cannot place an option between optional positionals (`config set --local key value`,
# `feedback add --command c words…` → "unrecognized arguments"); for these commands the options go first.
OPTIONS_FIRST = {"config": ({"--local", "--machine"}, set()), "feedback": ({"--all", "--yes"}, {"--command", "--sha"})}


class Parser(argparse.ArgumentParser):
    """Help, usage and errors go out through one explicit flush.

    argparse writes into the stream's buffer and catches the OSError itself, so a reader that left (`dkify … --help |
    head -1`) was found at interpreter exit instead — after `main`'s handler had gone. Flushing here puts EPIPE back
    inside the command, where `main` turns it into the same quiet SIGPIPE death every other command gets.
    """

    def _print_message(self, message: str, file=None) -> None:  # type: ignore[override]
        if not message:
            return
        stream = file or sys.stderr
        try:
            stream.write(message)
            stream.flush()  # argparse writes into the buffer and stops there, which is why EPIPE used to arrive late
        except BrokenPipeError:
            raise  # the reader left: `main` ends it as SIGPIPE here rather than at interpreter exit
        except (AttributeError, OSError):
            pass  # argparse's own contract for a stream it cannot write to (a full disk, a closed fd)

    def error(self, message: str) -> None:  # type: ignore[override]
        # dk#382: guide operators who ask for `dkify auth login` straight to `dkify api connect`.
        if "invalid choice: 'auth'" in message:
            message += "\nhint: API credentials are managed with `dkify api connect|status|clear`"
        super().error(message)


def build_parser(only: str | None = None) -> argparse.ArgumentParser:
    parser = Parser(prog="dkify", description="The agent does the work; dkify reports and verifies.")
    sha = build_sha()
    parser.add_argument("--version", action="version", version=f"dkify {__version__}" + (f" ({sha[:12]})" if sha else ""))
    parser.add_argument("--json", action="store_true", help="emit NDJSON events instead of human lines")
    sub = parser.add_subparsers(dest="command", metavar="<command>")

    p = sub.add_parser("setup", help="write the central share (~/.dk/share); install.sh runs this")
    p.add_argument("--sync-all", action="store_true", help="then re-sync every registered project")
    p.add_argument("--strict", action="store_true",
                   help="with --sync-all: exit 1 when a registered project refused to sync (default: warn and exit 0)")
    p.set_defaults(fn=cmd_setup)

    p = sub.add_parser("clean", help="delete dkify 3.0 leftovers from DKIFY_HOME (setup does this too)")
    p.add_argument("--legacy", action="store_true", required=True,
                   help="mesh-cache, mesh-queue, namespace.yaml*, services, sessions.jsonl, dkify-install.json, "
                        "upgrade.log, credentials.json; nothing else")
    p.add_argument("--dry-run", action="store_true", help="name what would go, delete nothing")
    p.set_defaults(fn=cmd_clean)

    p = sub.add_parser("init", help="make this repo a dkify project (<1s, offline, atomic)")
    p.add_argument("path", nargs="?", default=".")
    p.add_argument("--agents", help="comma list: claude,codex,agy,omp (default from config)")
    p.add_argument("--force", action="store_true", help="re-run on an existing project")
    p.add_argument("--ci", action="store_true",
                   help="also write .github/workflows/dk.yml (default: only when .github/ exists or ci = true)")
    p.add_argument("--docs", action="store_true",
                   help="also write .dk/docs/ with the dkify and mini-factory run instructions")
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("sync", help="re-resolve shared files and re-render agent surfaces")
    p.add_argument("--check", action="store_true", help="write nothing; exit 1 if anything would change or a hand-edited file would be kept")
    p.add_argument("--force", action="store_true", help="overwrite edited renders (backed up first)")
    p.add_argument("--all", action="store_true", help="every project registered on this machine")
    p.set_defaults(fn=cmd_sync)

    p = sub.add_parser("config", help="show, get, set, unset or explain config (layered)")
    p.add_argument("action", nargs="?", choices=["show", "get", "set", "unset", "explain"])
    p.add_argument("key", nargs="?")
    p.add_argument("value", nargs="?")
    where = p.add_mutually_exclusive_group()
    where.add_argument("--machine", action="store_true", help="edit ~/.dk/config.toml")
    where.add_argument("--local", action="store_true", help="edit .dk/config.local.toml (gitignored)")
    p.set_defaults(fn=cmd_config)

    p = sub.add_parser("doctor", help="environment, budgets and drift, each finding with its fix")
    p.add_argument("--self", dest="self_check", action="store_true",
                   help="print dkify's own capability ledger (capabilities.toml; source checkouts only)")
    p.set_defaults(fn=cmd_doctor)

    p = sub.add_parser("feature", help="new: create .dk/specs/NNN-name/ (+ branch); use: set the active feature; rename: renumber/rename one; show")
    p.add_argument("action", choices=["new", "use", "rename", "show"])
    p.add_argument("name", nargs="?", help="short name for `new`; feature name/number for `use` and `rename`")
    p.add_argument("new", nargs="?", help="`rename` only: NNN-slug, or a slug that keeps the number")
    p.add_argument("--no-branch", action="store_true",
                   help="stay on the current branch (automatic when the repo has no git)")
    p.add_argument("--brief", metavar="PATH",
                   help="an intent to plan: it must pass `dkify intent check` before anything is written")
    p.set_defaults(fn=cmd_feature)

    p = sub.add_parser("ci", help="checkset: the hash of the inputs of a gate run (the verdict's `checkset`); "
                                  "queue: the merge queue's wait, group size, rebuilds and proof timing from its runs; "
                                  "review: the daily CI/CD report with deltas and at most five recommendations; "
                                  "ladder: every change's tier, validated days and baseline")
    p.add_argument("action", choices=["checkset", "queue", "review", "ladder"],
                   help="checkset (the digest); queue (`--since 7d`: the merge queue's metrics with the run ids used); "
                        "review (`--since 24h`: the metrics table, deltas, ladder and recommendations); "
                        "ladder (list; `graduate <id>` with the person's label; `revert <id> --because <why>`)")
    p.add_argument("target", nargs="*", help="ladder: `graduate <id>` or `revert <id>`")
    p.add_argument("--because", metavar="WHY", help="ladder revert: why the change goes down a tier (recorded in its history)")
    p.add_argument("--since", metavar="WINDOW",
                   help="how far back to read, as hours or days — `24h`, `7d` (default: 7d for queue, 24h for review)")
    p.add_argument("--now", metavar="ISO",
                   help="the end of the window (ISO-8601, UTC); the clock when absent — for replays and tests")
    p.add_argument("--write", action="store_true",
                   help="review: write <reports>/YYYY-MM-DD.md and the plan's capacity block ([ci-review] reports, plan)")
    p.add_argument("--issues", action="store_true",
                   help="review: file each recommendation as one `ci-eval` issue, keyed by a body marker (create or update)")
    p.set_defaults(fn=cmd_ci)

    p = sub.add_parser("onboard", help="register this repository with the DK API and print the delivery profile it "
                                       "declares (dkify app check runs first, offline)")
    p.add_argument("--repo", metavar="OWNER/NAME", help="the repository (default: this checkout's `origin`)")
    p.add_argument("--installation-id", type=int, metavar="N",
                   help="the GitHub App installation id for that repository")
    p.add_argument("--url", metavar="URL",
                   help="the API base URL for this run (default: DK_API_URL, else the stored credential)")
    p.set_defaults(fn=cmd_onboard)

    p = sub.add_parser("api", help="the DK API credential: connect (store base URL + key, 0600), status, clear")
    api_actions = p.add_subparsers(dest="api_action", metavar="<action>", required=True)
    c = api_actions.add_parser("connect", help="store the base URL and an org API key outside the repo (~/.config/dkify)")
    c.add_argument("--url", required=True, metavar="URL", help="the API base URL, e.g. https://api.example.com")
    c.add_argument("--key", metavar="KEY",
                   help="the org API key (default: DK_API_KEY, so the key stays out of the shell history)")
    c.add_argument("--org", metavar="ORG",
                   help="the org id every request names (default: DK_API_ORG); sent as x-dk-org")
    c.set_defaults(fn=cmd_api)
    api_actions.add_parser("status", help="which URL and key dkify would use, and where each came from").set_defaults(fn=cmd_api)
    api_actions.add_parser("clear", help="remove the stored credential (the environment is not touched)").set_defaults(fn=cmd_api)

    p = sub.add_parser("path", help="print the resolved path of a shared file (override > machine > central > packaged)")
    p.add_argument("rel", help="e.g. templates/spec.md")
    p.add_argument("--packaged", action="store_true", help="only the copy this dkify ships (what CI trusts)")
    p.set_defaults(fn=cmd_path)

    if only is None:
        modules = COMMAND_MODULES
    elif only in BUILTIN_COMMANDS:
        modules = ()
    elif only in COMMAND_MODULES_BY_VERB:
        modules = (COMMAND_MODULES_BY_VERB[only],)
    else:
        modules = COMMAND_MODULES

    for module in modules:
        try:
            __import__(f"dkify.{module}", fromlist=["register"]).register(sub)
        except ImportError:
            continue  # module not built yet

    p = sub.add_parser("hook", help="agent hook entry point (reads the hook payload on stdin)")
    p.add_argument("name", choices=["plan-gate", "tag-gate", "brief", "stop", "session-end", "prompt"])
    p.add_argument("--agent", choices=["claude", "codex", "agy", "omp"], help="the calling agent, so messages use its syntax")
    p.set_defaults(fn=cmd_hook)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run one command. When the reader of stdout or stderr has left (`dkify … | head -1`) it ends as `cat`
    and `git` end: nothing more is said, nothing is recorded, and the process dies of SIGPIPE (141 in a shell)."""
    try:
        try:
            return _run(sys.argv[1:] if argv is None else argv)
        finally:
            try:
                sys.stdout.flush()  # a reader that left is found here, not at interpreter exit (status 120)
            except BrokenPipeError:
                raise
            except (AttributeError, OSError, ValueError):
                pass  # no stdout, or another write error (a full disk): Python's own exit reports that, as before
    except BrokenPipeError:
        if not emit.reader_left():
            raise
        import os
        import signal

        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
        os.kill(os.getpid(), signal.SIGPIPE)
        os._exit(128 + signal.SIGPIPE)  # only when SIGPIPE is blocked: the same status, and no exit flush to fail again


def _run(argv: list[str]) -> int:
    if argv in (["--version"], ["-V"]):  # fast path: no command module is imported
        sha = build_sha()
        print(f"dkify {__version__}" + (f" ({sha[:12]})" if sha else ""))
        return 0
    if argv[:1] == ["hook"] and len(argv) in (2, 4):  # fast path: hooks run on every edit
        from dkify import hooks

        agent = argv[3] if len(argv) == 4 and argv[2] == "--agent" else None
        ok = argv[1] in hooks.HANDLERS and (len(argv) == 2 or agent is not None)
        if not ok:  # an unknown hook (a newer render, an older dkify) fails without blocking: 1, never 2
            print(f"dkify {__version__}: no hook {argv[1]!r} (or a bad --agent); `dkify sync` renders this version's", file=sys.stderr)
        return hooks.run(argv[1], agent) if ok else 1
    # --json is accepted anywhere on the line; subcommands that also declare it would
    # otherwise reset the global flag through argparse's subparser defaults.
    cut = argv.index("--") if "--" in argv else len(argv)  # what follows `--` is the plugin's, as written
    json_mode = "--json" in argv[:cut]
    argv = [a for a in argv[:cut] if a != "--json"] + argv[cut:]
    if argv[:1] and argv[0] in OPTIONS_FIRST:
        flags, valued = OPTIONS_FIRST[argv[0]]
        opts, words, rest = [], [], iter(argv[1:])
        for a in rest:
            (opts if a in flags or a.split("=", 1)[0] in valued else words).append(a)
            opts += [v for v in [next(rest, None)] if v is not None] if a in valued else []
        argv = [argv[0], *opts, *words]
    only = argv[0] if argv and not argv[0].startswith("-") else None
    parser = build_parser(only=only)
    if argv and argv[0] in PASSTHROUGH:  # everything after the command belongs to the extension
        args = parser.parse_args(argv[:1])
        args.rest = argv[1:]
    else:
        args = parser.parse_args(argv)
    args.json = json_mode
    if args.command == "feature" and args.action in ("new", "use", "rename") and not args.name:
        parser.error(f"feature {args.action} needs a name")
    if args.command == "feature" and args.action == "rename" and not args.new:
        parser.error("feature rename needs the new name")
    if args.command == "config" and args.action in ("get", "explain", "unset") and not args.key:
        parser.error(f"config {args.action} needs a key")
    if args.command == "config" and args.action == "set" and (not args.key or args.value is None):
        parser.error("config set needs a key and a value")
    emit.configure(json_mode=args.json, project=None if args.command == "upgrade" else paths.find_project())
    if not getattr(args, "fn", None):
        parser.print_help()
        return 0
    try:
        return args.fn(args) or 0
    except KeyboardInterrupt as exc:  # Ctrl-C; or SIGINT/SIGTERM/SIGHUP while a child ran (dkify.proc ended its group)
        emit.warn(f"interrupted by {getattr(exc, 'name', 'SIGINT')}")
        return getattr(exc, "status", 130)
    except Exception as exc:  # a dkify bug: say so, keep the traceback, and record it (#552)
        from dkify import config

        if isinstance(exc, config.ConfigError):  # the person's file or value, not a dkify bug: named, and no record
            emit.event("error", str(exc), log=False)
            return 2
        import traceback

        from dkify import feedback

        if isinstance(exc, BrokenPipeError) and emit.reader_left():
            raise  # nobody is reading: main() ends quietly, and this is no bug
        command = " ".join(a for a in (args.command, getattr(args, "action", None)) if isinstance(a, str))
        fp = feedback.record("exception", command, exc=exc, project=paths.find_project())
        traceback.print_exc()
        print(f"dkify: this is a bug in dkify, not in your project"
              + (f"; recorded as {fp} (`dkify feedback show {fp}`)" if fp else ""), file=sys.stderr)
        return 70


if __name__ == "__main__":
    sys.exit(main())
