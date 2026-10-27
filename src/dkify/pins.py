"""A project's dkify pin (#901): the build a repo declares it runs, read in one place.

Sources, first one wins: `[dkify] pin` in `.dk/config.toml`, then `.github/dkify.pin` (a bare commit, or
`data-kinetic/dkify <commit>`), then the `data-kinetic/dkify` object of `.github/dkify-tools.json`. A pin is a full
commit or a release tag `vX.Y.Z`, never a branch: a branch moves, so a pinned repo would change with no commit.
Runs on every dkify start (the dispatch, D-20261025-pin-dispatch-in-cli): stdlib only, a few small reads.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

COMMIT = re.compile(r"[0-9a-f]{40}")
TAG = re.compile(r"v\d+\.\d+\.\d+")
CONFIG, PIN_FILE, TOOLS = ".dk/config.toml", ".github/dkify.pin", ".github/dkify-tools.json"
UPSTREAM = "data-kinetic/dkify"


class PinError(ValueError):
    """A pin that is there but cannot be used: named with its file, never guessed past."""


@dataclass(frozen=True)
class Pin:
    value: str   # a full commit or a release tag
    source: str  # the project-relative file that declared it

    @property
    def commit(self) -> str | None:
        return self.value if COMMIT.fullmatch(self.value) else None


def _checked(value: object, source: str) -> Pin:
    if not isinstance(value, str) or not (COMMIT.fullmatch(value) or TAG.fullmatch(value)):
        raise PinError(f"{source}: dkify pin {value!r} is not a full 40-character commit or a release tag (vX.Y.Z); "
                       "a branch is refused because it moves")
    return Pin(value, source)


def _from_config(project: Path) -> Pin | None:
    try:
        text = (project / CONFIG).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    if "pin" not in text:  # most configs: no TOML parse on the start path
        return None
    import tomllib

    try:
        table = tomllib.loads(text).get("dkify")
    except tomllib.TOMLDecodeError:
        return None  # an unreadable config is config.load's to report, loudly; no pin is guessed from it
    value = table.get("pin") if isinstance(table, dict) else None
    return None if value in (None, "") else _checked(value, CONFIG)


def _from_pin_file(project: Path) -> Pin | None:
    try:
        text = (project / PIN_FILE).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    words = [w for line in text.splitlines() for w in line.split("#", 1)[0].split() if w != UPSTREAM]
    return _checked(words[0], PIN_FILE) if words else None  # an empty file pins nothing


def _objects(doc: object):
    if isinstance(doc, dict):
        yield doc
        for value in doc.values():
            yield from _objects(value)
    elif isinstance(doc, list):
        for value in doc:
            yield from _objects(value)


def _from_tools(project: Path) -> Pin | None:
    try:
        doc = json.loads((project / TOOLS).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    for obj in _objects(doc):
        if any(isinstance(v, str) and v.rstrip("/").removesuffix(".git").endswith(UPSTREAM) for v in obj.values()):
            value = obj.get("sha") or obj.get("commit") or obj.get("tag")
            return _checked(value, TOOLS) if value is not None else None
    return None


def resolve(project: Path) -> Pin | None:
    """The project's pin, or None (it follows the machine install). Raises PinError for an unusable one."""
    return _from_config(project) or _from_pin_file(project) or _from_tools(project)


def versions_dir() -> Path:
    """Where `dkify versions add` keeps builds beside the machine install: <DKIFY_HOME>/versions/<commit>/."""
    from dkify import paths

    return paths.dk_home() / "versions"


def kept(pin: Pin) -> Path | None:
    """The kept build's directory for a pin (a commit, or a tag a receipt names), or None when it is not kept."""
    if pin.commit:
        home = versions_dir() / pin.commit
        return home if (home / "receipt.json").is_file() else None
    for receipt in sorted(versions_dir().glob("*/receipt.json")):
        try:
            if json.loads(receipt.read_text(encoding="utf-8")).get("tag") == pin.value:
                return receipt.parent
        except (OSError, ValueError, AttributeError):
            continue
    return None


def active(pin: Pin, installed: str | None = None) -> bool:
    """Whether a run in the pinned repo uses the pinned build: it is this install (`installed`, default its own
    build sha; an install may stamp a short one), or a kept build."""
    from dkify import build_sha

    installed = (build_sha() if installed is None else installed) or ""
    this = bool(installed and pin.commit and (pin.commit.startswith(installed) or installed.startswith(pin.commit)))
    return this or kept(pin) is not None


def declared(project: Path) -> list[Pin]:
    """Every source that names a pin, in order, for doctor to report a disagreement; unusable ones are skipped."""
    found = []
    for read in (_from_config, _from_pin_file, _from_tools):
        try:
            if pin := read(project):
                found.append(pin)
        except PinError:
            continue
    return found
