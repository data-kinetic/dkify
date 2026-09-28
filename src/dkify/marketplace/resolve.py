"""Find a marketplace entry across the configured sources and pin it to a commit.

`name[@version]` plus an optional `--source` becomes `Resolved(entry, source, ref, sha)`,
following steps 1-4 and 6 of `plugin add` in contracts/cli.md:

1. Read every source's `marketplace.yaml` at its default branch. A source that cannot be
   read raises (`git.SourceAccessError` and friends) even when a later source would match:
   a source is never skipped (FR-012).
2. A source holds the name when its index lists it, or, for `@<version>`, when it has
   published the tag `<name>--v<version>` (an entry delisted since stays installable at a
   version it released). The name in no source is `not found in any configured source
   (searched: …)`; in two or more it is refused until `--source` picks one, with no
   precedence (D-016-04, FR-015).
3. A `harness` entry is refused: harnesses install with `dkify harness add` in 3.4 (US9).
4. The ref is `<name>--v<version>`, the version being `@<version>` or the index's
   (FR-014). A ref the source has not published is `no tag <ref> in <source>`.
5. The index **at the tag's commit** is authoritative for that release: its entry gives
   `path` and `kind` (a harness there is refused too) and must list the requested version,
   and its visibility and scope are the source's (FR-010), never config's.

Nothing here writes to the project; index reads happen in a cache scratch directory.

A requested name or version is interpolated into a message only once it has passed its
grammar (and so is not credential-shaped); otherwise the message names what was wrong
without quoting it. [NOLOG]
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from dkify.marketplace import cache, git
from dkify.marketplace.index import (
    INDEX_FILE,
    SEMVER,
    Entry,
    InvalidDocument,
    MarketplaceIndex,
    loads,
    name_problem,
    release_tag,
)
from dkify.marketplace.sources import Source, select

HARNESS = ("{name} is a harness; harness entries install with `dkify harness add`, "
           "which arrives in dkify 3.4")


class ResolveError(ValueError):
    """The request cannot be resolved to one pinned entry; the message is the stem."""


@dataclass(frozen=True)
class Resolved:
    entry: Entry
    source: Source
    ref: str
    sha: str
    visibility: str
    scope: str | None = None


def parse_request(text: str) -> tuple[str, str | None]:
    """`name` or `name@version`, each checked against its grammar."""
    name, sep, version = text.partition("@")
    if why := name_problem(name):
        raise ResolveError(f"the requested name {why}")
    if sep and not SEMVER.match(version):
        raise ResolveError(f"the version for {name} must be semver MAJOR.MINOR.PATCH[-pre]")
    return name, (version if sep else None)


def read_index(source: Source, sha: str | None = None, *, at: str = "its default branch",
               ref: str | None = None) -> tuple[MarketplaceIndex, str]:
    """The source's index at `sha` (default: its default branch), and that commit."""
    sha = sha or git.head(source)
    with cache.scratch("index") as tmp:
        repo = git.fetch_commit(source, sha, tmp / "git", ref=ref)
        text = git.read_blob(repo, sha, INDEX_FILE)
    if text is None:
        raise ResolveError(f"{source.label} has no {INDEX_FILE} at {at}")
    try:
        return loads(text.decode("utf-8"), f"{source.label}:{INDEX_FILE}"), sha
    except UnicodeDecodeError:
        problem = f"{source.label}: {INDEX_FILE} at {at} is not UTF-8 text"
    except InvalidDocument as exc:
        problem = f"{source.label}: {INDEX_FILE} at {at} is invalid: {exc}"
    raise ResolveError(problem) from None


def resolve(request: str, sources: list[Source], *, source: str | None = None,
            project_root: Path | None = None) -> Resolved:
    """Resolve `request` (`name[@version]`) against `sources`, or `--source` alone."""
    name, version = parse_request(request)
    if not sources:
        raise ResolveError("no marketplace sources configured")
    candidates = [select(sources, source, project_root)] if source is not None else sources

    found: list[tuple[Source, Entry | None, dict[str, str] | None]] = []
    for candidate in candidates:
        index, _head = read_index(candidate)
        entry = index.entry(name)
        if entry is not None:
            found.append((candidate, entry, None))
        elif version is not None:
            published = git.ls_remote_tags(candidate, name)
            if release_tag(name, version) in published:
                found.append((candidate, None, published))
    if not found:
        searched = ", ".join(s.label for s in candidates)
        raise ResolveError(f"{name} not found in any configured source (searched: {searched})")
    if len(found) > 1:
        both = ", ".join(s.label for s, _, _ in found)
        raise ResolveError(f"{name} found in more than one source: {both}; choose one with --source")

    chosen, head_entry, tags = found[0]
    if head_entry is not None and head_entry.kind == "harness":
        raise ResolveError(HARNESS.format(name=name))
    if version is not None:
        wanted = version
    else:
        assert head_entry is not None  # without @version only a listed entry is found
        wanted = head_entry.version
    ref = release_tag(name, wanted)
    if tags is None:
        tags = git.ls_remote_tags(chosen, name)
    sha = tags.get(ref)
    if sha is None:
        raise ResolveError(f"no tag {ref} in {chosen.label}")

    tagged, _ = read_index(chosen, sha, at=ref, ref=ref)
    entry = tagged.entry(name)
    if entry is None:
        raise ResolveError(f"{ref} in {chosen.label} does not list {name} in its {INDEX_FILE}")
    if entry.kind == "harness":
        raise ResolveError(HARNESS.format(name=name))
    if entry.version != wanted:
        raise ResolveError(f"{ref} in {chosen.label} lists {name} at version {entry.version}, "
                           f"not {wanted}")
    return Resolved(entry=entry, source=chosen, ref=ref, sha=sha,
                    visibility=tagged.visibility, scope=tagged.scope)
