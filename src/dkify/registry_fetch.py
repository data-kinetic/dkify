"""`dkify registry fetch`: put each row's own `.dk/app.toml` in the cache the render reads.

A registry row names where a tenant's declaration lives — its repo, its path and the ref to
read it at — so there is no second authored copy that can drift from the tenant's (principle 6).
This command is the only part that touches the network, and it caches by `repo@ref`: a ref resolves
once, and the render that follows is a pure local read whose bytes depend on the ref alone.

    dkify registry fetch                 # every row that names a declaration
    dkify registry fetch --only ops      # one tenant
"""

from __future__ import annotations

import shutil
from pathlib import Path

from dkify import config, emit, proc, tenants


def source_url(repo: str) -> str:
    return f"https://github.com/{repo}.git"


def checkout_root(project: Path, cfg: dict, row: tenants.Row) -> Path:
    """`<cache>/<repo>@<ref>`: one directory per repo at one ref, shared by its rows."""
    where = row.declaration or {}
    cache = project / config.get(cfg, "registry.cache")
    return cache / f"{where.get('repo', row.repo)}@{where.get('ref', 'main')}"


def sync(project: Path, cfg: dict, *, only: str | None = None) -> list[str]:
    """Clone each named ref into its checkout root; returns the directories written."""
    loaded, findings = tenants.rows(project, cfg)
    if findings:
        raise tenants.Precondition(
            f"{len(findings)} registry finding(s): fix the row before fetching")
    chosen = [row for row in loaded
              if row.declaration and (only is None or row.id == only)]
    if only is not None and not chosen:
        raise tenants.Precondition(f"--only {only}: no row with that id names a declaration")
    written: list[str] = []
    for row in chosen:
        where = row.declaration or {}
        if where.get("repo") != row.repo:
            raise tenants.Precondition(
                f"row {row.id}: the declaration's repo {where.get('repo')!r} is not "
                f"the row's {row.repo!r}")
        target = checkout_root(project, cfg, row)
        if target.exists():
            shutil.rmtree(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        code, _out, err, _late = proc.run(
            ["git", "clone", "--quiet", "--depth", "1", "--branch", where["ref"],
             source_url(row.repo), str(target)],
            cwd=project, timeout=120)
        if code != 0:
            detail = err.decode(errors="replace")[:200]
            raise tenants.Precondition(
                f"git clone {row.repo}@{where['ref']} failed ({code}): {detail}")
        written.append(str(target.relative_to(project)))
    if not written:
        emit.warn("no row names a declaration: nothing fetched")
    return written
