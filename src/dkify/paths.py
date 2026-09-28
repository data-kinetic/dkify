"""Where things live, and the ONE resolution rule for shared files.

    <project>/.dk/overrides/<rel>   the repo's own copy        (wins)
    ~/.dk/overrides/<rel>           this machine's copy
    ~/.dk/share/<rel>               the central copy `dkify setup` writes
    <package>/share/<rel>           what this dkify ships with
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

PACKAGE_SHARE = Path(__file__).with_name("share")


def dk_home() -> Path:
    return Path(os.environ.get("DKIFY_HOME") or Path.home() / ".dk")


def central_share() -> Path:
    return dk_home() / "share"


def find_project(start: Path | None = None) -> Path | None:
    """The nearest ancestor holding `.dk/config.toml`, else None."""
    here = (start or Path.cwd()).resolve()
    for candidate in (here, *here.parents):
        if (candidate / ".dk" / "config.toml").is_file():
            return candidate
    return None


def git(root: Path, *args: str, ok: tuple[int, ...] = (0,), timeout: float = 30) -> str | None:
    """`git <args>` stdout, or None when git is missing, times out or exits outside `ok`."""
    try:
        out = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout if out.returncode in ok else None


def git_root(start: Path) -> Path | None:
    out = git(start, "rev-parse", "--show-toplevel", timeout=10)
    return Path(out.strip()) if out else None


def default_branch(root: Path) -> str | None:
    """origin/HEAD, else the first of main, master, origin/main, origin/master that exists."""
    head = git(root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    if head and head.strip():
        return head.strip()
    for name in ("main", "master", "origin/main", "origin/master"):
        if git(root, "rev-parse", "--verify", "--quiet", name) is not None:
            return name
    return None


def current_branch(root: Path) -> str | None:
    return (git(root, "branch", "--show-current", timeout=5) or "").strip() or None


def layers(project: Path | None) -> list[tuple[str, Path]]:
    """Shared-file layers, highest precedence first, as (label, root)."""
    found = []
    if project is not None:
        found.append(("project", project / ".dk" / "overrides"))
    found.append(("machine", dk_home() / "overrides"))
    found.append(("central", central_share()))
    found.append(("packaged", PACKAGE_SHARE))
    return found


def resolve(rel: str, project: Path | None) -> tuple[str, Path] | None:
    """Resolve one shared file. Returns (layer label, path) or None if nothing provides it."""
    for label, root in layers(project):
        path = root / rel
        if path.is_file():
            return label, path
    return None


def list_shared(subdir: str, project: Path | None, suffix: str = "") -> dict[str, tuple[str, Path]]:
    """Every file under `subdir` across all layers, resolved: name -> (layer, path)."""
    merged: dict[str, tuple[str, Path]] = {}
    for label, root in reversed(layers(project)):  # lowest first, so higher layers overwrite
        base = root / subdir
        if not base.is_dir():
            continue
        for path in sorted(base.iterdir()):
            if path.is_file() and path.name.endswith(suffix) and not path.name.startswith("."):
                merged[path.name] = (label, path)
    return merged
