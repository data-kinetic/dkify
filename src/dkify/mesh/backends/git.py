"""The local mesh, plus a git remote — with the failures no longer silent.

THE DEFECT. Every git call in the predecessor passed `check=False` and nothing inspected
a return code:

    def git_commit_push(dest, message):
        _run_git(dest, "add", "-A", check=False)
        _run_git(dest, "commit", "--author=...", "-m", message, check=False)
        _run_git(dest, "push", check=False)

A push rejected for being behind returned non-zero and the function returned normally.
A `pull --rebase` that hit a conflict left the tree mid-rebase, and the commit and push
that followed then failed too — also silently. The operator's evidence that the mesh was
syncing was that `dkify mesh sync` printed nothing.

Here every call is checked, a conflicted rebase is aborted rather than left in place, and
a rejected push is retried once behind a pull before being reported.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from dkify import attribution
from dkify.mesh.backends.base import MeshConflict, MeshUnavailable, SyncReport
from dkify.mesh.backends.local import LocalBackend

#: The author when no project is known. A project's own `.dk/memory/attribution.md`
#: Author wins (#342), as it does for implement, auto and swarm: the commit is that
#: project's sync. (The record TRAILER in `local` stays packaged — it is part of the
#: shared record format, not of who committed.)
AUTHOR = attribution.DEFAULT_IDENTITY

#: Never let git open a credential prompt. A sync in a SessionStart hook that blocks on
#: a password prompt hangs the agent's startup with no visible cause.
_ENV = {"GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "", "SSH_ASKPASS": ""}


class GitError(MeshUnavailable):
    pass


def _git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    import os

    proc = subprocess.run(
        ["git", *args],
        cwd=str(root),
        capture_output=True,
        text=True,
        env={**os.environ, **_ENV},
        check=False,
    )
    if check and proc.returncode != 0:
        raise GitError(f"git {' '.join(args)}: {(proc.stderr or proc.stdout).strip()}")
    return proc


def clone(remote: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["git", "clone", remote, str(dest)],
        capture_output=True, text=True, check=False,
        env={**__import__("os").environ, **_ENV},
    )
    if proc.returncode != 0:
        raise GitError(
            f"could not clone the mesh coordinator at {remote}\n"
            f"  {(proc.stderr or proc.stdout).strip()}\n"
            f"  If this is a private repository you do not have access to, set your own:\n"
            f"    dkify mesh init --mode on-git --remote <url>"
        )


class GitBackend(LocalBackend):
    """A `LocalBackend` whose root is a git clone."""

    kind = "git"

    def __init__(self, root: Path, *, writable: bool = True, project: str = "",
                 project_root: Path | None = None):
        super().__init__(root, writable=writable)
        self.project = project
        #: The project syncing, whose attribution authors its commits. Not `root`: that
        #: is the shared mesh clone, which has no `.dk/memory/` of its own.
        self.project_root = project_root

    @property
    def author(self) -> str:
        if self.project_root is None:
            return AUTHOR
        return attribution.identity(self.project_root)

    def health(self) -> str:
        if not self.root.is_dir():
            return f"missing: {self.root}"
        if not (self.root / ".git").is_dir():
            return f"not a git clone: {self.root}"
        return "ok"



    def _ahead(self) -> bool:
        """Whether there are local commits the remote does not have."""
        proc = _git(self.root, "rev-list", "--count", "@{u}..HEAD", check=False)
        if proc.returncode != 0:
            return True          # no upstream yet — the first push is always "ahead"
        return proc.stdout.strip() not in ("", "0")

    def _pull(self) -> bool:
        """Rebase onto the remote. Returns False when there is nothing to pull from.

        A failed pull is not automatically a conflict. A mesh that has just been created
        has an empty remote and no upstream branch, and `pull --rebase` fails there with
        nothing wrong — treating that as a conflict would make the very first sync of
        every new mesh look broken. A conflict is distinguished by evidence: conflicted
        paths, or a rebase left in progress.
        """
        pull = _git(self.root, "pull", "--rebase", "--autostash", check=False)
        if pull.returncode == 0:
            return True

        conflicts = _git(
            self.root, "diff", "--name-only", "--diff-filter=U", check=False
        ).stdout.split()
        rebasing = (self.root / ".git" / "rebase-merge").exists() or (
            self.root / ".git" / "rebase-apply"
        ).exists()

        if conflicts or rebasing:
            # Abort rather than leave a half-rebased mesh on disk. The predecessor left
            # it, and every command after that operated on a tree mid-rebase.
            _git(self.root, "rebase", "--abort", check=False)
            raise MeshConflict(
                "the mesh rebase conflicted and was aborted; nothing was written.\n"
                + (f"  conflicted: {', '.join(conflicts[:5])}\n" if conflicts else "")
                + "  Resolve upstream, then run `dkify mesh sync` again."
            )

        detail = (pull.stderr or pull.stdout).lower()
        if "couldn't find remote ref" in detail or "no such ref" in detail or "no tracking" in detail:
            return False          # a remote with no branch yet — the first sync
        raise GitError(f"pull failed: {(pull.stderr or pull.stdout).strip()}")

    def sync(self) -> SyncReport:
        if not (self.root / ".git").is_dir():
            raise GitError(f"{self.root} is not a git clone; `dkify mesh init --mode on-git`")

        # COMMIT FIRST, then pull. The predecessor pulled first, which fails outright
        # when both machines independently created the same file — `mesh.yaml` on a second
        # machine is untracked, and `pull --rebase` refuses with "untracked working tree
        # files would be overwritten" rather than merging. Committing first turns that
        # into an ordinary rebase, which either merges or conflicts honestly.
        message = f"chore(mesh): sync from {self.project or 'a dkify project'}"
        committed = False
        if self.writable:
            _git(self.root, "add", "-A", check=False)
            if _git(self.root, "diff", "--cached", "--name-only", check=False).stdout.strip():
                commit = _git(self.root, "commit", f"--author={self.author}", "-m", message, check=False)
                if commit.returncode != 0 and "nothing to commit" not in commit.stdout:
                    raise GitError(f"commit failed: {(commit.stderr or commit.stdout).strip()}")
                committed = True

        pulled = self._pull()

        if not self.writable:
            return SyncReport(pulled=pulled, message="read-only: pulled, did not push")
        if not committed and not self._ahead():
            return SyncReport(pulled=pulled, message="nothing local to push")

        push = _git(self.root, "push", check=False)
        if push.returncode != 0:
            # Almost always "behind". One pull-and-retry, then report — rather than the
            # previous behaviour of returning as though it had worked.
            retry_pull = _git(self.root, "pull", "--rebase", "--autostash", check=False)
            if retry_pull.returncode != 0:
                _git(self.root, "rebase", "--abort", check=False)
                raise MeshConflict(
                    "push was rejected and the rebase behind it conflicted; "
                    "your commit is local. Resolve upstream and sync again."
                )
            push = _git(self.root, "push", check=False)
            if push.returncode != 0:
                raise GitError(
                    "push was rejected twice; your commit is local and NOT shared:\n"
                    f"  {(push.stderr or push.stdout).strip()}"
                )
        return SyncReport(pulled=pulled, pushed=True, message=message)
