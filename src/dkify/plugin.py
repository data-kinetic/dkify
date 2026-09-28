"""`dkify plugin add|update|remove|list|exec`: marketplace plugins (external integrations).

A plugin is a marketplace entry with `plugin.yaml` and `skills/<verb>/SKILL.md`; each skill
renders to every configured agent as `<name>-<verb>`, owner `plugin:<name>`, pinned in
`.dk/dkify.lock`. Install is all-or-nothing with the lock written last (see install.py).
"""

from __future__ import annotations

import argparse

from dkify import emit, paths


def _project():
    project = paths.find_project()
    if project is None:
        emit.event("error", "not inside a dkify project (no .dk/config.toml); run `dkify init`", log=False)
    return project


def cmd_plugin(args: argparse.Namespace) -> int:
    from dkify import install, lock

    project = _project()
    if project is None:
        return 2
    action = args.plugin_action
    if action == "add":
        return install.add(project, "plugin", args.name, source=args.source)
    if action == "update":
        return install.update(project, "plugin", args.names, force=args.force)
    if action == "remove":
        return install.remove(project, "plugin", args.name, force=args.force)
    if action == "exec":
        rest = args.args[1:] if args.args[:1] == ["--"] else args.args
        return install.plugin_exec(project, args.name, rest)
    try:
        rows = install.list_rows(project, "plugin")
    except lock.LockError as exc:
        emit.event("error", str(exc), log=False)
        return 1
    human = "\n".join(f"{r['name']:<20} {r['version']:<12} {r['sha'][:12]}  {r['state']:<18} {r['source']}"
                      for r in rows) or "no plugins installed"
    emit.result({"schema": "dk.plugin.list.v1", "plugins": rows}, human)
    return 1 if any(r["state"] != "ok" for r in rows) else 0


def register(sub) -> None:
    p = sub.add_parser("plugin", help="install and run marketplace plugins (external integrations)")
    p.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="emit NDJSON")
    ps = p.add_subparsers(dest="plugin_action", metavar="<action>", required=True)
    a = ps.add_parser("add", help="resolve, pin and render a plugin (all-or-nothing; lock written last)")
    a.add_argument("name", help="<name> or <name>@<version>")
    a.add_argument("--source", help="choose the source when the name is in more than one")
    u = ps.add_parser("update", help="move plugins to the index's current (or @<version>) release")
    u.add_argument("names", nargs="*", help="<name>[@<version>]; default: every installed plugin")
    u.add_argument("--force", action="store_true", help="replace edited renders (backed up first)")
    r = ps.add_parser("remove", help="remove a plugin's renders and lock row (keeps your .dk/plugins/<name>/)")
    r.add_argument("name")
    r.add_argument("--force", action="store_true", help="remove even if a render was edited (backed up first)")
    ps.add_parser("list", help="installed plugins: version, source, sha, state (offline)")
    e = ps.add_parser("exec", help="run a plugin's runtime entry in its own environment (uv)")
    e.add_argument("name")
    e.add_argument("args", nargs=argparse.REMAINDER, help="arguments after --, passed to the entry")
    for sp in (a, u, r, e):
        sp.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="emit NDJSON")
    p.set_defaults(fn=cmd_plugin)
