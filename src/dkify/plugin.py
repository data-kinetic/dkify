"""`dkify plugin new|add|update|remove|list|exec`: marketplace plugins (external integrations).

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
        emit.event("error", paths.no_project(), log=False)
    return project


def skeleton(name: str, verbs: list[str], connector: bool) -> dict[str, str]:
    """A plugin that passes `validate.load_plugin` as written (#555; dk-harnesses K2)."""
    env, pkg = name.upper().replace("-", "_") + "_API_KEY", "dk_plugin_" + name.replace("-", "_")
    yaml = [f"schema: dk.plugin.v1", f"name: {name}", "version: 0.1.0", f"description: {name} integration",
            "requires:", '  dkify: ">=3.6,<4"', f"  env: [{env}]  # names only; values come from your secret store"]
    if connector:
        yaml += ["role: connector", "runtime:", "  path: runtime", f"  entry: dk-plugin-{name}"]
    files = {"plugin.yaml": "\n".join(yaml) + "\n"}
    for verb in verbs:
        files[f"skills/{verb}/SKILL.md"] = (f"---\ndescription: \"{name} {verb}: say what this does and when to use it\"\n"
                                            f"---\n\n# {name}-{verb}\n\nSteps the agent follows. "
                                            + (f"Run `dkify plugin exec {name} {verb}`.\n" if connector else "\n"))
    if connector:
        files["runtime/pyproject.toml"] = (
            f'[project]\nname = "dk-plugin-{name}"\nversion = "0.1.0"\nrequires-python = ">=3.12"\ndependencies = []\n\n'
            f'[project.scripts]\ndk-plugin-{name} = "{pkg}:main"\n\n[build-system]\nrequires = ["hatchling"]\n'
            f'build-backend = "hatchling.build"\n\n[tool.hatch.build.targets.wheel]\npackages = ["src/{pkg}"]\n')
        files[f"runtime/src/{pkg}/__init__.py"] = (
            f'"""dk-plugin-{name}: the only code that talks to {name}. Dry-run before every write."""\n\n'
            "import json\nimport os\nimport sys\n\n\ndef main() -> int:\n"
            f"    verb = (sys.argv[1:] or [\"\"])[0]\n    if verb not in {verbs!r}:\n"
            f"        print(f\"usage: dk-plugin-{name} {{{'|'.join(verbs)}}}\", file=sys.stderr)\n        return 2\n"
            "    print(json.dumps({\"verb\": verb, \"config\": os.environ.get(\"DK_PLUGIN_CONFIG\")}))\n    return 0\n")
    return files


def cmd_new(args: argparse.Namespace) -> int:
    import os
    import shutil
    import tempfile
    from pathlib import Path

    from dkify import validate

    name, core = args.name, validate.core_names(paths.find_project())
    if why := validate.reserved_reason(name, core, harness=False):
        emit.event("error", f"plugin name {why}" if not validate.NAME.match(name) else f"{name!r} {why}", log=False)
        return 2
    target = Path(args.dir or Path("plugins") / name)
    if target.exists() and any(target.iterdir()):
        emit.event("error", f"{target}/ is not empty; nothing written", log=False)
        return 1
    verbs = list(dict.fromkeys(args.verb or ["sync"]))
    files = skeleton(name, verbs, args.connector)
    with tempfile.TemporaryDirectory(prefix="dkify-plugin-") as tmp:
        staged = Path(tmp) / name
        for rel, text in files.items():
            (staged / rel).parent.mkdir(parents=True, exist_ok=True)
            (staged / rel).write_text(text)
        entry, problems = validate.load_plugin(staged, core=core, name=name)  # the skeleton passes its validator
        if entry is None:
            for p in problems:
                emit.event("error", f"  {p}", log=False)
            return 1
        target.parent.mkdir(parents=True, exist_ok=True)
        landing = target.parent / f".{name}.dkify-tmp"
        shutil.rmtree(landing, ignore_errors=True)
        shutil.copytree(staged, landing)
        if target.exists():
            target.rmdir()
        os.replace(landing, target)
    for rel in files:
        emit.event("plugin.new", f"  create  {target}/{rel}", path=f"{target}/{rel}")
    emit.result({"name": name, "dir": str(target), "connector": args.connector, "files": sorted(files)},
                f"plugin {name} created in {target}/. Next: fill in the SKILL.md files" +
                (" and the runtime" if args.connector else "") +
                ", then commit and tag `<name>--v<version>` so `dkify plugin add` can install it.")
    return 0


def _kind_request(rest: list[str]) -> tuple[str, list[str], str | None]:
    """`<kind> --input NAME=VALUE…` as (kind, pairs, problem); nothing else follows the kind."""
    kind, pairs, index = rest[0], [], 1
    while index < len(rest):
        token = rest[index]
        if token == "--input" and index + 1 < len(rest):
            pairs.append(rest[index + 1])
            index += 2
        elif token.startswith("--input="):
            pairs.append(token.split("=", 1)[1])
            index += 1
        else:
            return kind, pairs, f"unexpected {token!r} after the kind; pass inputs as --input NAME=VALUE"
    return kind, pairs, None


def cmd_exec(project, name: str, rest: list[str]) -> int:
    """`plugin exec <name> <kind> --input …`, or the raw form: `-- <args…>` and, as before, any
    first argument the plugin does not declare as a step kind."""
    from dkify import install

    if rest[:1] == ["--"] or not rest or rest[0].startswith("-"):
        return install.plugin_exec(project, name, rest[1:] if rest[:1] == ["--"] else rest)
    carried = any(token == "--input" or token.startswith("--input=") for token in rest[1:])
    if rest[0] not in install.declared_kinds(project, name) and not carried:
        return install.plugin_exec(project, name, rest)
    kind, pairs, problem = _kind_request(rest)
    if problem:
        emit.event("error", problem, log=False)
        return 2
    outcome, line = install.plugin_kind(project, name, kind, pairs)
    if outcome.state != "ran":
        emit.event("error", f"plugin {name} {kind}: {outcome.detail}", log=False)
        return 1
    emit.result({"schema": "dk.plugin.kind.v1", "plugin": name, "kind": kind, "valid": True}, line)
    return 0


def cmd_plugin(args: argparse.Namespace) -> int:
    from dkify import install, lock

    if args.plugin_action == "new":  # scaffolding needs no project: a marketplace repo may not be one
        return cmd_new(args)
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
        return cmd_exec(project, args.name, args.args)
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
    n = ps.add_parser("new", help="scaffold a plugin (validated before it is written; empty target only)")
    n.add_argument("name", help="the plugin's name (a lowercase slug)")
    n.add_argument("--verb", action="append", help="a skill verb (repeatable; default: sync)")
    n.add_argument("--connector", action="store_true", help="role: connector, with a runnable runtime/ (one outside system)")
    n.add_argument("--dir", help="where to write it (default: plugins/<name>)")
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
    e = ps.add_parser("exec", help="run a step kind, or the runtime entry, in the plugin's environment")
    e.add_argument("name")
    e.add_argument("args", nargs=argparse.REMAINDER, help="arguments after --, passed to the entry")
    for sp in (a, u, r, e):
        sp.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="emit NDJSON")
    p.set_defaults(fn=cmd_plugin)
