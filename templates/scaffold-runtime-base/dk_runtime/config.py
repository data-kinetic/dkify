"""Path + config resolution for a dkify pack runtime.

Generalized from the per-harness `config.py` modules: instead of hard-coding
`.dk-gtm`, a pack identifies itself by slug and `PackContext` walks up to find
`.dk-<slug>/config.yaml`.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional

import yaml


def _pack_candidates(parent: Path, slug: str) -> list[Path]:
    """The two places a pack may live under `parent`, nested first.

    `.dk/packs/<slug>/` is the layout to move to: it says the packs are one harness rather than
    N unrelated dotdirs at the repo root. `.dk-<slug>/` is where every existing project has
    them. Both resolve, because a flag day across projects is not worth forcing.
    """
    return [parent / ".dk" / "packs" / slug, parent / f".dk-{slug}"]


def find_pack_root(slug: str, start: Optional[object] = None) -> Path:
    """Find a pack's root (the dir holding its config.yaml) by walking up.

    Accepts `.dk/packs/<slug>/` and `.dk-<slug>/`. Searches from `start` (a path or __file__)
    if given, then from the CWD.

    A slug present in BOTH layouts raises rather than resolving. That is the state a migration
    passes through, and silently preferring one means a project that copied a pack without
    deleting the original keeps reading whichever the resolver happens to favour — with the two
    diverging from that moment, invisibly. Refusing costs one clear error during a migration;
    choosing costs a wrong number afterwards.
    """
    starts: list[Path] = []
    if start is not None:
        starts.append(Path(str(start)).resolve())
    starts.append(Path.cwd().resolve())

    for s in starts:
        for parent in [s, *s.parents]:
            found = [c for c in _pack_candidates(parent, slug)
                     if (c / "config.yaml").exists()]
            if len(found) > 1:
                raise RuntimeError(
                    f"pack {slug!r} exists in both layouts under {parent}: "
                    f"{', '.join(str(p.relative_to(parent)) for p in found)}. "
                    f"A half-migrated pack would resolve to whichever this function preferred "
                    f"and the two copies would drift apart unnoticed. Delete the one that is "
                    f"not current."
                )
            if found:
                return found[0]
            # Already standing inside the pack — `.dk-<slug>/` or `.dk/packs/<slug>/`.
            inside_legacy = parent.name == f".dk-{slug}"
            inside_nested = (parent.name == slug and parent.parent.name == "packs"
                             and parent.parent.parent.name == ".dk")
            if (inside_legacy or inside_nested) and (parent / "config.yaml").exists():
                return parent

    raise RuntimeError(
        f"pack {slug!r} not found — looked for .dk/packs/{slug}/config.yaml and "
        f".dk-{slug}/config.yaml walking up from {[str(x) for x in starts]}")


class PackContext:
    """Resolved locations + config for a single pack."""

    def __init__(self, slug: str, start: Optional[object] = None):
        self.slug = slug
        self.root = find_pack_root(slug, start)
        self._config: Optional[dict[str, Any]] = None
        self._env_local: Optional[dict[str, str]] = None

    @property
    def repo_root(self) -> Path:
        """The project above the pack — found by marker, not by counting levels.

        This was `self.root.parent`, which is the project while a pack sits at `.dk-<slug>/`
        and is `.dk/packs/` once it moves — two levels short. Everything derived from it moves
        with it: `resolve()`, `outputs_dir()`, and the `.env.local` lookup. The symptom in
        one deployment saw 153 tests failing on paths like `.dk/packs/.dk/packs/cf/config.yaml`: a
        relative path joined onto a root that was already inside the tree it was meant to be
        above.

        Falls back to the old answer when there is no project above — a pack scaffolded into a
        scratch directory. `.parent` never raised, so this does not either.
        """
        for parent in self.root.parents:
            if (parent / ".dk" / "config.yaml").exists() or (parent / ".git").exists():
                return parent
        return self.root.parent

    def config(self) -> dict[str, Any]:
        if self._config is None:
            with open(self.root / "config.yaml") as fh:
                self._config = yaml.safe_load(fh) or {}
        return self._config

    def _read_env_local(self) -> dict[str, str]:
        if self._env_local is not None:
            return self._env_local
        out: dict[str, str] = {}
        f = self.repo_root / ".env.local"
        if f.exists():
            for line in f.read_text().splitlines():
                line = line.strip()
                if line.startswith("export "):
                    line = line[len("export "):]
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    out[k.strip()] = v.strip().strip('"').strip("'")
        self._env_local = out
        return out

    def env(self, key: str, default: Optional[str] = None) -> Optional[str]:
        """Resolve an env var: process env wins, then .env.local, then default."""
        return os.environ.get(key) or self._read_env_local().get(key) or default

    def resolve(self, rel: str) -> Path:
        p = Path(rel)
        return p if p.is_absolute() else self.repo_root / p

    def outputs_dir(self, practice: str) -> Path:
        rel = self.config()["outputs"]["practices"][practice]
        d = self.resolve(rel)
        d.mkdir(parents=True, exist_ok=True)
        return d

    def data_dir(self) -> Path:
        d = self.root / "data"
        d.mkdir(parents=True, exist_ok=True)
        return d
