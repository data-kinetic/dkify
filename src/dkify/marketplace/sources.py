"""The marketplaces a project lists, and where git fetches each one (FR-008-FR-010, D-016-03).

`marketplace.sources` in `.dk/config.yaml` is a list of locations. Absent (no key, or
`sources:` with no value) means exactly the private default (FR-009, D-016-02); an explicit
`[]` means no sources. A location is stored and shown exactly as the user wrote it; only
`url` is derived:

    owner/repo                  -> https://github.com/<owner>/<repo>.git
    https://host/…  ssh://…     -> unchanged
    file://…  [user@]host:path  -> unchanged
    /abs/path                   -> unchanged
    ./rel or ../rel             -> resolved against the project root

A relative path must start with `./` or `../`: `fixtures/public` reads as `owner/repo`.
`http://` and `git://` are refused: they are unauthenticated transports, and what they
fetch becomes agent commands.

A source's visibility and scope come from its fetched index, never from here (FR-010).

`location_problem` and `problems` are the malformed and duplicate checks that doctor's
DK064 reuses. A refused location is shown by position only (`marketplace.sources[1]`),
because it is unvalidated text and may be a pasted credential. Credentials never belong
in a location: an `https://` URL may carry no userinfo at all, `ssh://` and scp forms only a
bare `user@`, and no URL may carry a query or fragment (`?access_token=…`), since git would
put the location in `argv` and messages would print it. [NOLOG]
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from dkify.marketplace.index import is_secret

DEFAULT_SOURCE = "data-kinetic/dkify-marketplace-private"
CONFIG_KEY = "marketplace.sources"
LOCAL_HINT = "local paths start with ./"

_END = r"$(?!\n)"
#: GitHub's shorthand (data-model §1). The repo part may not end in `.git`.
GITHUB = re.compile(r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+" + _END)
#: git's scp-like form, `[user@]host:path`. The user is bare (no `:`), the host has no
#: `/`, and the path does not start with `//` (that would be a URL with an unknown scheme).
SCP = re.compile(r"^(?:([A-Za-z0-9._-]+)@)?([A-Za-z0-9][A-Za-z0-9.-]*):(?!//)([^\s?#]+)" + _END)
ALLOWED_SCHEMES = ("https", "ssh", "file")
REFUSED_SCHEMES = ("http", "git")


class SourceConfigError(ValueError):
    """`marketplace.sources` cannot be used as written; the message says why, by position."""


@dataclass(frozen=True)
class Source:
    """One configured marketplace. `location` is the identity (lock, messages)."""

    location: str
    url: str
    #: The shorthand also names a directory under the project root: a failure hints that
    #: local paths start with `./`.
    maybe_local: bool = False

    @property
    def label(self) -> str:
        """How messages name this source. Only a well-formed location is ever a `Source`,
        and a well-formed location carries no credential, so it is shown as written."""
        return self.location

    @property
    def is_local(self) -> bool:
        return self.url.startswith("/") or self.url.startswith("file://")


def _url_problem(location: str) -> str | None:
    scheme = location.split("://", 1)[0].lower()
    if scheme in REFUSED_SCHEMES:
        return "must use https or ssh; http and git:// are unauthenticated transports"
    if scheme not in ALLOWED_SCHEMES:
        return "must use https, ssh or file"
    try:
        parts = urlsplit(location)
    except ValueError:
        return "is not a valid URL"
    if parts.query or parts.fragment or "?" in location or "#" in location:
        return "must not carry a query or fragment; git reads credentials from your own login"
    userinfo = parts.netloc.rpartition("@")[0] if "@" in parts.netloc else None
    if userinfo is not None and (scheme != "ssh" or ":" in userinfo or not userinfo):
        return "must not embed credentials; git reads credentials from your own login"
    if scheme == "file":
        return None if parts.path else "must name a path"
    if not parts.hostname or not parts.path.strip("/"):
        return "must name a host and a repository"
    return None


def location_problem(location: object) -> str | None:
    """Why `location` cannot be a source, or None. Never quotes the location."""
    if not isinstance(location, str) or not location.strip():
        return "must be owner/repo, a git URL or a local path"
    if location != location.strip() or any(ord(c) < 32 or ord(c) == 127 for c in location):
        return "must not have surrounding whitespace or control characters"
    if location.startswith("-"):
        return "must not start with '-'"
    if is_secret(location):
        return "must not embed a credential; git reads credentials from your own login"
    if location.startswith(("/", "./", "../")):
        return None
    if GITHUB.match(location):
        if location.lower().endswith(".git"):
            return "must be owner/repo without .git"
        return None
    if "://" in location:
        return _url_problem(location)
    if "::" in location:
        return "must use https, ssh or file"
    if SCP.match(location):
        return None
    if "@" in location or "?" in location or "#" in location:
        return "must not embed credentials; git reads credentials from your own login"
    return "must be owner/repo, a git URL, or a local path starting with /, ./ or ../"


def fetch_url(location: str, project_root: Path | None = None) -> str:
    """The URL git fetches for a well-formed `location` (research R1)."""
    if location.startswith(("./", "../")):
        base = Path(project_root) if project_root is not None else Path.cwd()
        return str((base / location).resolve())
    if GITHUB.match(location):
        return f"https://github.com/{location}.git"
    return location


def identity(url: str) -> str:
    """What two locations must share to be the same source: the host lower-cased, the
    path without `.git` or a trailing `/`, and scp, ssh and https forms folded together.
    GitHub paths are case-insensitive, so they are lower-cased too."""
    host = path = None
    if "://" in url:
        parts = urlsplit(url)
        if parts.scheme == "file":
            return "file:" + str(Path(parts.path).resolve())
        host, path = parts.hostname or "", parts.path
    elif (m := SCP.match(url)) is not None and not url.startswith("/"):
        host, path = m.group(2), m.group(3)
    else:
        return "file:" + str(Path(url).resolve())
    host = host.lower()
    path = path.strip("/")
    if path.lower().endswith(".git"):
        path = path[:-4]
    path = path.rstrip("/")
    if host == "github.com":
        path = path.lower()
    return f"{host}/{path}"


def problems(locations: list[object], project_root: Path | None = None) -> list[str]:
    """Every malformed or duplicated location, labelled by position (DK064).

    Two locations are duplicates when they name the same repository (`identity`), for
    example `o/r`, `https://github.com/O/R.git` and `git@github.com:o/r`.
    """
    out: list[str] = []
    first: dict[str, int] = {}
    for i, location in enumerate(locations):
        at = f"{CONFIG_KEY}[{i}]"
        if why := location_problem(location):
            out.append(f"{at}: {why}")
            continue
        assert isinstance(location, str)
        key = identity(fetch_url(location, project_root))
        if key in first:
            out.append(f"{at}: duplicates {CONFIG_KEY}[{first[key]}]")
        else:
            first[key] = i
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


def _source(location: str, project_root: Path | None) -> Source:
    maybe_local = bool(GITHUB.match(location) and project_root is not None
                       and (Path(project_root) / location).is_dir())
    return Source(location, fetch_url(location, project_root), maybe_local)


def from_locations(locations: list[object] | None, project_root: Path | None = None) -> list[Source]:
    """`Source`s for `locations` (None = the private default). Any malformed or duplicate
    location raises `SourceConfigError` naming every one by position."""
    if locations is None:
        locations = [DEFAULT_SOURCE]
    if found := problems(locations, project_root):
        raise SourceConfigError("; ".join(found))
    return [_source(str(loc), project_root) for loc in locations]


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
    """The configured source `--source <choice>` names, by location or by identity."""
    if location_problem(choice) is None:
        key = identity(fetch_url(choice, project_root))
        for source in sources:
            if choice == source.location or key == identity(source.url):
                return source
        searched = ", ".join(s.label for s in sources) or "none"
        raise SourceConfigError(f"{choice} is not a configured source (configured: {searched})")
    raise SourceConfigError("--source is not a configured source")
