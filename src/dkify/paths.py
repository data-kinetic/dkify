"""Where things live, and the ONE resolution rule for shared files.

    <project>/.dk/overrides/<rel>   the repo's own copy        (wins)
    ~/.dk/overrides/<rel>           this machine's copy
    ~/.dk/share/<rel>               the central copy `dkify setup` writes
    <package>/share/<rel>           what this dkify ships with
"""

from __future__ import annotations

import functools
import json
import os
import subprocess
from pathlib import Path

SHARE_RECEIPT = ".dkify-share.json"

PACKAGE_SHARE = Path(__file__).with_name("share")


def dk_home() -> Path:
    return Path(os.environ.get("DKIFY_HOME") or Path.home() / ".dk")


def central_share() -> Path:
    return dk_home() / "share"


def find_project(start: Path | None = None) -> Path | None:
    """The nearest ancestor holding `.dk/config.toml`, else None. dkify's home is never a project: under `~`, the
    machine config `~/.dk/config.toml` would otherwise make `~` one (#855)."""
    here = (start or Path.cwd()).resolve()
    home = dk_home().resolve()
    for candidate in (here, *here.parents):
        if (candidate / ".dk" / "config.toml").is_file() and candidate / ".dk" != home:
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


def live_3x(root: Path) -> bool:
    """True when `root` holds a dkify 3.x install: .dk/manifest.json parses as a JSON object carrying 3.x's install
    record (`dkify_version` and an `entries` map). The filename alone proves nothing: an app may own that path (#733)."""
    try:
        doc = json.loads((root / ".dk" / "manifest.json").read_text())
    except (OSError, ValueError):
        return False
    return isinstance(doc, dict) and "dkify_version" in doc and isinstance(doc.get("entries"), dict)


def legacy_3x(root: Path) -> str | None:
    """What to do with `root`'s dkify 3.x remains, or None. Init or sync over a live 3.x install makes #608's hybrid;
    `dkify adopt` is retired (3.9), so the way out is UPGRADING.md's."""
    if not live_3x(root):
        return None
    return (f"{root} has a dkify 3.x install (.dk/manifest.json): migrate it first, see UPGRADING.md "
            "(`python3 scripts/archive/adopt_3x.py` in a dkify checkout)")


def harness_base(project: Path) -> Path:
    """Where app harnesses live: `harness/` (the default, created on demand), or a repo's existing
    `harnesses/` (the marketplace layout: `harnesses/<category>/harness.yaml`)."""
    single = project / "harness"
    if single.is_dir():
        return single
    many = project / "harnesses"
    return many if many.is_dir() else single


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


def git(root: Path, *args: str, ok: tuple[int, ...] = (0,), timeout: float = 30) -> str | None:
    """`git <args>` stdout, or None when git is missing, times out or exits outside `ok`."""
    try:
        out = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=timeout)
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


_CENTRAL_OK: dict[Path, bool] = {}


def central_current() -> bool:
    """Cheap per-process build identity check; content ownership is checked only during upgrade."""
    from dkify import __version__, build_receipt

    root = central_share()
    if root not in _CENTRAL_OK:
        try:
            current = (root / "VERSION").read_text().strip() == __version__
            build = build_receipt()
            if build is not None:
                share = share_receipt(root)
                current = current and bool(build) and share is not None and all((
                    share["version"] == __version__, share["commit"] == build.get("sha"),
                    share.get("repository") == build.get("repository")))
            _CENTRAL_OK[root] = current
        except OSError:
            _CENTRAL_OK[root] = False
    return _CENTRAL_OK[root]


def share_receipt(root: Path) -> dict | None:
    """Read identity only; a valid receipt is not proof that the content remains owned."""
    try:
        receipt = root / SHARE_RECEIPT
        if root.is_symlink() or receipt.is_symlink() or not receipt.is_file() or receipt.stat().st_nlink != 1:
            return None
        value = json.loads(receipt.read_text())
        digest, commit = value["content_digest"], value["commit"]
        if (value["schema"] == "dk.share.v1" and isinstance(value["version"], str)
                and (commit is None or isinstance(commit, str) and len(commit) == 40
                     and all(c in "0123456789abcdef" for c in commit))
                and isinstance(digest, str) and digest.startswith("sha256:") and len(digest) == 71
                and all(c in "0123456789abcdef" for c in digest[7:])
                and (value.get("repository") is None or isinstance(value["repository"], str))):
            return value
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def layers(project: Path | None) -> list[tuple[str, Path]]:
    """Shared-file layers, highest precedence first, as (label, root). A stale central share is skipped."""
    found = []
    if project is not None:
        found.append(("project", project / ".dk" / "overrides"))
    found.append(("machine", dk_home() / "overrides"))
    found += [("central", central_share())] if central_current() else []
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


def json_doc(path: Path, schema: str | None = None) -> dict | None:
    """A JSON object file, or None when it is absent, malformed or of another schema."""
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and (schema is None or doc.get("schema") == schema) else None
