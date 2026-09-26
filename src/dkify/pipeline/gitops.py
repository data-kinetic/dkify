"""The git operations the implement and swarm engines need.

Every one of these exists because a prompt was asking a model to do it by hand, and the
model's version of "stash the working tree" is not reproducible.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


class GitError(RuntimeError):
    pass


class RollbackRefused(GitError):
    """A scoped rollback would delete more than the safety threshold allows.

    Raised INSTEAD of deleting. The tree is left exactly as it was, so the caller's choice
    is between `force=True` and fixing the classification — never between "lose the data"
    and "lose the data". Carries the numbers so the caller can report them.
    """

    def __init__(self, paths: list[str], *, n_files: int, n_bytes: int, limit: str):
        self.paths = paths
        self.n_files = n_files
        self.n_bytes = n_bytes
        self.limit = limit
        super().__init__(
            f"refusing to clean {n_files} file(s) / {n_bytes / 1_048_576:.1f} MB — {limit}"
        )


def _git(
    root: Path, *args: str, check: bool = True, env: dict[str, str] | None = None,
    input: str | None = None,
) -> subprocess.CompletedProcess:
    # Under dkd this is the live commit / worktree-add / merge path, and git runs the
    # project's hooks (pre-commit, commit-msg, post-checkout) — project tools that must
    # not inherit the engine's PYTHONPATH. Imported here: gates is a sibling module and a
    # top-level import is one refactor away from a cycle.
    from dkify.pipeline.gates import project_environment

    proc = subprocess.run(
        ["git", *args], cwd=str(root), capture_output=True, text=True, check=False,
        env={**project_environment(os.environ), **(env or {})}, input=input,
    )
    if check and proc.returncode != 0:
        raise GitError(f"git {' '.join(args)}: {(proc.stderr or proc.stdout).strip()}")
    return proc


def head_sha(root: Path) -> str | None:
    proc = _git(root, "rev-parse", "HEAD", check=False)
    return proc.stdout.strip() if proc.returncode == 0 else None


def git_identity_ok(root: Path) -> str | None:
    """None when commit identity is configured; otherwise a remedy string.

    #57.5 pre-flight. `git commit` with no author configured fails AFTER the agent spent
    a run and AFTER tasks.md was ticked. Both halves are avoidable: check the two config
    keys before the first dispatch.
    """
    missing = [
        key for key in ("user.email", "user.name")
        if not _git(root, "config", "--get", key, check=False).stdout.strip()
    ]
    if not missing:
        return None
    return (
        "git commit identity is not configured for this repository "
        f"({' and '.join(missing)} missing). Fix with:\n"
        "  git config user.email you@example.com\n"
        "  git config user.name  \"Your Name\"\n"
        "or set it for every repo: `git config --global …`"
    )


def current_branch(root: Path) -> str | None:
    proc = _git(root, "branch", "--show-current", check=False)
    return proc.stdout.strip() or None


def is_dirty(root: Path) -> bool:
    return bool(_git(root, "status", "--porcelain", check=False).stdout.strip())


def changed_files(root: Path, since: str | None = None) -> list[str]:
    """Read changed paths without altering staging or intent-to-add state."""
    args = ["diff", "--name-only", "-z", "--no-renames"]
    if since:
        args.append(since)
    paths = set(_git(root, *args).stdout.split("\0"))
    paths.update(_git(root, "diff", "--cached", "--name-only", "-z", "--no-renames").stdout.split("\0"))
    paths.update(untracked_files(root))
    return sorted(paths - {""})


def unignored_cached_deletions(root: Path) -> list[str]:
    """Tracked files staged for removal but still present and not ignored.

    `git rm --cached file` is self-reversing when the harness later stages its
    scoped commit: without a landed ignore rule Git simply adds the file again.
    """
    removed = _git(
        root, "diff", "--cached", "--diff-filter=D", "--name-only", "-z"
    ).stdout.split("\0")
    unsafe = []
    for rel in removed:
        if not rel or not (root / rel).exists():
            continue
        ignored = _git(root, "check-ignore", "-q", "--", rel, check=False)
        if ignored.returncode != 0:
            unsafe.append(rel)
    return sorted(unsafe)


def _tracked_state(root: Path, rel: str) -> tuple[str, str]:
    """Opaque Git fingerprints; never log file contents (NOLOG)."""
    index = _git(root, "ls-files", "--stage", "-z", "--", rel).stdout
    path = root / rel
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        working = "absent"
    else:
        if path.is_symlink():
            content = hashlib.sha256(os.fsencode(os.readlink(path))).hexdigest()
        elif path.is_file():
            with path.open("rb") as stream:
                content = hashlib.file_digest(stream, "sha256").hexdigest()
        else:
            content = "non-file"
        working = f"{mode}:{content}"
    return hashlib.sha256(index.encode()).hexdigest(), working


def dirty_tracked_snapshot(root: Path) -> dict[str, tuple[str, str]]:
    paths = set(_git(root, "diff", "--name-only", "-z", "--no-renames").stdout.split("\0"))
    paths.update(_git(root, "diff", "--cached", "--name-only", "-z", "--no-renames").stdout.split("\0"))
    return {rel: _tracked_state(root, rel) for rel in paths if rel}


def dirty_tracked_conflicts(
    root: Path, snapshot: dict[str, tuple[str, str]],
    *, ignore: Callable[[str], bool] | None = None,
) -> list[str]:
    """Pre-existing dirty tracked paths that changed since `snapshot`.

    `ignore` drops paths that are not user work — the engine passes `is_pipeline_path`,
    because a retry reverting the pipeline's own blockers.md append is not a conflict
    with anything the user wrote (DK-OS-v3).
    """
    return sorted(rel for rel, state in snapshot.items()
                  if not (ignore and ignore(rel)) and _tracked_state(root, rel) != state)


def untracked_files(root: Path) -> set[str]:
    """Untracked, un-ignored paths as of RIGHT NOW.

    The "before" half of a scoped rollback. `changed_files` cannot answer "did this task
    create it?" — after a `reset --hard` every untracked file in the tree looks identical
    to one the task just wrote, which is exactly how `rollback_scoped` came to delete an
    8.6GB evidence corpus and a whole `.claude/` tree that no task had touched (#55).

    Taken BEFORE the agent runs, the difference between then and now IS the task's own
    untracked output, and nothing else.
    """
    out = _git(root, "ls-files", "--others", "--exclude-standard", check=False).stdout
    return {line.strip() for line in out.splitlines() if line.strip()}


#: Above this size a file is fingerprinted by `(size, mtime_ns)` rather than hashed: the
#: pre-existing untracked set can hold a multi-GB corpus (#55), and every task start
#: would otherwise read all of it.
CONTENT_HASH_MAX_BYTES = 8 * 1_048_576


def content_fingerprint(path: Path) -> str | None:
    """An opaque fingerprint of one file's content; None when absent. Never logs content.

    sha256 of the bytes (or of the link target for a symlink); files over
    `CONTENT_HASH_MAX_BYTES` fall back to size + mtime, which any real edit changes.
    """
    try:
        st = path.lstat()
    except FileNotFoundError:
        return None
    if path.is_symlink():
        return "link:" + hashlib.sha256(os.fsencode(os.readlink(path))).hexdigest()
    if not path.is_file():
        return "non-file"
    if st.st_size > CONTENT_HASH_MAX_BYTES:
        return f"stat:{st.st_size}:{st.st_mtime_ns}"
    with path.open("rb") as stream:
        return "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()


def content_fingerprints(root: Path, paths) -> dict[str, str | None]:
    """`content_fingerprint` for each project-relative path."""
    return {rel: content_fingerprint(Path(root) / rel) for rel in paths}


def content_changed(root: Path, before: dict[str, str | None]) -> list[str]:
    """Paths from a `content_fingerprints` snapshot whose content differs now.

    The half of change detection git's diff cannot see: a file that was ALREADY untracked
    when the snapshot was taken is excluded from `changed_files` minus the pre-existing
    set, so an edit to it was invisible — the escalated retry that fixed the previous
    attempt's untracked test was rejected as "no changes" (DK-OS-v3).
    """
    return sorted(rel for rel, fp in before.items()
                  if content_fingerprint(Path(root) / rel) != fp)


@dataclass(frozen=True)
class Stash:
    ref: str
    message: str


def stash_working_tree(root: Path, message: str) -> Stash | None:
    """Set the working tree aside. Returns None when there was nothing to set aside.

    THIS REPLACES A FORCE-COMMIT. `dk-swarm` currently tells the agent:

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


def _stash_shas(root: Path) -> list[str]:
    """The stash stack as shas, top first, read with `rev-parse` one slot at a time.

    Never parsed from `git stash list`: that is log output, and pretty-printer settings
    (`log.date`, `log.showSignature`, …) can reshape or add lines, so a line index or a
    `%gd` selector need not name the slot it appears to (#356 review).
    """
    shas: list[str] = []
    while True:
        sha = _git(root, "rev-parse", "--verify", "--quiet", f"refs/stash@{{{len(shas)}}}",
                   check=False).stdout.strip()
        if not sha:
            return shas
        shas.append(sha)


def _stash_entry(root: Path, stash: Stash) -> tuple[str, str] | None:
    """`(sha, stash@{n})` of `stash` on the stack right now, or None. By sha first: the
    stack is shared across worktrees and sessions, so position alone proves nothing."""
    shas = _stash_shas(root)
    for index, sha in enumerate(shas):
        if sha == stash.ref:
            return sha, f"stash@{{{index}}}"
    for index, sha in enumerate(shas):
        subject = _git(root, "log", "-1", "--no-show-signature", "--format=%s", sha,
                       check=False).stdout.strip()
        if stash.message in subject:
            return sha, f"stash@{{{index}}}"
    return None


def restore_stash(root: Path, stash: Stash | None) -> None:
    """Put it back exactly, or raise and leave it on the stack (#355).

    Applied BY SHA and checked: a bare `git stash pop` pops `stash@{0}`, which may be
    another session's stash, and an unchecked pop that conflicted used to be reported as
    "working tree restored" while the user's work sat unapplied. Only a clean apply drops
    the entry, and the entry is looked up again first so a stash pushed in between is
    never the one dropped.
    """
    if stash is None:
        return
    entry = _stash_entry(root, stash)
    if entry is None:
        raise GitError(
            f"the pre-flight stash is gone — recover by hand:\n"
            f"  git stash list   # look for: {stash.message}"
        )
    sha = entry[0]
    # The stash carries untracked files (`push -u`) as a third parent. git applies tracked
    # changes before untracked ones, so an untracked file that already exists makes the
    # apply fail HALF-WAY (tracked edits written, untracked not restored). Refuse before
    # anything is written instead.
    has_untracked = _git(root, "rev-parse", "--verify", "--quiet", f"{sha}^3", check=False).returncode == 0
    if has_untracked:
        # -z: without it git C-quotes non-ASCII and unusual names, which then never match.
        stashed = _git(root, "ls-tree", "-r", "-z", "--name-only", f"{sha}^3", check=False).stdout.split("\0")
        collide = [p for p in stashed if p and (root / p).exists()]
        if collide:
            raise GitError(
                f"could not restore the pre-flight stash {sha[:12]} ({stash.message}); nothing "
                "was applied and it is kept.\n"
                f"  these untracked files it would restore already exist: {', '.join(collide)}\n"
                "  move them aside, then: git stash apply " + sha + "\n"
                "  and once your work is back: git stash list, then git stash drop the entry"
            )
    applied = _git(root, "stash", "apply", sha, check=False)
    if applied.returncode != 0:
        detail = (applied.stderr or applied.stdout).strip().splitlines()
        said = f"  git said: {detail[-1]}\n" if detail else ""
        unmerged = _git(root, "diff", "--name-only", "--diff-filter=U", check=False).stdout.split()
        if unmerged:
            # The apply went through with conflicts: markers are in the tree and the entry
            # is still on the stack. Applying it again would stack a second apply on this
            # one — finish this one, then drop the kept entry.
            raise GitError(
                f"the pre-flight stash {sha[:12]} ({stash.message}) was applied WITH CONFLICTS "
                f"and is kept on the stack.\n{said}"
                f"  resolve the conflict markers in: {', '.join(unmerged)}\n"
                "  then `git add` them (or `git restore --staged` them).\n"
                "  do NOT run `git stash apply` again — it is already applied. Before dropping the\n"
                f"  kept entry, check every stashed file is back: git stash show --include-untracked --name-only {sha}\n"
                f"  (an untracked one can be restored with: git checkout {sha}^3 -- <path>),\n"
                f"  then: git stash list   # find {sha[:12]}, then: git stash drop stash@{{n}}"
            )
        # Refused before touching the tree (local changes would be overwritten).
        raise GitError(
            f"could not restore the pre-flight stash {sha[:12]} ({stash.message}); nothing was "
            f"applied and it is kept.\n{said}"
            "  move the conflicting changes aside, then: git stash apply " + sha + "\n"
            "  and once your work is back: git stash list, then git stash drop the entry"
        )
    current = _stash_entry(root, stash)
    if current is not None:
        # Drop only if the slot still holds exactly our stash at this instant.
        at = _git(root, "rev-parse", "--verify", "--quiet", f"refs/{current[1]}", check=False).stdout.strip()
        if at == current[0]:
            _git(root, "stash", "drop", current[1], check=False)


def commit(root: Path, message: str, *, author: str, paths: list[str] | None = None,
           committer: tuple[str, str] | None = None) -> str | None:
    """Commit and return the sha, or None when there was nothing to commit.

    `committer` (name, email) commits without depending on the user's git config: a repo
    with no identity configured still commits, as `save_attempt` does.
    """
    if paths == []:
        return None
    if paths is None:
        _git(root, "add", "--", ".")
    else:
        # `-A` stages a deletion the agent left unstaged. A path that is in neither the
        # tree nor the index was already `git rm`ed — its deletion is staged — and naming
        # it to `git add` fails the whole add ("pathspec did not match"), which recorded a
        # correct "replace X with Y" task as failed (DK-OS-v3 T021). `commit --only`
        # below still commits that staged deletion.
        indexed = set(_git(root, "ls-files", "-z", "--", *paths).stdout.split("\0"))
        # lexists: a new symlink whose target is missing is still a path to commit.
        present = [p for p in paths if os.path.lexists(root / p) or p in indexed]
        if present:
            _git(root, "add", "-A", "--", *present)
    if not _git(root, "diff", "--cached", "--name-only", "--", *(paths or [])).stdout.strip():
        return None
    # --only leaves unrelated staged user changes out of this commit and staged.
    scope = ["--only", "--", *paths] if paths is not None else []
    env = ({"GIT_COMMITTER_NAME": committer[0], "GIT_COMMITTER_EMAIL": committer[1]}
           if committer else None)
    _git(root, "commit", f"--author={author}", "-m", message, *scope, env=env)
    return head_sha(root)


def save_attempt(
    root: Path, base: str, ref: str, message: str, *, identity: tuple[str, str],
    paths: list[str],
) -> str | None:
    """Commit `paths` as they are on disk now, on top of `base`, to `ref`. Returns the sha,
    or None when they do not differ from `base` (no empty commit, no ref).

    The copy a rollback cannot destroy (#259). It touches nothing the rollback relies on:
    HEAD, the branch and the real index stay where they are, because the commit is built
    in a throwaway index (`GIT_INDEX_FILE`) and written with `commit-tree`. So it works
    the same in a task worktree and in place, and a scoped rollback that follows still
    finds HEAD at `base`. Untracked paths are included; `paths` come from `git ls-files
    --exclude-standard`, so ignored files are never in it. Author AND committer are
    `identity` (`attribution.name_email`), like dkd's preserved attempts: a repo without
    a configured user still saves, and the local user is never named as the author of the
    pipeline's snapshot. Refs under `refs/` are shared by every worktree, so the main
    checkout can adopt it. Paths go to git on stdin, never argv: a task that wrote tens
    of thousands of files must not fail with `Argument list too long`.
    """
    import tempfile

    name, email = identity
    who = {"GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email,
           "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email}
    with tempfile.TemporaryDirectory(prefix="dkify-attempt-") as tmp:
        index = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
        _git(root, "read-tree", base, env=index)
        known = set(_git(root, "ls-files", "-z", env=index).stdout.split("\0"))
        # A path that is neither on disk nor in `base` (added, then deleted) has nothing
        # to record, and naming it would fail the whole `git add`.
        present = [p for p in paths if p in known or os.path.lexists(Path(root) / p)]
        if present:
            _git(root, "add", "-A", "--pathspec-from-file=-", "--pathspec-file-nul",
                 env=index, input="\0".join(present))
        tree = _git(root, "write-tree", env=index).stdout.strip()
    if tree == _git(root, "rev-parse", f"{base}^{{tree}}").stdout.strip():
        return None
    sha = _git(root, "commit-tree", tree, "-p", base, "-m", message, env=who).stdout.strip()
    _git(root, "update-ref", ref, sha)
    return sha


def saved_attempt_diff(root: Path, ref: str) -> str:
    """What a saved attempt (`save_attempt`) changed: its commit against its parent, the
    `base` it was built on. Empty when the ref is gone or git cannot read it."""
    try:
        proc = _git(root, "diff", f"{ref}^", ref, check=False)
    except OSError:
        return ""
    return proc.stdout if proc.returncode == 0 else ""


def ref_exists(root: Path, ref: str) -> bool:
    return _git(root, "rev-parse", "--verify", "--quiet", ref, check=False).returncode == 0


def ref_delete(root: Path, ref: str) -> None:
    _git(root, "update-ref", "-d", ref)


def refs_under(root: Path, prefix: str) -> dict[str, str]:
    """`{refname: sha}` for every ref under `prefix` (e.g. `refs/dkify/attempts/<run>/`)."""
    out = _git(root, "for-each-ref", "--format=%(refname) %(objectname)", prefix,
               check=False).stdout
    return dict(line.split(" ", 1) for line in out.splitlines() if " " in line)


def rollback_to(root: Path, sha: str | None) -> None:
    """DO NOT USE — see `rollback_scoped`.

    Blanket `git clean -fd`: deletes EVERY untracked file in the tree, whether or not the
    task created it. That is the SEV-1 of the feature-002 rollout and, in a different
    project, of #55. It is unreachable from `dkify implement` (all three of its rollback
    sites call `rollback_scoped`) and is kept only so an external importer does not break.

    Any new caller wants `rollback_scoped(root, sha, keep=..., preexisting_untracked=...)`.
    """
    if sha is None:
        return
    _git(root, "reset", "--hard", sha, check=False)
    _git(root, "clean", "-fd", check=False)


#: D022 defaults. A rollback that would remove more than this refuses instead, because this
#: bug class has now recurred twice through two different mechanisms and one guard is not
#: enough. Overridable per project under `rollback:` in `.dk/config.yaml`.
DEFAULT_MAX_CLEAN_FILES = 100
DEFAULT_MAX_CLEAN_BYTES = 100 * 1_048_576  # 100 MB


def _tree_size(path: Path) -> tuple[int, int]:
    """(file count, total bytes) for a path, following no symlinks."""
    if path.is_symlink() or path.is_file():
        try:
            return 1, path.stat().st_size
        except OSError:
            return 1, 0
    n, total = 0, 0
    if path.is_dir():
        for p in path.rglob("*"):
            if p.is_file() and not p.is_symlink():
                n += 1
                try:
                    total += p.stat().st_size
                except OSError:
                    pass
    return n, total


def _under(rel: str, prefixes: set[str]) -> bool:
    """True when `rel` is one of `prefixes` or lives under one of them."""
    r = rel.rstrip("/")
    return any(r == k.rstrip("/") or r.startswith(k.rstrip("/") + "/") for k in prefixes)


def _rollback_plan(root: Path, keep: set[str], preexisting: set[str]) -> tuple[list[str], int, int]:
    """What a scoped rollback would clean: `(doomed, n_files, n_bytes)`. Reads only.

    Decided BEFORE mutating anything. `git ls-files --others` is the same question
    `untracked_files` asked before the run, so the difference is the task's own output.
    """
    doomed = sorted(
        rel for rel in untracked_files(root)
        if rel not in preexisting and not _under(rel, keep) and not _under(rel, preexisting)
    )
    n_files, n_bytes = 0, 0
    for rel in doomed:
        f, b = _tree_size(root / rel)
        n_files += f
        n_bytes += b
    return doomed, n_files, n_bytes


def _check_limits(doomed: list[str], n_files: int, n_bytes: int,
                  max_files: int, max_bytes: int) -> None:
    if n_files > max_files:
        raise RollbackRefused(
            doomed, n_files=n_files, n_bytes=n_bytes,
            limit=f"over the {max_files}-file limit",
        )
    if n_bytes > max_bytes:
        raise RollbackRefused(
            doomed, n_files=n_files, n_bytes=n_bytes,
            limit=f"over the {max_bytes / 1_048_576:.0f} MB limit",
        )


def rollback_would_refuse(
    root: Path,
    *,
    keep: set[str] | None = None,
    preexisting_untracked: set[str] | None = None,
    max_files: int = DEFAULT_MAX_CLEAN_FILES,
    max_bytes: int = DEFAULT_MAX_CLEAN_BYTES,
) -> RollbackRefused | None:
    """The D022 answer `rollback_scoped` would give, without touching anything or warning.

    The engine asks this before saving an attempt (#259): a rollback that is going to
    refuse leaves the work in the tree, so there is nothing to save, and saving an
    oversized tree into `.git/objects` is exactly what the limits exist to prevent.
    """
    doomed, n_files, n_bytes = _rollback_plan(
        root, keep or set(), preexisting_untracked or set())
    try:
        _check_limits(doomed, n_files, n_bytes, max_files, max_bytes)
    except RollbackRefused as exc:
        return exc
    return None


def under(rel: str, prefixes: set[str]) -> bool:
    """Public name for `_under`: `rel` is one of `prefixes` or lives under one of them."""
    return _under(rel, prefixes)


def rollback_scoped(
    root: Path,
    sha: str | None,
    *,
    keep: set[str] | None = None,
    keep_tracked: set[str] | None = None,
    preexisting_untracked: set[str] | None = None,
    preexisting_tracked: set[str] | None = None,
    max_files: int = DEFAULT_MAX_CLEAN_FILES,
    max_bytes: int = DEFAULT_MAX_CLEAN_BYTES,
    force: bool = False,
    on_warn: Callable[[str], None] | None = None,
) -> list[str]:
    """Discard a run's changes since `sha`, touching ONLY what the task itself created.

    Returns the paths actually removed.

    THE BUG THIS FIXES (#55). The previous version claimed to remove "only the untracked
    files that THIS task created" and could not: it derived that set from
    `changed_files(root, sha)` computed AFTER the `reset --hard`, at which point `git add
    -N .` marks every untracked file in the tree as new. A file that had sat there for a
    year was indistinguishable from one written a minute ago, so an unrelated failing task
    deleted an 8.6GB evidence corpus and an entire untracked `.claude/` tree. That is the
    same SEV-1 as the blanket `clean -fd` this function was written to replace — the keep
    list was never the problem, the touched-set was.

    `preexisting_untracked` is the answer: the untracked set captured BEFORE the agent ran
    (`untracked_files(root)`). Anything in it existed first and is never the task's to
    delete. Omitting it is treated as "nothing pre-existed", which is only true for a
    freshly-cleaned tree — callers inside the engine always pass it.

    `preexisting_tracked` protects dirty tracked paths captured before dispatch,
    including their index state. These paths are never restored from HEAD.

    `keep` is the second guard: paths (or prefixes, trailing `/`) that survive regardless,
    used for pipeline state a caller knows it wants (`PIPELINE_PATHS`). Tracked
    paths also honor `keep` unless a caller supplies the narrower `keep_tracked`
    set: engine-created evidence must survive, but failed tracked source must reset.

    THE THIRD GUARD (D022). What is about to be removed is always reported through
    `on_warn` — silence is what made both incidents invisible. Above `max_files` or
    `max_bytes` the whole rollback REFUSES with `RollbackRefused` and touches nothing, so
    the operator chooses between `force=True` and fixing the classification, never between
    losing the data and losing the data. The tracked reset is deliberately deferred until
    after that check, so a refusal leaves the tree exactly as it was found.
    """
    if sha is None:
        return []
    keep = keep or set()
    tracked_keep = keep if keep_tracked is None else keep_tracked
    preexisting = preexisting_untracked if preexisting_untracked is not None else set()

    doomed, n_files, n_bytes = _rollback_plan(root, keep, preexisting)

    if doomed and on_warn:
        on_warn(
            f"rollback will remove {n_files} file(s) / {n_bytes / 1_048_576:.1f} MB:\n  "
            + "\n  ".join(doomed[:20])
            + (f"\n  … and {len(doomed) - 20} more" if len(doomed) > 20 else "")
        )

    if not force:
        _check_limits(doomed, n_files, n_bytes, max_files, max_bytes)

    if head_sha(root) != sha:
        raise GitError("rollback refused: HEAD changed during execution; preserve and reconcile by hand")
    tracked = set(_git(root, "ls-files", "-z").stdout.split("\0"))
    tracked.update(_git(root, "ls-tree", "-r", "--name-only", "-z", sha).stdout.split("\0"))
    restore = sorted(
        rel for rel in tracked & set(changed_files(root, sha))
        if rel and not _under(rel, preexisting_tracked or set())
        and not _under(rel, preexisting) and not _under(rel, tracked_keep)
    )
    if restore:
        _git(root, "restore", f"--source={sha}", "--staged", "--worktree", "--", *restore)
    for rel in doomed:
        _git(root, "clean", "-fdx", "--", rel, check=False)
    return doomed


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


def merge(
    root: Path, branch: str, message: str, *, keep_ours: tuple[str, ...] = (),
    identity: tuple[str, str] | None = None,
) -> tuple[bool, list[str]]:
    """Merge `branch`. Returns `(ok, conflicted_paths)`.

    Conflicts are SURFACED, not resolved. The current swarm prompt tells the model to
    "resolve the conflict by combining both workers' changes" — an LLM merge of two
    concurrent edits to one file, unreviewed, committed with `--no-edit`.

    `keep_ours` names files the TARGET owns: the branch's changes to them are not merged,
    whether they conflict or not, and the merge commit carries the target's copy. That is
    not a resolution of anyone's work — it is `swarm` owning `tasks.md` (#384): the lane's
    tick is replaced by the tick swarm commits itself after the merge. A conflict in any
    other file still fails the merge, and the caller aborts it.

    `keep_ours` paths are relative to `root`, which need not be the top of the repository.
    It expects a clean working tree, as a plain merge does (`run_swarm` stashes first).
    The merge commit is made with `--no-verify`: a plain `git merge -m` never ran the
    pre-commit hook, and the lane commits being merged already passed it. Any failure
    after the merge has started aborts it here, so the caller never inherits a
    half-merged tree; it is returned as `(False, [reason])`.

    `identity` is `(name, email)` for the merge commit's AUTHOR (#260): without it the
    merge was authored by whoever's git config the machine had, while every task commit
    it merged carried the project's attribution identity.
    """
    who = ({"GIT_AUTHOR_NAME": identity[0], "GIT_AUTHOR_EMAIL": identity[1]}
           if identity else None)
    if not keep_ours:
        proc = _git(root, "merge", branch, "--no-ff", "-m", message, check=False, env=who)
        if proc.returncode == 0:
            return True, []
        conflicts = _git(root, "diff", "--name-only", "--diff-filter=U", check=False).stdout.split()
        return False, sorted(conflicts)

    proc = _git(root, "merge", branch, "--no-ff", "--no-commit", "-m", message, check=False)
    try:
        owned = set(keep_ours)
        conflicts = _git(root, "diff", "--name-only", "--relative", "--diff-filter=U",
                         check=False).stdout.split()
        others = sorted(set(conflicts) - owned)
        if others or (proc.returncode != 0 and not conflicts):
            # A real conflict, or a merge that failed before merging anything (a dirty
            # file it would overwrite): the caller aborts, exactly as without `keep_ours`.
            return False, others
        for rel in keep_ours:
            if _git(root, "cat-file", "-e", f"HEAD:./{rel}", check=False).returncode == 0:
                _git(root, "checkout", "HEAD", "--", rel)
            else:
                _git(root, "rm", "-q", "-f", "--ignore-unmatch", "--", rel)
        if _git(root, "rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode != 0:
            return True, []  # already up to date: nothing was merged, nothing to commit
        _git(root, "commit", "-q", "--no-verify", "-m", message, env=who)
        return True, []
    except (GitError, OSError) as exc:
        merge_abort(root)
        return False, [f"merge of {branch} failed and was aborted: {exc}"]


def merge_abort(root: Path) -> None:
    _git(root, "merge", "--abort", check=False)


def is_commit(root: Path, rev: str) -> bool:
    """True when `rev` resolves to a commit in this repository."""
    if not rev or rev.startswith("-"):
        return False
    return _git(root, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}",
                check=False).returncode == 0


def cherry_pick(root: Path, commit: str) -> None:
    """Cherry-pick `commit`, or raise with the repository exactly as it was: a failed pick
    is aborted, never left in progress (#427 review)."""
    proc = _git(root, "cherry-pick", commit, check=False)
    if proc.returncode != 0:
        _git(root, "cherry-pick", "--abort", check=False)
        raise GitError(f"git cherry-pick {commit}: {(proc.stderr or proc.stdout).strip()} "
                       "(aborted; nothing was applied)")


def is_ancestor(root: Path, commit: str, rev: str = "HEAD") -> bool:
    """True when `commit` is already in `rev`'s history."""
    return _git(root, "merge-base", "--is-ancestor", commit, rev, check=False).returncode == 0


def branch_delete(root: Path, branch: str) -> None:
    _git(root, "branch", "-D", branch)


def branch_exists(root: Path, branch: str) -> bool:
    """True when the local branch `branch` exists."""
    return _git(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}",
                check=False).returncode == 0


def worktree_prune(root: Path) -> None:
    """Forget worktrees whose directories are gone, so their branches can be deleted."""
    _git(root, "worktree", "prune", check=False)
