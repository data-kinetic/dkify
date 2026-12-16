"""`dkify registry fetch`: put each row's own `.dk/app.toml` in the cache the render reads.

A registry row names where a tenant's declaration lives — its repo, its path and the ref to
read it at — so there is no second authored copy that can drift from the tenant's (principle 6).
This command is the only part that touches the network, and it caches by `repo@ref`: a ref resolves
once, and the render that follows is a pure local read whose bytes depend on the ref alone.

Named refs use shallow clones. For full commit IDs only the named declaration is cached.
Tenant repos are private, so the clone authenticates the way every other read in dkify does: the
user's own git helpers first, then `gh auth git-credential`, which reads `GH_TOKEN` — never a token
in a URL or an argument. A failed clone names the row and the ref; git's own stderr is classified
and dropped, because a credential helper can print a token into it ([NOLOG]).

    dkify registry fetch                 # every row that names a declaration
    dkify registry fetch --only ops      # one tenant
"""

from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path

from dkify import config, emit, gitsrc, proc, tenants

TIMEOUT = 300


def source_url(repo: str) -> str:
    return f"https://github.com/{repo}.git"


def environment() -> dict[str, str]:
    """The clone's environment: the caller's, minus the `GIT_*` variables that would point git at the
    wrong repository, plus the `gh` credential helper where there is one. Never a token in argv."""
    env = gitsrc.environment()
    env.update(gitsrc.credential_env(env))
    return env


def failure(row: tenants.Row, code: int, err: bytes) -> str:
    """What went wrong, by row and ref, with git's stderr classified and never repeated ([NOLOG])."""
    text = err.decode("utf-8", "replace").lower()
    if any(pattern in text for pattern in gitsrc.AUTH_PATTERNS):
        detail = ("read access refused: log in with `gh auth login`, or set GH_TOKEN to a token "
                  "that can read the repository")
    elif any(pattern in text for pattern in gitsrc.MISSING_PATTERNS):
        detail = "it has no such ref"
    elif any(pattern in text for pattern in gitsrc.INTEGRITY_PATTERNS):
        detail = "the fetched objects failed git's integrity checks"
    else:
        detail = f"the clone failed (exit {code}): check the network and the repository name"
    where = row.declaration or {}
    return f"row {row.id}: cannot read {where.get('repo', row.repo)}@{where.get('ref', 'main')}: {detail}"


def checkout_root(project: Path, cfg: dict, row: tenants.Row) -> Path:
    """`<cache>/<repo>@<ref>`: one directory per repo at one ref, shared by its rows."""
    where = row.declaration or {}
    cache = project / config.get(cfg, "registry.cache")
    return cache / f"{where.get('repo', row.repo)}@{where.get('ref', 'main')}"


def _pinned_bytes(row: tenants.Row, sha: str, path: str) -> bytes:
    """Read the exact file without checking out the tenant or following links."""
    source = gitsrc.Source(row.repo, source_url(row.repo))
    with gitsrc.scratch("declaration") as tmp:
        repo = gitsrc.fetch_commit(source, sha, tmp / "repo")
        # fetch_commit also accepts an annotated tag that peels to a commit.
        kind = gitsrc.repo_git(repo, ["cat-file", "-t", sha], "cat-file")
        if kind.stdout.strip() != b"commit":
            raise tenants.Precondition(f"row {row.id}: declaration pin is not a commit")
        entry = gitsrc.repo_git(repo, ["ls-tree", "-z", sha, "--", path], "ls-tree")
        meta, _, name = entry.stdout.partition(b"\t")
        if name != path.encode() + b"\0" or not meta.startswith((b"100644 blob ", b"100755 blob ")):
            raise tenants.Precondition(f"row {row.id}: expected a regular declaration file at {sha}")
        data = gitsrc.read_blob(repo, sha, path)
        if data is None:
            raise tenants.Precondition(f"row {row.id}: missing declaration at {sha}")
        return data


def _cache_pin(project: Path, cfg: dict, row: tenants.Row, sha: str) -> None:
    """Publish one complete file. Other rows may share the same repo and commit."""
    path = Path((row.declaration or {})["path"]).as_posix()
    dest = tenants.declaration_path(project, cfg, row)
    try:
        relative = dest.relative_to(project)
        if any(part.lower() in {"..", ".git"} for part in relative.parts):
            raise tenants.Precondition(f"row {row.id}: invalid declaration cache path")
        current = project
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                raise tenants.Precondition(f"row {row.id}: linked declaration cache path")
        data = _pinned_bytes(row, sha, path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as staging:
            staged = Path(staging) / "declaration"
            staged.write_bytes(data)
            staged.replace(dest)
    except (OSError, ValueError, gitsrc.SourceError):
        raise tenants.Precondition(
            f"row {row.id}: cannot cache the declaration from {row.repo}@{sha}"
        ) from None


def sync(project: Path, cfg: dict, *, only: str | None = None) -> list[str]:
    """Cache the selected declarations and return the directories written."""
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
        if re.fullmatch("[0-9a-fA-F]{40}", where["ref"]):
            _cache_pin(project, cfg, row, where["ref"].lower())
            written.append(str(target.relative_to(project)))
            continue
        if target.exists():
            shutil.rmtree(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        code, _out, err, _late = proc.run(
            ["git", "clone", "--quiet", "--depth", "1", "--branch", where["ref"],
             source_url(row.repo), str(target)],
            cwd=project, env=environment(), timeout=TIMEOUT)
        if code != 0:
            raise tenants.Precondition(failure(row, code, err))
        written.append(str(target.relative_to(project)))
    if not written:
        emit.warn("no row names a declaration: nothing fetched")
    return written
