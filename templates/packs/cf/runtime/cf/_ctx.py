"""Thin glue between the cf business modules and the shared `dk_runtime` base.

The shared base (`dk_runtime`, vendored at `.dk/runtime-base/`) owns all the
path/config/env plumbing that used to be duplicated in every harness runtime.
This module constructs the single `PackContext("cf")` and re-exports the small
set of path helpers the cf modules need:

    from ._ctx import config, repo_root, cf_root, data_store_path, token_store_path, practice_dir

Do NOT reintroduce a local config.py that re-derives roots / reads `.env.local` /
loads `config.yaml` — that is exactly the plumbing `dk_runtime` owns. The only
cf-specific config left in this pack is the Plaid credential loader, which lives
in `config.py` and reads its env vars through this context.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from dk_runtime import PackContext


@lru_cache(maxsize=1)
def ctx() -> PackContext:
    """The shared pack context (locates `.dk-cf/`, loads config, resolves env)."""
    return PackContext("cf", start=__file__)


def config() -> dict[str, Any]:
    return ctx().config()


def cf_root() -> Path:
    """The `.dk-cf/` directory."""
    return ctx().root


def repo_root() -> Path:
    return ctx().repo_root


def env(key: str, default: Optional[str] = None) -> Optional[str]:
    """Resolve an env var: process env wins, then `.env.local`, then default."""
    return ctx().env(key, default)


def resolve(rel: str) -> Path:
    return ctx().resolve(rel)


def outputs_dir() -> Path:
    return ctx().resolve(config()["outputs"]["dir"])


def practice_dir(name: str) -> Path:
    """outputs/<practice> directory for a given practice key (e.g. 'reconciliation')."""
    return ctx().outputs_dir(name)


# ── Plaid-specific store locations (kept here so cf modules import one place) ──
def token_store_path() -> Path:
    return ctx().resolve(config()["plaid"]["token_store"])


def data_store_path() -> Path:
    return ctx().resolve(config()["plaid"]["data_store"])
