"""Features: `.dk/specs/NNN-name/`. Finding one never guesses silently — the old CLI
picked the newest directory on main, and work landed in the wrong feature."""

from __future__ import annotations

import re
from pathlib import Path

from dkify import emit, paths
from dkify.paths import current_branch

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


ACTIVE = ".dk/runs/active-feature"  # set by `feature new` / `feature use`; gitignored, per checkout


def active(project: Path) -> str | None:
    """The feature this checkout is working on: its branch if that is a feature, else the one
    recorded by `feature new` / `feature use` (repos without git, or work kept on main)."""
    features = all_features(project)
    branch = current_branch(project)
    if branch in features:
        return branch
    if branch and branch.startswith("dkify/wt/") and (lane := lane_feature(project, branch)) in features:
        return lane
    try:
        recorded = (project / ACTIVE).read_text().strip()
    except OSError:
        return None
    return recorded if recorded in features else None


def lane_feature(worktree: Path, branch: str) -> str | None:
    """A swarm lane's feature. Its branch is dkify/wt/<run>-<task> and its worktree sits at
    <main>/.dk/runs/<run>/worktrees/<task>, so the run's manifest (gitignored, so only in the main
    checkout) is two levels up. One small read: plan-gate runs this inside the 80 ms hook budget."""
    import json

    run = branch.removeprefix("dkify/wt/").rsplit("-", 1)[0]
    here = worktree.resolve()
    if here.parent.name != "worktrees" or here.parent.parent.name != run:
        return None
    try:
        feature = json.loads((here.parent.parent / "swarm.json").read_text()).get("feature")
    except (OSError, ValueError, AttributeError):
        return None
    return feature if isinstance(feature, str) else None


def set_active(project: Path, name: str) -> None:
    path = project / ACTIVE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(name + "\n")


def resolve(project: Path, name: str | None = None) -> Path:
    """--feature NAME (full name, number, or slug), else the active feature (branch, then the
    one `feature new` / `feature use` recorded). Never the newest directory by guesswork."""
    features = all_features(project)
    if name:
        hits = [f for f in features if f == name or f.split("-", 1)[0] == name.zfill(3) or f.split("-", 1)[1] == name]
        if len(hits) == 1:
            return specs_dir(project) / hits[0]
        raise FeatureError(f"no single feature matches {name!r}; features: {', '.join(features) or 'none'}")
    found = active(project)
    if found:
        return specs_dir(project) / found
    branch = current_branch(project)
    raise FeatureError(
        f"{'branch ' + branch + ' is not a feature branch' if branch else 'no feature branch (or no git)'} "
        f"and no active feature is recorded; run `dkify feature use <name>` or pass --feature "
        f"({', '.join(features) or 'no features yet: /dk-specify starts one'})"
    )


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return re.sub(r"-{2,}", "-", slug)[:48].strip("-")


FEATURE_REF = re.compile(r"(?:^|/)(\d{3})-[a-z0-9]")


def taken_numbers(project: Path) -> list[int]:
    """Feature numbers other clones already use (#523): every local and remote-tracking branch, the remote's
    live branches (`git ls-remote`), and the specs on the remote's default branch. Offline, it says so."""
    if paths.git_root(project) is None:
        return []
    names = (paths.git(project, "for-each-ref", "--format=%(refname:short)", "refs/heads", "refs/remotes") or "").split()
    remote = paths.git(project, "ls-remote", "--heads", "origin", timeout=10)
    if remote is None and (paths.git(project, "remote") or "").strip():
        emit.warn("could not list origin's branches; the feature number was checked against this clone only")
    names += [line.rsplit("refs/heads/", 1)[-1] for line in (remote or "").splitlines()]
    names += (paths.git(project, "ls-tree", "--name-only", "refs/remotes/origin/HEAD:.dk/specs") or "").split()
    return [int(m[1]) for n in names if (m := FEATURE_REF.search(n))]


def create(project: Path, short_name: str, *, branch: bool = True) -> dict:
    slug = slugify(short_name)
    if not slug:
        raise FeatureError(f"{short_name!r} has no usable characters for a feature name")
    numbers = [int(f.split("-", 1)[0]) for f in all_features(project)] + taken_numbers(project)
    name = f"{(max(numbers) + 1) if numbers else 1:03d}-{slug}"
    directory = specs_dir(project) / name
    if branch and paths.git_root(project) is None:
        emit.warn(f"{project} is not a git repository: creating {name} without a branch "
                  f"(it is recorded as the active feature instead)")
        branch = False
    if branch:  # its own session (`dkify.proc`): a post-checkout hook ends with it on a signal
        from dkify import proc

        code, _, err, _ = proc.run(["git", "switch", "-c", name], cwd=project, watchdog=False)
        if code != 0:
            raise FeatureError(f"could not create branch {name}: {err.decode(errors='replace').strip()}; "
                               "nothing was written")
    (directory / "memory").mkdir(parents=True, exist_ok=False)
    set_active(project, name)
    current = current_branch(project) if branch else None
    where = f"branch {current}" if current else "no branch; recorded as the active feature"
    emit.event("feature.new", f"feature {name}: {directory.relative_to(project)} ({where})",
               feature=name, dir=str(directory.relative_to(project)), branch=current)
    return {"feature": name, "dir": str(directory.relative_to(project)), "branch": current}
