"""Where things live, and the ONE resolution rule for shared files.

    <project>/.dk/overrides/<rel>   the repo's own copy        (wins)
    ~/.dk/overrides/<rel>           this machine's copy
    ~/.dk/share/<rel>               the central copy `dkify setup` writes
    <package>/share/<rel>           what this dkify ships with
"""

from __future__ import annotations

import functools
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


@functools.cache
def connection_root(project: Path) -> Path:
    """Where `project`'s DK-OS connection lives (its marker, `.dk/runs/ops/`, is read there and never copied):
    the project itself, or in a git worktree the same place in the main checkout, the parent of
    `git rev-parse --path-format=absolute --git-common-dir` (the contract dkify-ops keeps too). Anything else is
    its own: a submodule or a separate git dir (not a worktree: no `commondir`), a worktree of a bare repository
    (no main checkout). Read from disk as git does (`.git` names the worktree's git dir, its `commondir` the
    shared one): a git call costs ~5 ms of a hook's 80."""
    top = next((d for d in (project, *project.parents) if (d / ".git").exists()), None)
    try:
        if top is None or (top / ".git").is_dir():
            return project
        gitdir = (top / (top / ".git").read_text().strip().removeprefix("gitdir: ")).resolve()
        common = (gitdir / (gitdir / "commondir").read_text().strip()).resolve()
    except OSError:
        return project
    return common.parent / project.relative_to(top) if common.name == ".git" else project


def legacy_3x(root: Path) -> str | None:
    """What to do with `root`'s dkify 3.x remains, or None. `dkify adopt` takes a .dk/manifest.json beside a 3.x
    .dk/config.yaml (or a hand-written .dk/config.toml): init over one makes #608's hybrid. A manifest alone has
    nothing for adopt to read, so it is named as the stray it is."""
    dk = root / ".dk"
    if not (dk / "manifest.json").is_file():
        return None
    if (dk / "config.yaml").is_file() or (dk / "config.toml").is_file():
        return (f"{root} has a dkify 3.x install (.dk/manifest.json): run `dkify adopt` there "
                "(`--dry-run` lists every change first; see UPGRADING.md)")
    return (f"{root}/.dk/manifest.json is a stray dkify 3.x manifest, with no .dk/config.yaml for `dkify adopt` to "
            "read: remove it (`rm .dk/manifest.json`), then run `dkify init`")


def no_project() -> str:
    """Why this is no dkify project, and what to run: what legacy_3x says inside dkify 3.x remains, else `dkify init`."""
    here = Path.cwd().resolve()
    why = next((w for d in (here, *here.parents) if (w := legacy_3x(d))), None)
    return "not inside a dkify project (no .dk/config.toml); " + (why or "run `dkify init`")


def require_project() -> Path:
    """The project this command runs in, or exit 2 after saying how to make one."""
    if (project := find_project()) is None:
        from dkify import emit

        emit.event("error", no_project(), log=False)
        raise SystemExit(2)
    return project


def git(root: Path, *args: str, ok: tuple[int, ...] = (0,), timeout: float = 30, input: str | None = None) -> str | None:
    """`git <args>` stdout, or None when git is missing, times out or exits outside `ok`. `input` is stdin."""
    try:
        out = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=timeout, input=input)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout if out.returncode in ok else None


def git_root(start: Path) -> Path | None:
    out = git(start, "rev-parse", "--show-toplevel", timeout=10)
    return Path(out.strip()) if out else None


def git_file(root: Path, rel: str) -> str | None:
    """`<git dir>/<rel>` read from disk ('' when absent; refs/ and packed-refs from the common dir), or
    None when git must be asked: root is not a checkout's top, GIT_DIR is set, or refs are a reftable.
    The plan-gate hook reads HEAD and refs this way because each git call costs ~9 ms of its 80."""
    dot = root / ".git"
    try:
        gitdir = dot if dot.is_dir() else (root / dot.read_text().strip().removeprefix("gitdir: ")).resolve()
        common = (gitdir / (gitdir / "commondir").read_text().strip()).resolve() if (gitdir / "commondir").is_file() else gitdir
        if "GIT_DIR" in os.environ or not (gitdir / "HEAD").is_file() or (common / "reftable").exists():
            return None
        path = (gitdir if rel == "HEAD" else common) / rel
        return path.read_text() if path.is_file() else ""
    except OSError:
        return None


def current_branch(root: Path) -> str | None:
    head = git_file(root, "HEAD")
    if head is not None:
        return head.strip().removeprefix("ref: refs/heads/") if head.startswith("ref: refs/heads/") else None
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


def data(name: str) -> dict:
    """share/data/<name>.json as shipped, never overridden: the [NOLOG] secret list is nobody's to replace."""
    import json

    return json.loads((PACKAGE_SHARE / "data" / f"{name}.json").read_text(encoding="utf-8"))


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
