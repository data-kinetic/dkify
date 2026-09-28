"""The marketplaces a project lists, and where git fetches each one (FR-008-FR-010, D-016-03).

`marketplace.sources` in `.dk/config.yaml` is a list of locations. Absent (no key, or
`sources:` with no value) means exactly the private default (FR-009, D-016-02); an explicit
`[]` means no sources. A location is stored and shown exactly as the user wrote it; only
`url` is derived:

    owner/repo                  -> https://github.com/<owner>/<repo>.git
    https://… ssh://… git://…   -> unchanged
    file://…  user@host:path    -> unchanged
    /abs/path                   -> unchanged
    ./rel or ../rel             -> resolved against the project root

A relative path must start with `./` or `../`: `fixtures/public` reads as `owner/repo`.

A source's visibility and scope come from its fetched index, never from here (FR-010).

`location_problem` and `problems` are the malformed and duplicate checks that doctor's
DK064 reuses. A malformed location is shown by position only (`marketplace.sources[1]`),
because it is unvalidated text and may be a pasted credential; a URL carrying a password
or token is refused outright, since git would otherwise put it in `argv`. [NOLOG]
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from dkify.marketplace.index import is_secret

DEFAULT_SOURCE = "data-kinetic/dkify-marketplace-private"
CONFIG_KEY = "marketplace.sources"

_END = r"$(?!\n)"
#: GitHub's shorthand (data-model §1).
GITHUB = re.compile(r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+" + _END)
#: The transports a source may name. `ext::` and `fd::` run commands and are never allowed.
SCHEMES = ("https://", "http://", "ssh://", "git://", "file://")
#: git's scp-like form, `[user@]host:path`. The host has no `/`, and the path does not
#: start with `//` (that would be a URL with an unknown scheme).
SCP = re.compile(r"^(?:[A-Za-z0-9._-]+@)?[A-Za-z0-9][A-Za-z0-9.-]*:(?!//)[^\s]+" + _END)
#: `scheme://user:secret@host`: a credential in the URL itself.
_URL_PASSWORD = re.compile(r"^[a-z]+://[^/@\s]*:[^/@\s]*@")


class SourceConfigError(ValueError):
    """`marketplace.sources` cannot be used as written; the message says why, by position."""


@dataclass(frozen=True)
class Source:
    """One configured marketplace. `location` is the identity (lock, messages)."""

    location: str
    url: str

    @property
    def label(self) -> str:
        """How messages name this source. Only a well-formed location is ever a `Source`,
        and a well-formed location is never credential-shaped, so it is shown as written."""
        return self.location

    @property
    def is_local(self) -> bool:
        return self.url.startswith("/") or self.url.startswith("file://")


def location_problem(location: object) -> str | None:
    """Why `location` cannot be a source, or None. Never quotes the location."""
    if not isinstance(location, str) or not location.strip():
        return "must be owner/repo, a git URL or a local path"
    if location != location.strip() or any(ord(c) < 32 or ord(c) == 127 for c in location):
        return "must not have surrounding whitespace or control characters"
    if location.startswith("-"):
        return "must not start with '-'"
    if is_secret(location) or _URL_PASSWORD.match(location):
        return "must not embed a credential; git reads credentials from your own login"
    if GITHUB.match(location) or location.startswith(("/", "./", "../")):
        return None
    if location.startswith(SCHEMES):
        return None if len(location) > location.index("://") + 3 else "must name a host or path"
    if "://" in location or "::" in location:
        return "must use https, http, ssh, git or file"
    if SCP.match(location):
        return None
    return "must be owner/repo, a git URL, or a local path starting with /, ./ or ../"


def fetch_url(location: str, project_root: Path | None = None) -> str:
    """The URL git fetches for a well-formed `location` (research R1)."""
    if GITHUB.match(location):
        return f"https://github.com/{location}.git"
    if location.startswith(("./", "../")):
        base = Path(project_root) if project_root is not None else Path.cwd()
        return str((base / location).resolve())
    return location


def problems(locations: list[object], project_root: Path | None = None) -> list[str]:
    """Every malformed or duplicated location, labelled by position (DK064).

    Two locations are duplicates when they are the same string or fetch the same URL
    (`o/r` and `https://github.com/o/r.git`).
    """
    out: list[str] = []
    first_by_url: dict[str, int] = {}
    for i, location in enumerate(locations):
        at = f"{CONFIG_KEY}[{i}]"
        if why := location_problem(location):
            out.append(f"{at}: {why}")
            continue
        assert isinstance(location, str)
        url = fetch_url(location, project_root)
        if url in first_by_url:
            out.append(f"{at}: duplicates {CONFIG_KEY}[{first_by_url[url]}]")
        else:
            first_by_url[url] = i
    return out


def declared(config: dict) -> list[object] | None:
    """The raw `marketplace.sources` value: None when absent, else the list as written.

    A present value that is not a list is a `SourceConfigError`, never a silent default:
    a typo must not quietly select the private source.
    """
    block = config.get("marketplace")
    if block is None:
        return None
    if not isinstance(block, dict):
        raise SourceConfigError("marketplace: must be a mapping with sources")
    value = block.get("sources")
    if value is None:
        return None
    if not isinstance(value, list):
        raise SourceConfigError(f"{CONFIG_KEY}: must be a list of locations")
    return value


def from_locations(locations: list[object] | None, project_root: Path | None = None) -> list[Source]:
    """`Source`s for `locations` (None = the private default). Any malformed or duplicate
    location raises `SourceConfigError` naming every one by position."""
    if locations is None:
        locations = [DEFAULT_SOURCE]
    if found := problems(locations, project_root):
        raise SourceConfigError("; ".join(found))
    return [Source(str(loc), fetch_url(str(loc), project_root)) for loc in locations]


def configured(project_root: Path, config: dict | None = None) -> list[Source]:
    """The project's effective source list (FR-008, FR-009).

    Reads `.dk/config.yaml` strictly: a file that will not parse raises `ConfigError`
    instead of reading as "no key", which would select the default source by accident.
    """
    if config is None:
        from dkify.config import read_config

        config = read_config(project_root, strict=True)
    return from_locations(declared(config), project_root)


def select(sources: list[Source], choice: str, project_root: Path | None = None) -> Source:
    """The configured source `--source <choice>` names, by location or by fetch URL."""
    if location_problem(choice) is None:
        url = fetch_url(choice, project_root)
        for source in sources:
            if choice == source.location or url == source.url:
                return source
        searched = ", ".join(s.label for s in sources) or "none"
        raise SourceConfigError(f"{choice} is not a configured source (configured: {searched})")
    raise SourceConfigError("--source is not a configured source")
