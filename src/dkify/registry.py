"""`dkify registry render`: a tenant's registry row and declaration become its rendered tree.

The command surface lives here: the flags the contract names, the six `[registry]` config keys, and
the preconditions that stop a render before a byte is written — no project, no registry, no verified
`.dk/platform/`. The planning engine is `dkify.tenants`: it validates every row and declaration,
then writes or compares `infra/generated/tenants/`.

Nothing here reads or writes a cluster. The render writes files and Argo applies them, so the
reviewed file is the source and the cluster a reconciliation of it.

    dkify registry render            # write every tenant's tree
    dkify registry render --check    # compare the committed tree; exit 1 on drift, write nothing
    dkify registry fetch             # cache each row's own .dk/app.toml at the ref its row names
"""

from __future__ import annotations

import argparse

from dkify import config, emit, paths

KEYS = ("tenants", "cache", "extensions", "out", "clusters", "grants")


def cmd_render(args: argparse.Namespace) -> int:
    project = paths.find_project()
    if project is None:
        emit.event("error", "no dkify project: no .dk/config.toml above this directory", log=False)
        return 2
    cfg, _ = config.load(project)
    absent = [key for key in KEYS if not config.get(cfg, f"registry.{key}")]
    if absent:
        emit.event("error", f"[registry] names no {', '.join(absent)}: run `dkify sync`", log=False)
        return 2
    registry = project / config.get(cfg, "registry.tenants")
    if not registry.is_file():
        emit.event("error", f"no {registry.relative_to(project)}: the registry is the only "
                            "placement input", log=False)
        return 2
    from dkify import app

    try:
        releases = app.release_index(project, None)
    except (OSError, ValueError, KeyError) as exc:  # a usage error, never a traceback
        emit.event("error", f".dk/platform/: {exc}", log=False)
        return 2
    unverified = not releases or any(
        entry.get("missing") or entry.get("mismatched") for entry in releases.values()
    )
    if unverified:
        emit.event("error", "no verified .dk/platform/ (RELEASE, SHA256SUMS, platform.json): "
                            "run the pin updater", log=False)
        return 2
    try:
        from dkify import tenants  # rows, declarations, the plan, the write or the comparison
    except ImportError:  # fail closed: a build without the engine refuses to call a tree current
        emit.event("error", "this build cannot render tenants: `dkify.tenants` is not built here",
                   log=False)
        return 2
    return tenants.render(project=project, cfg=cfg, check=args.check, only=args.only)


def cmd_fetch(args: argparse.Namespace) -> int:
    project = paths.find_project()
    if project is None:
        emit.event("error", "no dkify project: no .dk/config.toml above this directory", log=False)
        return 2
    cfg, _ = config.load(project)
    from dkify import registry_fetch, tenants

    try:
        written = registry_fetch.sync(project, cfg, only=args.only)
    except tenants.Precondition as exc:
        emit.event("error", str(exc), log=False)
        return 2
    human = (f"registry fetch: {len(written)} checkout(s)" if written
             else "registry fetch: nothing to fetch")
    emit.result({"fetched": written}, human)
    return 0


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("registry",
                       help="the tenant registry: render every row's objects, or check the tree")
    rsub = p.add_subparsers(dest="registry_action", metavar="<action>", required=True)
    r = rsub.add_parser("render",
                        help="render every row into infra/generated/tenants/, or check the tree")
    r.add_argument("--check", action="store_true",
                   help="write nothing; fail when a file differs from a fresh render, or a "
                        "file the render does not produce is in a tenant directory")
    r.add_argument("--only", metavar="<tenant-id>",
                   help="render or check one tenant's directory; the aggregated cluster and Garage "
                        "files are not written")
    r.set_defaults(fn=cmd_render)
    f = rsub.add_parser("fetch",
                        help="clone each row's declaration at its ref into the render's cache")
    f.add_argument("--only", metavar="<tenant-id>", help="fetch one tenant's declaration")
    f.set_defaults(fn=cmd_fetch)
    health = rsub.add_parser("health", help="compare a local Argo CD Application list with the hub's declared state")
    health.add_argument("--applications", required=True, metavar="JSON", help="ApplicationList JSON file, or - for stdin")
    health.add_argument("--revision", required=True, help="expected hub Git commit (40 lowercase hex characters)")
    health.add_argument("--max-age", type=int, default=900, help="maximum reconciliation age in seconds (default 900)")
    health.set_defaults(fn=cmd_health)
    checks = rsub.add_parser("checks", help="observe GitHub checks at each tenant declaration ref")
    checks.add_argument("--only", metavar="tenant-id", help="observe just one registry row")
    checks.set_defaults(fn=cmd_checks)


def cmd_health(args: argparse.Namespace) -> int:
    from dkify import registry_health

    return registry_health.run(args)


def cmd_checks(args: argparse.Namespace) -> int:
    from dkify import registry_checks

    return registry_checks.run(args)
