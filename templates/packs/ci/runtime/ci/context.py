"""context.py — the refactor seam between the ci harness and the shared `dk_runtime` base.

The original `.ci` harness hard-coded two anchors: `ROOT = .ci/` (working state +
curated package data + schemas/agents/fixtures) and `PROJECT = repo root` (joined with
`config.paths.*`). In the dkify pack model those collapse onto a single `PackContext`:

  * `pack_root()`   — the `.dk-ci/` directory (was the repo root for `config.paths.*`)
  * `pkg_dir()`     — this Python package's directory (bundled schemas / fixtures / sql /
                      agents / data — assets that ship WITH the runtime, were `.ci/<sub>`)
  * `run_dir()`     — `<pack_root>/data/run` working state (was `.ci/run`)
  * `reference_dir()` — the pack `templates/` dir (where the rubric .md docs were copied)

`ci_lib` re-anchors its `ROOT`/`PROJECT` onto these via a small path router so the ~70
business modules can keep their literal `L.ROOT / "run"` / `L.PROJECT / cfg["paths"][...]`
expressions unchanged.

`CI_PACK_ROOT` env override: if set, it is used directly as the pack root (bypasses the
`.dk-ci/` walk). Useful for in-place / fixture testing before a project is scaffolded.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from dk_runtime import PackContext


@lru_cache(maxsize=1)
def ctx() -> PackContext:
    """The shared pack context (locates `.dk-ci/`, loads config, resolves env).

    Honours a `CI_PACK_ROOT` override: when set we still build a real PackContext but
    point its root at the override (so `config()`, `env()`, `resolve()` all work even when
    the `.dk-ci/` auto-discovery would fail — e.g. an in-place fixture harness)."""
    override = os.environ.get("CI_PACK_ROOT")
    if override:
        c = PackContext.__new__(PackContext)
        c.slug = "ci"
        c.root = Path(override).resolve()
        c._config = None
        c._env_local = None
        return c
    return PackContext("ci", start=__file__)


@lru_cache(maxsize=1)
def pack_root() -> Path:
    """The `.dk-ci/` directory — the anchor `config.paths.*` are relative to."""
    return ctx().root


@lru_cache(maxsize=1)
def pkg_dir() -> Path:
    """This package's directory — bundled schemas / fixtures / sql / agents / data."""
    return Path(__file__).resolve().parent


@lru_cache(maxsize=1)
def run_dir() -> Path:
    """`<pack_root>/data/run` — the harness's transient working state (was `.ci/run`)."""
    d = pack_root() / "data" / "run"
    d.mkdir(parents=True, exist_ok=True)
    return d


@lru_cache(maxsize=1)
def reference_dir() -> Path:
    """The pack `templates/` dir — where the rubric markdown docs live (was `.ci/reference`)."""
    return pack_root() / "templates"


def config() -> dict[str, Any]:
    return ctx().config()


def env(key: str, default: Optional[str] = None) -> Optional[str]:
    return ctx().env(key, default)


@lru_cache(maxsize=1)
def capabilities() -> dict[str, Any]:
    """The platform capability manifest (`<pack_root>/capabilities.yaml`)."""
    import yaml

    p = pack_root() / "capabilities.yaml"
    if not p.exists():
        return {}
    return yaml.safe_load(p.read_text()) or {}


def resolve(rel: str) -> Path:
    """Resolve a `config.paths.*` value: absolute as-is, else relative to the PACK ROOT.

    (Unlike `PackContext.resolve`, which resolves against the repo_root — the ci harness's
    `config.paths` are pack-root-relative: `data/run/analysis`, `runtime/ci/fixtures`.)"""
    p = Path(rel)
    return p if p.is_absolute() else pack_root() / p
