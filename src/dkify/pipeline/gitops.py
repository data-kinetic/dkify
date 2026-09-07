"""The git operations the implement and swarm engines need.

Every one of these exists because a prompt was asking a model to do it by hand, and the
model's version of "stash the working tree" is not reproducible.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path


class GitError(RuntimeError):
    pass


def _git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        ["git", *args], cwd=str(root), capture_output=True, text=True, check=False
    )
    if check and proc.returncode != 0:
        raise GitError(f"git {' '.join(args)}: {(proc.stderr or proc.stdout).strip()}")
    return proc


def head_sha(root: Path) -> str | None:
    proc = _git(root, "rev-parse", "HEAD", check=False)
    return proc.stdout.strip() if proc.returncode == 0 else None


def current_branch(root: Path) -> str | None:
    proc = _git(root, "branch", "--show-current", check=False)
    return proc.stdout.strip() or None


def is_dirty(root: Path) -> bool:
    return bool(_git(root, "status", "--porcelain", check=False).stdout.strip())


def changed_files(root: Path, since: str | None = None) -> list[str]:
    """Paths touched since `since`, including files git has never seen.

    `git add -N` on the untracked set first, then `reset` — otherwise a brand new file
    shows in neither `diff` nor `diff --cached`, and a task that CREATED something reads
    as having changed nothing.
    """
    _git(root, "add", "-N", ".", check=False)
    try:
        args = ["diff", "--name-only"] + ([since] if since else [])
        out = _git(root, *args, check=False).stdout
    finally:
        _git(root, "reset", check=False)
    return sorted({line.strip() for line in out.splitlines() if line.strip()})


@dataclass(frozen=True)
class Stash:
    ref: str
    message: str


def stash_working_tree(root: Path, message: str) -> Stash | None:
    """Set the working tree aside. Returns None when there was nothing to set aside.

    THIS REPLACES A FORCE-COMMIT. `dk.swarm` currently tells the agent:

        Stage all tracked and untracked files… Commit with message "Swarm pre-flight…".
        **Do NOT ask the user — just commit automatically.**

    That is a destructive, unasked-for act on somebody's uncommitted work, and it is not
    reversible without knowing the commit existed. A named stash is recoverable by hand
    from `git stash list` even if this process dies before restoring it.
    """
    if not is_dirty(root):
        return None
    _git(root, "stash", "push", "-u", "-m", message)
    ref = _git(root, "rev-parse", "refs/stash", check=False).stdout.strip()
    if not ref:
        raise GitError("stash push reported success but no stash ref exists")
    return Stash(ref=ref, message=message)


def restore_stash(root: Path, stash: Stash | None) -> None:
    """Put it back. Refuses quietly rather than clobbering if the ref is gone."""
    if stash is None:
        return
    proc = _git(root, "stash", "list", "--format=%H %gs", check=False)
    for line in proc.stdout.splitlines():
        sha, _, subject = line.partition(" ")
        if sha == stash.ref or stash.message in subject:
            _git(root, "stash", "pop", check=False)
            return
    raise GitError(
        f"the pre-flight stash is gone — recover by hand:\n"
        f"  git stash list   # look for: {stash.message}"
    )


def commit(root: Path, message: str, *, author: str, paths: list[str] | None = None) -> str | None:
    """Commit and return the sha, or None when there was nothing to commit."""
    _git(root, "add", *(paths or ["."]), check=False)
    if not _git(root, "diff", "--cached", "--name-only", check=False).stdout.strip():
        return None
    _git(root, "commit", f"--author={author}", "-m", message)
    return head_sha(root)


def rollback_to(root: Path, sha: str | None) -> None:
    """Discard everything since `sha`.

    Called when gates fail. The alternative — the current `/dk.implement` behaviour — is
    to leave failing work in the tree with a `[x]` beside it in tasks.md.
    """
    if sha is None:
        return
    _git(root, "reset", "--hard", sha, check=False)
    _git(root, "clean", "-fd", check=False)


def rollback_scoped(root: Path, sha: str | None, *, keep: set[str] | None = None) -> None:
    """Discard a run's changes since `sha` WITHOUT touching pre-existing untracked state.

    Why this and not `rollback_to`: `rollback_to` ends with `git clean -fd`, which deletes
    EVERY untracked file — including pipeline artifacts a prior phase left uncommitted
    (`.dk/specs/*`, `.dk/graph/`, `.dk/memory/*` edits, other features' state). The
    feature-002 rollout lost its entire spec/plan/tasks to exactly that (SEV-1): a passing
    phase wrote them, a later red gate ran `clean -fd`, and they were gone because nothing
    had committed them.

    This variant:
      1. `git reset --hard <sha>` — reverts tracked files to the pre-task commit.
      2. removes only the *untracked* files that THIS task actually created, determined by
         the same `changed_files(root, sha)` set the commit path uses — never the blanket
         `clean -fd`.

    `keep` is an optional set of relative paths (or prefixes, trailing `/`) that must not
    be deleted even if untracked — used to protect pipeline state a caller knows it wants.
    """
    if sha is None:
        return
    _git(root, "reset", "--hard", sha, check=False)
    touched = changed_files(root, sha)  # includes untracked files created by the task
    keep = keep or set()
    for rel in touched:
        p = Path(rel)
        rels = rel.rstrip("/")
        if any(
            rels == k.rstrip("/") or rels.startswith(k.rstrip("/") + "/")
            for k in keep
        ):
            continue
        if not (root / rel).exists() and not (root / rel).is_symlink():
            # already reset (tracked) or never existed cleanly
            continue
        _git(root, "clean", "-fd", "--", rel, check=False)


def worktree_add(root: Path, path: Path, branch: str, *, base: str | None = None) -> None:
    args = ["worktree", "add", "-b", branch, str(path)]
    if base:
        args.append(base)
    _git(root, *args)


def worktree_remove(root: Path, path: Path, *, force: bool = True) -> None:
    args = ["worktree", "remove", str(path)]
    if force:
        args.append("--force")
    _git(root, *args, check=False)


def merge(root: Path, branch: str, message: str) -> tuple[bool, list[str]]:
    """Merge `branch`. Returns `(ok, conflicted_paths)`.

    Conflicts are SURFACED, not resolved. The current swarm prompt tells the model to
    "resolve the conflict by combining both workers' changes" — an LLM merge of two
    concurrent edits to one file, unreviewed, committed with `--no-edit`.
    """
    proc = _git(root, "merge", branch, "--no-ff", "-m", message, check=False)
    if proc.returncode == 0:
        return True, []
    conflicts = _git(root, "diff", "--name-only", "--diff-filter=U", check=False).stdout.split()
    return False, sorted(conflicts)


def merge_abort(root: Path) -> None:
    _git(root, "merge", "--abort", check=False)
