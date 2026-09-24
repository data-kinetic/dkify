"""Ephemeral git worktrees for [P]-task isolation (FR-026)."""

from __future__ import annotations

import re
import shutil
import subprocess
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from dkd.envscrub import project_env


def _run(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        args, cwd=cwd, capture_output=True, text=True, check=False,
        env=project_env(),  # project-side git: hooks (post-checkout, …) are project code
    )


#: Serializes every command that changes git's worktree admin (`.git/worktrees/`) or lists
#: it, across the threads of a `--parallel` wave. git builds a new worktree's admin dir in
#: steps (mkdir, then `gitdir`, `commondir`, `HEAD`, …), and any command that enumerates
#: worktrees reads every sibling's files: another `worktree add` (the branch must not be
#: checked out elsewhere), `worktree move`/`remove`, a `checkout` or `rebase` of a branch.
#: One that lands on a half-built sibling dies with
#: `fatal: failed to read .git/worktrees/<id>/commondir: Success` (an empty read).
#: `_run_wave_parallel` creates every task's worktree at once, one per thread, so the
#: wave itself raced; the engine's swarm prepares its worktrees serially for this reason.
#: Re-entrant, so a holder may call another helper that takes it.
_ADMIN_LOCK = threading.RLock()


def _failure(what: str, proc: subprocess.CompletedProcess[str]) -> str:
    """`what`, git's exit code and its decisive line, then its whole stdout and stderr.

    `git worktree add` prints "Preparing worktree (new branch …)" to stderr BEFORE the
    fatal line that says what went wrong, and a one-line summary of the error (pytest's
    short summary, a log line) showed only that. So the first line carries git's last
    `fatal:`/`error:` line, and nothing git said is dropped below it.
    """
    lines = [ln.strip() for ln in f"{proc.stdout}\n{proc.stderr}".splitlines() if ln.strip()]
    decisive = next((ln for ln in reversed(lines) if ln.startswith(("fatal:", "error:"))),
                    lines[-1] if lines else "")
    head = f"{what} (exit {proc.returncode})" + (f": {decisive}" if decisive else "")
    return head + ("\n" + "\n".join(lines) if len(lines) > 1 else "")


@dataclass(frozen=True)
class Worktree:
    path: Path
    branch: str
    parent_branch: str


def create_worktree(
    repo_root: Path, *, run_id: str, parent_branch: str | None = None
) -> Worktree:
    """Create a new worktree at .dk/telemetry/worktrees/<run_id>/ on a fresh branch."""
    base = repo_root / ".dk" / "telemetry" / "worktrees" / run_id
    base.parent.mkdir(parents=True, exist_ok=True)
    if base.exists():
        raise RuntimeError(f"worktree path already exists: {base}")
    parent = parent_branch or _current_branch(repo_root)
    branch = f"dkd/wt/{run_id}"
    with _ADMIN_LOCK:
        proc = _run(
            ["git", "worktree", "add", "-b", branch, str(base), parent],
            cwd=repo_root,
        )
    if proc.returncode != 0:
        raise RuntimeError(_failure("git worktree add failed", proc))
    return Worktree(path=base, branch=branch, parent_branch=parent)


def remove_worktree(repo_root: Path, wt: Worktree, *, force: bool = False) -> None:
    args = ["git", "worktree", "remove", str(wt.path)]
    if force:
        args.insert(3, "--force")
    with _ADMIN_LOCK:
        proc = _run(args, cwd=repo_root)
        if proc.returncode != 0 and force:
            # last-ditch: drop the directory and prune.
            if wt.path.exists():
                shutil.rmtree(wt.path, ignore_errors=True)
            _run(["git", "worktree", "prune"], cwd=repo_root)


def discard_worktree(repo_root: Path, wt: Worktree) -> None:
    """Drop an unfinished worktree that carries nothing worth keeping: remove its
    directory/admin entry (forced — an interrupted attempt may have left git mid-op)
    and delete its throwaway `dkd/wt/*` branch. Never raises for the branch delete: the
    worktree is already gone either way, and a stray branch is a much smaller problem
    than turning cleanup into a crash."""
    remove_worktree(repo_root, wt, force=True)
    with _ADMIN_LOCK:
        _run(["git", "branch", "-D", wt.branch], cwd=repo_root)


def worktree_has_changes(wt: Worktree) -> bool:
    """True if `wt` carries anything worth preserving: an uncommitted change in its
    working tree beyond dkd's own pipeline-owned paths (`.dk/runs/`, `.dk/telemetry/`,
    … — the same exclusion `commit_attempt` applies), OR a commit already made on its
    branch that its parent doesn't have.

    The commit check matters on its own: a task that committed and was then interrupted
    before merge-back has a perfectly clean working tree (nothing to stage) but real,
    already-committed work sitting only on `wt.branch` — reading that as "no changes"
    would make a caller `git branch -D` it right out from under the attempt.
    """
    status = _run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=wt.path)
    owned = [p.rstrip("/") for p in _pipeline_paths()]
    for line in status.stdout.splitlines():
        path = line[3:].strip().strip('"')
        if " -> " in path:  # rename: "R  old -> new"
            path = path.split(" -> ", 1)[1]
        if not any(path == p or path.startswith(p + "/") for p in owned):
            return True
    ahead = _run(["git", "rev-list", "--count", f"{wt.parent_branch}..{wt.branch}"], cwd=wt.path)
    try:
        return int(ahead.stdout.strip() or "0") > 0
    except ValueError:
        return False


def merge_back(
    repo_root: Path, wt: Worktree, *, allow_ff_only: bool = True
) -> str:
    """Land wt.branch on wt.parent_branch: rebase, then fast-forward. Returns the landed
    tip (the rebased task commit).

    The task branch is rebased onto the parent's CURRENT tip inside the dkd-owned task
    worktree, never in the user's checkout; main then only fast-forwards. History stays
    linear, no merge is built in the user's tree, and a fast-forward carries the user's
    unrelated staged changes through untouched. Every task of a wave branches from the
    same tip, so without the rebase all but the first needed a merge. A rebase conflict
    is aborted — the branch is left exactly as it was — and raised with git's output.
    """
    with _ADMIN_LOCK:  # checkout and rebase list the worktrees (see _ADMIN_LOCK)
        _run(["git", "checkout", wt.parent_branch], cwd=repo_root)
        tip = _run(["git", "rev-parse", wt.parent_branch], cwd=repo_root).stdout.strip()
        if allow_ff_only and tip:
            rebase = _run(["git", "rebase", tip], cwd=wt.path)
            if rebase.returncode != 0:
                _run(["git", "rebase", "--abort"], cwd=wt.path)
                raise RuntimeError(
                    f"merge_back: rebasing {wt.branch} onto {wt.parent_branch} conflicted "
                    f"(aborted, branch unchanged):\n{rebase.stdout.strip()}\n"
                    f"{rebase.stderr.strip()}")
        args = ["git", "merge"]
        if allow_ff_only:
            args.append("--ff-only")
        args.append(wt.branch)
        proc = _run(args, cwd=repo_root)
        if proc.returncode != 0:
            raise RuntimeError(
                f"merge_back failed:\n{proc.stdout.strip()}\n{proc.stderr.strip()}")
    return _run(["git", "rev-parse", wt.branch], cwd=repo_root).stdout.strip()


#: Fallbacks for a dkd without dkify installed; with dkify, `dkify.attribution` (the
#: project's `attribution.md`) and `PIPELINE_PATHS` are the source of truth.
_DEFAULT_IDENTITY = "Dkify by Data Kinetic <dkify@datakinetic.com>"
_DEFAULT_TRAILER = "Buy the ticket. Take the ride.\n\nCo-Authored-By: Dkify <dkify@datakinetic.com>"
_DEFAULT_PIPELINE_PATHS = (
    ".dk/runs/", ".dk/telemetry/", ".dk/specs/", ".dk/graph/", ".dk/memory/",
    ".dk/plans/", ".dk/bugs/", ".dk/packs/", ".dk/gates.yaml",
)


def _attribution(repo_root: Path) -> tuple[str, str]:
    try:
        from dkify import attribution

        return attribution.identity(repo_root), attribution.trailer(repo_root)
    except ImportError:
        return _DEFAULT_IDENTITY, _DEFAULT_TRAILER


def _pipeline_paths() -> tuple[str, ...]:
    try:
        from dkify.pipeline.implement import PIPELINE_PATHS
    except ImportError:
        return _DEFAULT_PIPELINE_PATHS
    return tuple(sorted(PIPELINE_PATHS))


def commit_attempt(repo_root: Path, wt: Worktree, run_id: str) -> str | None:
    """Commit everything the attempt left in `wt` onto its `dkd/wt/*` branch.

    Pipeline-owned paths are left out. Author AND committer are the pipeline identity
    (`-c user.*`, so a repo without a configured identity still preserves), and hooks
    are skipped: this is a forensic snapshot of rejected work on a throwaway branch, and
    a lint hook refusing broken work would lose the very thing being preserved. Returns
    the new commit's sha, or None when there was nothing to commit.
    """
    identity, trailer = _attribution(repo_root)
    m = re.fullmatch(r"\s*(?P<name>.*?)\s*<(?P<email>[^>]*)>\s*", identity)
    name, email = (m.group("name"), m.group("email")) if m else (identity, "")
    add = _run(["git", "add", "-A", "--", "."], cwd=wt.path)
    if add.returncode != 0:
        raise RuntimeError(_failure(f"git add failed while preserving {run_id}", add))
    # Then unstage pipeline-owned paths. Not `:(exclude)` pathspecs on the add: naming an
    # ignored path there (`.dk/runs` usually is) makes the whole `git add` fail.
    owned = [p.rstrip("/") for p in _pipeline_paths()]
    _run(["git", "reset", "-q", "--", *owned], cwd=wt.path)
    staged = _run(["git", "diff", "--cached", "--name-only"], cwd=wt.path)
    if not staged.stdout.strip():
        return None
    message = (f"dkd: preserve rejected attempt {run_id}\n\n"
               f"Work retained for review or `dkify implement recover`; never merged.\n\n"
               f"Run-Id: {run_id}\n\n{trailer}\n")
    proc = _run(["git", "-c", f"user.name={name}", "-c", f"user.email={email}",
                 "commit", "--no-verify", f"--author={identity}", "-m", message], cwd=wt.path)
    if proc.returncode != 0:
        raise RuntimeError(_failure(f"git commit failed while preserving {run_id}", proc))
    return _run(["git", "rev-parse", "HEAD"], cwd=wt.path).stdout.strip() or None


def preserve_rejected(repo_root: Path, wt: Worktree, run_id: str) -> Path:
    """Keep a rejected worktree as a VALID worktree under .dk/telemetry/runs/<run_id>/rejected/.

    The attempt's work is first committed onto its `dkd/wt/*` branch (`commit_attempt`),
    so the branch — not loose files — is the durable copy. The directory is then moved
    with `git worktree move`, which keeps git's admin metadata consistent. The old
    `shutil.move` + `git worktree prune` left a `.git` file pointing at a pruned admin
    dir: `git status` failed in the preserved copy and the branch had no commits (DK-OS-v3).

    If the move itself fails (a locked worktree, submodules), the worktree stays
    registered where it is and that path is returned. Never raises for a failed commit
    either: the files are still on disk, and preservation must not turn a rejection into
    a crash.
    """
    try:
        commit_attempt(repo_root, wt, run_id)
    except RuntimeError as exc:
        import sys
        sys.stderr.write(f"dkd: {exc}; the work is left uncommitted in {wt.path}\n")
    target = repo_root / ".dk" / "telemetry" / "runs" / run_id / "rejected"
    target.parent.mkdir(parents=True, exist_ok=True)
    with _ADMIN_LOCK:
        if target.exists():
            _run(["git", "worktree", "remove", "--force", str(target)], cwd=repo_root)
            if target.exists():
                shutil.rmtree(target)
            _run(["git", "worktree", "prune"], cwd=repo_root)
        proc = _run(["git", "worktree", "move", str(wt.path), str(target)], cwd=repo_root)
    if proc.returncode != 0:
        return wt.path
    return target


def _current_branch(repo_root: Path) -> str:
    proc = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_root)
    if proc.returncode != 0:
        raise RuntimeError(_failure("could not determine current branch", proc))
    return proc.stdout.strip()


@contextmanager
def with_worktree(repo_root: Path, *, run_id: str) -> Iterator[Worktree]:
    """Create a worktree, yield it, and remove on success. On exception, leave it
    in place so the caller can call preserve_rejected() for forensics."""
    wt = create_worktree(repo_root, run_id=run_id)
    yield wt
    remove_worktree(repo_root, wt, force=True)


def _parse_worktree_list(porcelain: str) -> list[tuple[Path, str | None]]:
    """[(path, branch), ...] from `git worktree list --porcelain`. `branch` is None for
    a detached or bare entry."""
    entries: list[tuple[Path, str | None]] = []
    path: Path | None = None
    branch: str | None = None
    for line in porcelain.splitlines():
        if line.startswith("worktree "):
            if path is not None:
                entries.append((path, branch))
            path, branch = Path(line[len("worktree "):]), None
        elif line.startswith("branch "):
            ref = line[len("branch "):]
            branch = ref.removeprefix("refs/heads/")
    if path is not None:
        entries.append((path, branch))
    return entries


def prune_orphan_task_worktrees(repo_root: Path) -> list[Path]:
    """Sweep `dkd/wt/*` worktrees a hard kill (SIGKILL, power) left behind, before this
    walk registers any of its own (DK-OS-v3's T020 — an in-flight task's worktree, left
    registered with no changes, with no one left to finish it).

    Call this ONLY at walk start, before `_run_wave_parallel` creates anything: liveness
    here comes from timing, not a PID file (dkd tracks ownership through the thread/task
    handle, same tradeoff `dkify.pipeline.swarm` made on purpose) — a `dkd/wt/*` worktree
    still registered at that moment cannot belong to THIS process, because this process
    has not made one yet, so whatever process did make it is gone.

    Each one is triaged exactly like an interrupted in-flight task (`worktree_has_changes`
    — working-tree changes OR commits ahead of the CURRENT branch, since that is the
    parent any orphan here would have branched from): preserved on its branch
    (`preserve_rejected`) if it carries real work, otherwise removed along with its
    throwaway branch (`discard_worktree`). Finishes with `git worktree prune` so a
    worktree whose directory already vanished doesn't linger in `.git/worktrees/`.
    Never raises: a leftover from a hard kill is not worth crashing a walk's start over.
    """
    parent = _current_branch(repo_root)
    with _ADMIN_LOCK:
        listing = _run(["git", "worktree", "list", "--porcelain"], cwd=repo_root).stdout
        orphans = [(path, branch) for path, branch in _parse_worktree_list(listing)
                  if branch and branch.startswith("dkd/wt/") and path != repo_root]
    handled: list[Path] = []
    for path, branch in orphans:
        if not path.is_dir():
            continue  # already gone; `worktree prune` below clears its admin entry
        wt = Worktree(path=path, branch=branch, parent_branch=parent)  # type: ignore[arg-type]
        try:
            if worktree_has_changes(wt):
                preserve_rejected(repo_root, wt, path.name)
            else:
                discard_worktree(repo_root, wt)
            handled.append(path)
        except Exception as exc:  # best-effort: never fail a walk's start over this
            import sys
            sys.stderr.write(f"dkd: could not prune orphan worktree {path}: {exc}\n")
    with _ADMIN_LOCK:
        _run(["git", "worktree", "prune"], cwd=repo_root)
    return handled
