"""Thin glue between the pitch modules and the shared `dk_runtime` base.

The shared base (`dk_runtime`, vendored at `.dk/runtime-base/`) owns the path/config plumbing every
harness needs. This module constructs the single `PackContext("pitch")` and re-exports the helpers the
business modules use, so they can import terse:

    from ._ctx import config, resolve, outputs_dir, repo_root, root

That is the ONLY plumbing this pack defines — do not reintroduce a local config.py; import from here.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from dk_runtime import PackContext


@lru_cache(maxsize=1)
def ctx() -> PackContext:
    """The shared pack context (locates the pitch pack root (either layout), loads config, resolves env)."""
    return PackContext("pitch", start=__file__)


def config() -> dict[str, Any]:
    return ctx().config()


def env(key: str, default: Optional[str] = None) -> Optional[str]:
    return ctx().env(key, default)


def resolve(rel: str) -> Path:
    return ctx().resolve(rel)


def repo_root() -> Path:
    return ctx().repo_root


def root() -> Path:
    """The pitch pack root itself (design tokens, generated FACTS.md)."""
    return ctx().root


def outputs_dir(practice: str) -> Path:
    return ctx().outputs_dir(practice)


def data_dir() -> Path:
    return ctx().data_dir()
