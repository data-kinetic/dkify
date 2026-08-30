"""Thin glue between the gtm business modules and the shared `dk_runtime` base.

The shared base (`dk_runtime`, vendored at `.dk/runtime-base/`) owns all the
path/config/db plumbing that used to be duplicated in every harness. This module
constructs the single `PackContext("gtm")` for the runtime and re-exports a few
module-level helpers so the business modules can stay terse:

    from ._ctx import config, env, resolve, outputs_dir, data_dir, repo_root

That is the ONLY plumbing this pack defines — everything underneath comes from
`dk_runtime`. Do not reintroduce a local config.py/db.py; import from here.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from dk_runtime import PackContext


@lru_cache(maxsize=1)
def ctx() -> PackContext:
    """The shared pack context (locates the gtm pack root (either layout), loads config, resolves env)."""
    return PackContext("gtm", start=__file__)


def config() -> dict[str, Any]:
    return ctx().config()


def env(key: str, default: Optional[str] = None) -> Optional[str]:
    return ctx().env(key, default)


def resolve(rel: str) -> Path:
    return ctx().resolve(rel)


def repo_root() -> Path:
    return ctx().repo_root


def outputs_dir(practice: str) -> Path:
    return ctx().outputs_dir(practice)


def data_dir() -> Path:
    return ctx().data_dir()
