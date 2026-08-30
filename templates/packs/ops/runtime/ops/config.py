"""Paths and config resolution for the ops runtime (mirrors .dk/packs/board/runtime/board/config.py).

Two departures from the pack it mirrors, both deliberate.

**`settings()`, not `config()`.** Every other pack names its YAML accessor `config()`, which
works only while callers do `from .config import config`. This pack's callers import the
MODULE — `from . import config` — so that a test can redirect `ledgers_dir()` and
`facts_path()` in one place instead of monkeypatching each importer separately. A function
called `config` inside a module called `config` makes `config.config()` the call site, which
reads like a typo. The accessor is renamed rather than the module because the module name is
the one the other six packs already share.

**`.dk/shared` on `sys.path`.** `dk_runtime` is path-vendored beside the packs and nothing puts
it there for a `python -m ops` invocation — the venv's `.pth` ships `dk_runtime` only. The
board bridge does this at the point of import; here it lives beside the root resolution it
depends on, so there is one definition of where the repo is.

**No `outputs_dir()` and no `env()`, which every mirrored pack has.** Both were carried over
and neither had a caller. `env()` cannot get one: this pack reads committed CSVs and no
secrets, which is the provenance story `pyproject.toml` is written around. `outputs_dir()` was
worse than unused — it created its directory on demand, which is precisely the behaviour
`ledgers_dir()` eight lines up refuses to have, and it resolved an `outputs.practices.ops` key
naming a directory that has never existed. This pack's only output is `facts.json`, and
`facts_path()` resolves that. Do not restore either for parity: an accessor with no caller is
a claim about what the pack does, and both were making a false one.
"""
from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml


# `.dk/runtime-base` and `.dk/shared` are path-vendored beside the packs and nothing puts them
# on sys.path for a bare `python -m ops`. Find `.dk/` by walking up for its config — the one
# marker that is true in both pack layouts — and add both. This bootstrap has to be local: it
# is how the shared code is found, so it cannot itself be imported from there.
def _bootstrap_shared_paths() -> None:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / ".dk" / "config.yaml").exists():
            for sub in ("runtime-base", "shared"):
                p = str(parent / ".dk" / sub)
                if p not in sys.path:
                    sys.path.insert(0, p)
            return


_bootstrap_shared_paths()

from dk_runtime.config import PackContext, find_pack_root                              # noqa: E402


@lru_cache(maxsize=1)
def ops_root() -> Path:
    """The pack root, from the shared resolver.

    This used to walk up comparing `parent.name` against a literal `.dk-ops`. The pack move
    rewrote that literal to `.dk/packs/ops` — a string a directory NAME can never equal,
    since it contains a slash — so the comparison silently stopped matching and the function
    fell through to its secondary branch. `find_pack_root` handles both layouts, is tested in
    dkify, and is the single place that knows where a pack lives.
    """
    return find_pack_root("ops", __file__)


def repo_root() -> Path:
    """The project above the pack.

    Was `ops_root().parent`, which is the project while a pack sits at `.dk-ops/` and is
    `.dk/packs/` once it moves — two levels short, and every relative path built on it then
    resolved inside the tree it was meant to be above.
    """
    return PackContext("ops", __file__).repo_root


def bootstrap_shared() -> Path | None:
    """Put `.dk/shared` on `sys.path` so `dk_runtime` imports under the plain CLI.

    Returns the directory it added, or None when the checkout has no `.dk/shared` — the caller
    then fails on the import itself, which names the missing module, rather than here on a
    path that would mean nothing to the reader.
    """
    shared = repo_root() / ".dk" / "shared"
    if shared.is_dir() and str(shared) not in sys.path:
        sys.path.insert(0, str(shared))
    return shared if shared.is_dir() else None


@lru_cache(maxsize=1)
def settings() -> dict[str, Any]:
    with open(ops_root() / "config.yaml") as fh:
        return yaml.safe_load(fh)


def resolve(rel: str | Path) -> Path:
    p = Path(rel)
    return p if p.is_absolute() else repo_root() / p


def ledgers_dir() -> Path:
    """Where the curated CSVs live. Not created on demand: an absent ledger directory is a
    checkout problem, and silently making an empty one turns it into an empty register."""
    return ops_root() / settings()["ledgers"]["dir"]


def facts_path() -> Path:
    return resolve(settings()["facts"]["path"])


def facts_max_age_days() -> int:
    """How stale the emitted ledger may get before the shared reader warns about it.

    Subscripted like every other accessor here, not `.get("max_age_days", 30)`. The 30 in that
    default was the same 30 written in config.yaml, which is precisely what made it
    unobservable: it agreed with the file the day it was written and went on agreeing after a
    rename or a typo removed the key, so a pack running on a threshold nobody configured looks
    exactly like one that was never edited.
    """
    return int(settings()["facts"]["max_age_days"])


def expiring_days() -> int:
    """The renewal window, in days. See `windows.expiring_days` in config.yaml — it is set
    longer than the longest notice period in the vendor book on purpose.

    Same reason as above for the subscript, and this is the pointed case: 90 was both the
    configured window and the fallback, so a mistyped `windowz:` would have gone on reporting a
    90-day window over a file that said 45. A renewal window that is quietly wrong does not
    announce itself as a config error — it announces itself as "nothing falls due".
    """
    return int(settings()["windows"]["expiring_days"])


def entity() -> str:
    """The name the emitted ledger is about — the first legal name in config.

    No fallback. `dk_runtime.facts.entity()` raises for a ledger that names nobody, and a
    pack that filled in a plausible company name here would defeat that — the raise would never
    fire, and a ledger for the wrong entity would carry the right-looking name.

    The board bridge used to be the counter-example this docstring pointed at, carrying a
    hardcoded `"Example Corp"`. It no longer does: it was removed on 2026-08-10 once the
    same defect was fixed in the pitch bridge, so all three packs now agree that an unnamed
    ledger is a refusal rather than a default.
    """
    return settings()["company"]["legal_names"][0]
