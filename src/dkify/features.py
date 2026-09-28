"""Features: `.dk/specs/NNN-name/`. Finding one never guesses silently — the old CLI
picked the newest directory on main, and work landed in the wrong feature."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from dkify import emit

FEATURE_DIR = re.compile(r"^(?P<num>\d{3,})-(?P<slug>[a-z0-9][a-z0-9-]*)$")


class FeatureError(Exception):
    pass


def specs_dir(project: Path) -> Path:
    return project / ".dk" / "specs"


def all_features(project: Path) -> list[str]:
    base = specs_dir(project)
    if not base.is_dir():
        return []
    return sorted(p.name for p in base.iterdir() if p.is_dir() and FEATURE_DIR.match(p.name))


def current_branch(project: Path) -> str | None:
    try:
        out = subprocess.run(["git", "branch", "--show-current"], cwd=project, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout.strip() or None


def resolve(project: Path, name: str | None = None) -> Path:
    """--feature NAME (full name, number, or slug), else the current branch's feature."""
    features = all_features(project)
    if name:
        hits = [f for f in features if f == name or f.split("-", 1)[0] == name.zfill(3) or f.split("-", 1)[1] == name]
        if len(hits) == 1:
            return specs_dir(project) / hits[0]
        raise FeatureError(f"no single feature matches {name!r}; features: {', '.join(features) or 'none'}")
    branch = current_branch(project)
    if branch in features:
        return specs_dir(project) / branch
    raise FeatureError(
        f"branch {branch or '(detached)'} is not a feature branch; pass --feature "
        f"({', '.join(features) or 'no features yet: /dk-specify starts one'})"
    )


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return re.sub(r"-{2,}", "-", slug)[:48].strip("-")


def create(project: Path, short_name: str, *, branch: bool = True) -> dict:
    slug = slugify(short_name)
    if not slug:
        raise FeatureError(f"{short_name!r} has no usable characters for a feature name")
    numbers = [int(f.split("-", 1)[0]) for f in all_features(project)]
    name = f"{(max(numbers) + 1) if numbers else 1:03d}-{slug}"
    directory = specs_dir(project) / name
    if branch:
        out = subprocess.run(["git", "switch", "-c", name], cwd=project, capture_output=True, text=True)
        if out.returncode != 0:
            raise FeatureError(f"could not create branch {name}: {out.stderr.strip()}; nothing was written")
    (directory / "memory").mkdir(parents=True, exist_ok=False)
    current = current_branch(project)
    emit.event("feature.new", f"feature {name}: {directory.relative_to(project)} (branch {current})",
               feature=name, dir=str(directory.relative_to(project)), branch=current)
    return {"feature": name, "dir": str(directory.relative_to(project)), "branch": current}
