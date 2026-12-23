"""Features: `.dk/specs/NNN-name/`. Finding one never guesses silently — the old CLI
picked the newest directory on main, and work landed in the wrong feature."""

from __future__ import annotations

import re
from pathlib import Path

from dkify import emit, paths
from dkify.paths import current_branch

FEATURE_DIR = re.compile(r"^(?P<num>\d{3,})-(?P<slug>[a-z0-9][a-z0-9-]*)$")
_GROUPS = {"fixtures": re.compile(r"(^|/)(fixtures?|testdata|__fixtures__|__snapshots__|golden)/|\.snap$"),  # where a match was left, by path
           "tests": re.compile(r"(^|/)(tests?|__tests__)/|(^|/)(test_[^/]*|[^/]*_test\.[^/]*|[^/]*\.(test|spec)\.[^/]*)$"),
           "docs": re.compile(r"\.(md|rst|txt|adoc)$|(^|/)docs/")}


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
    recorded by `feature new` / `feature use` (repos without git, or work kept on main), while
    on the branch it was recorded on: after a switch to an unrelated branch it no longer applies."""
    features = all_features(project)
    branch = current_branch(project)
    if branch in features:
        return branch
    if branch and branch.startswith("dkify/wt/") and (lane := lane_feature(project, branch)) in features:
        return lane
    try:
        recorded, _, on = (project / ACTIVE).read_text().strip().partition("\n")
    except OSError:
        return None
    return recorded if recorded in features and (not on or not branch or on.strip() == branch) else None


def lane_feature(worktree: Path, branch: str) -> str | None:
    """A swarm lane's feature. Its branch is dkify/wt/<run>-<task> and its worktree sits at
    <main>/.dk/runs/<run>/worktrees/<task>, so the run's manifest (gitignored, so only in the main
    checkout) is two levels up. One small read: plan-gate runs this inside the 80 ms hook budget."""
    run = branch.removeprefix("dkify/wt/").rsplit("-", 1)[0]
    here = worktree.resolve()
    if here.parent.name != "worktrees" or here.parent.parent.name != run:
        return None
    feature = (paths.json_doc(here.parent.parent / "swarm.json") or {}).get("feature")
    return feature if isinstance(feature, str) else None


def set_active(project: Path, name: str) -> None:
    path = project / ACTIVE
    path.parent.mkdir(parents=True, exist_ok=True)
    branch = current_branch(project)  # the pointer holds on this branch only (a one-line pointer: anywhere)
    path.write_text(name + "\n" + (f"{branch}\n" if branch else ""))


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


# #986: a name is a feature's own only when the WHOLE name is one — `docs/062-log-contract` merely contains a number,
# and counting it held 062 forever after the branch merged.
FEATURE_REF = re.compile(r"^(\d{3,})-[a-z0-9][a-z0-9-]*$")


def brief_number(brief: Path | None) -> int | None:
    """The intent's own number from its frontmatter (#975, #986, #988): one identity for the brief and its feature."""
    if brief is None:
        return None
    try:
        text = brief.read_text(encoding="utf-8")
    except OSError:
        return None
    head = text.split("---", 2)
    if len(head) < 3:
        return None
    found = re.search(r"(?m)^id:\s*\"?(\d{3,})\"?\s*$", head[1])
    return int(found.group(1)) if found else None


def check_brief(brief: Path) -> None:
    """Refuse a brief that `dkify intent check` refuses, naming the same first violation."""
    from dkify import intent

    doc = intent.Document(brief)  # an unreadable path stays an IntentError: exit 2
    found = intent.first_violation(doc)
    if found is not None:
        raise FeatureError(f"{brief}: {found.code}: {found.message} (line {found.line}) — {found.fix}")
    why = intent.closed(doc)  # a `complete` or `superseded` intent takes no new feature (feature 023, FR-009)
    if why is not None:
        raise FeatureError(why)


def taken_numbers(project: Path) -> list[int]:
    """Feature numbers other clones already use (#523, #704): the name of every local and remote-tracking branch,
    the `.dk/specs/NNN-*` directories in the tree of each of those refs and of the remote's live branches
    (`git ls-remote`; one whose commit is not in this clone cannot be read, and is named). Offline, it says so."""
    if paths.git_root(project) is None:
        return []
    refs = (paths.git(project, "for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes") or "").split()
    names = [r.split("/", 2)[-1] for r in refs]
    remote = paths.git(project, "ls-remote", "--heads", "origin", timeout=10)
    if remote is None and (paths.git(project, "remote") or "").strip():
        emit.warn("could not list origin's branches; the feature number was checked against this clone only")
    for line in (remote or "").splitlines():
        sha, _, ref = line.partition("\t")
        names.append(ref.removeprefix("refs/heads/"))
        if paths.git(project, "cat-file", "-e", f"{sha}^{{commit}}") is None:
            emit.warn(f"origin's branch {ref.removeprefix('refs/heads/')} is not fetched; its specs could not be read for the feature number")
        else:
            refs.append(sha)
    for ref in dict.fromkeys(refs):
        names += (paths.git(project, "ls-tree", "--name-only", f"{ref}:.dk/specs") or "").split()
    return [int(m[1]) for n in names if (m := FEATURE_REF.match(n))]


def create(project: Path, short_name: str, *, branch: bool = True, brief: Path | None = None) -> dict:
    """Write the feature directory. With a brief, the intent must pass `dkify intent check` first.

    The gate lives here because every planning run calls this: `/dk-auto` and `/dk-specify` both create the feature
    before reading the brief, so a brief that fails its shape check never gets a directory to be planned into.
    """
    if brief is not None:
        check_brief(brief)
    slug = slugify(short_name)
    if not slug:
        raise FeatureError(f"{short_name!r} has no usable characters for a feature name")
    existing_dirs = [int(f.split("-", 1)[0]) for f in all_features(project)]
    numbers = existing_dirs + taken_numbers(project)
    wanted = brief_number(brief)
    cur_branch = current_branch(project)
    reuse_branch = False
    if wanted is not None and wanted not in existing_dirs and cur_branch and (m := FEATURE_REF.match(cur_branch)) and int(m[1]) == wanted:
        name = cur_branch
        reuse_branch = True
    elif wanted is not None and wanted not in numbers:
        name = f"{wanted:03d}-{slug}"  # the feature is the intent's work: it carries the intent's number (#975, #988)
    else:
        if wanted is not None:
            emit.warn(f"{brief} is intent {wanted}, and {wanted:03d} is already a feature number here: "
                      f"allocating the next free one")
        name = f"{(max(numbers) + 1) if numbers else 1:03d}-{slug}"
    directory = specs_dir(project) / name
    if branch and paths.git_root(project) is None:
        emit.warn(f"{project} is not a git repository: creating {name} without a branch "
                  f"(it is recorded as the active feature instead)")
        branch = False
    if branch and not reuse_branch:  # its own session (`dkify.proc`): a post-checkout hook ends with it on a signal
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


def rename(project: Path, old: str, new: str) -> dict:
    """`feature rename <old> <new>` (#705): <new> is `NNN-slug` (renumber or rename) or a slug (keep the number).
    Moves the directory and rewrites the references in its own markdown. `.dk/runs/tasks.jsonl` keeps its history and
    gains each task's latest attempt under <new> (`_carry`); a checkout that took the move only carries its records."""
    import os

    if FEATURE_DIR.match(old) and not (specs_dir(project) / old).exists() and new in all_features(project):
        _rename_idle(project, old)
        carried = _carry(project, old, new)[0]
        return {"feature": new, "old": old, "carried": carried, "moved": False}
    src = resolve(project, old)
    name = src.name
    if new.isdigit():  # a number keeps the slug
        new = f"{int(new):03d}-{name.split('-', 1)[1]}"
    elif not FEATURE_DIR.match(new):
        slug = slugify(new)
        if not slug:
            raise FeatureError(f"{new!r} is not a feature name (NNN-slug) or a slug")
        new = f"{name.split('-', 1)[0]}-{slug}"
    dst = specs_dir(project) / new
    if new == name or dst.exists():
        raise FeatureError(f"{new} {'is the current name' if new == name else 'already exists'}; nothing was moved")
    if (n := int(new.split("-", 1)[0])) != int(name.split("-", 1)[0]) and n in (held := [int(f.split("-", 1)[0]) for f in all_features(project)] + taken_numbers(project)):
        raise FeatureError(f"number {n:03d} is taken (a branch, the specs on a branch, or another worktree use it); the next free number is {max(held) + 1:03d}")
    _rename_idle(project, name)
    rel = src.relative_to(project)
    tracked = bool(paths.git(project, "ls-files", "--", str(rel)))
    if tracked:
        if paths.git(project, "mv", str(rel), str(dst.relative_to(project))) is None:
            raise FeatureError(f"git mv {rel} failed; nothing was moved")
    else:
        os.replace(src, dst)
    emit.event("feature.rename", f"moved {rel} to {dst.relative_to(project)}", old=name, feature=new)
    old_dir, new_dir = f".dk/specs/{name}/", f".dk/specs/{new}/"
    rewritten = []
    for md in sorted(dst.rglob("*.md")):
        text = md.read_text()
        out = re.sub(r"^(\*\*Feature\*\*:\s*`?)" + re.escape(name) + r"\b", lambda m: m[1] + new, text, flags=re.M)
        out = re.sub(r"\A(#[^\n]*?)" + re.escape(name) + r"\b", lambda m: m[1] + new, out)
        out = re.sub(r"^(\*\*Feature dir\*\*:\s*`?)" + re.escape(old_dir.rstrip("/")), lambda m: m[1] + new_dir.rstrip("/"), out, flags=re.M)
        out = out.replace(old_dir, new_dir)
        if out != text:
            tmp = md.with_name(md.name + ".tmp")
            tmp.write_text(out)
            os.replace(tmp, md)
            rewritten.append(str(md.relative_to(project)))
            emit.event("feature.rewrite", f"rewrote references in {rewritten[-1]}", file=rewritten[-1])
    carried, pointed = _carry(project, name, new)
    hits = (paths.git(project, "grep", "-n", "-I", "-i", "-F", "--untracked", "-e", name, "-e", f"feature {name.split('-', 1)[0]}", ok=(0, 1)) or "").splitlines()
    matches = {g: [] for g in (*_GROUPS, "code")}
    for path, line, text in (h.split(":", 2) for h in hits):
        matches[next((g for g, p in _GROUPS.items() if p.search(path)), "code")].append({"path": path, "line": int(line), "text": text.strip()})
    branch = current_branch(project)
    commit_paths = f"{rel} {dst.relative_to(project)}" if tracked else str(dst.relative_to(project))
    commands = ([] if tracked else [f"git add -- {commit_paths}"]) + [f'git commit -m "docs({new}): rename feature {name} to {new}" -- {commit_paths}', *([f"git switch -c {new}", f"git push -u origin {new}"] if branch else [])]
    return {"feature": new, "old": name, "dir": str(dst.relative_to(project)), "rewritten": rewritten, "carried": carried,
            "active": pointed, "matches": matches, "branch": branch, "commands": commands,
            "note": f"history in .dk/runs/tasks.jsonl keeps {name}; each task's latest attempt was carried to {new} ({carried})"}


def _rename_idle(project: Path, name: str) -> None:
    from dkify import swarm, taskrun

    if busy := [t for t, snap in taskrun.open_tasks(project).items() if snap.get("feature") == name]:
        raise FeatureError(f"{', '.join(busy)} is open on {name}; verify or abandon it first")
    if m := next((m for m in swarm.manifests(project) if m.get("feature") == name and m.get("status") in ("prepared", "unverified")), None):
        raise FeatureError(f"swarm run {m['run']} is open on {name}; merge or abort it first")


def _carry(project: Path, old: str, new: str) -> tuple[int, bool]:
    """This checkout's records follow a rename, append-only: each task's latest attempt under <old>, unless it has one under
    <new>, is appended under <new> with `renamed_from`; the active feature follows a recorded <old> or the branch <old>."""
    from dkify import runlog

    have = runlog.latest_by_task(project, new)
    carried = [runlog.record_attempt(project, **{**line, "feature": new, "renamed_from": old})
               for task, line in runlog.latest_by_task(project, old).items() if task not in have]
    try:
        pointed = (project / ACTIVE).read_text().partition("\n")[0].strip() == old
    except OSError:
        pointed = False
    if pointed := pointed or current_branch(project) == old:
        set_active(project, new)
        emit.event("feature.use", f"active feature: {new}", feature=new)
    return len(carried), pointed
