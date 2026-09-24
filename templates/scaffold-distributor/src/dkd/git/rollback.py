"""Working-tree checkpoint + restore for failed runs."""

from __future__ import annotations

import subprocess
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


def head_sha(repo_root: Path) -> str:
    proc = _run(["git", "rev-parse", "HEAD"], cwd=repo_root)
    if proc.returncode != 0:
        raise RuntimeError("not a git repo or HEAD missing")
    return proc.stdout.strip()


def working_tree_clean(repo_root: Path) -> bool:
    proc = _run(["git", "status", "--porcelain"], cwd=repo_root)
    return proc.returncode == 0 and not proc.stdout.strip()


@contextmanager
def checkpoint(repo_root: Path, *, label: str) -> Iterator[str]:
    """Compatibility checkpoint using the shared ownership-aware recovery. [NOLOG]"""
    from dkify.pipeline import gitops
    from dkify.pipeline.implement import PIPELINE_PATHS
    sha = head_sha(repo_root)
    untracked = gitops.untracked_files(repo_root)
    tracked = gitops.dirty_tracked_snapshot(repo_root)
    try:
        yield sha
    except Exception:
        gitops.rollback_scoped(repo_root, sha, keep=PIPELINE_PATHS,
            preexisting_untracked=untracked, preexisting_tracked=set(tracked))
        raise


def rollback_to(sha: str, repo_root: Path) -> None:
    """Refuse recovery without pre-dispatch ownership; use checkpoint/lifecycle."""
    raise RuntimeError("Unscoped rollback is unsupported; use the verified task lifecycle")


# --- Between escalation attempts (DK-OS-v3) ----------------------------------------------
#
# The escalated retry used to run in whatever the previous attempt left behind. Its
# rejected-but-retained work then counted as "pre-existing", so the retry's real fix to
# that file was invisible and the task was rejected as "no changes". The chain now
# captures the TASK's pre-state once, before attempt 1. Before every later attempt it
# snapshots the previous attempt's work to `refs/dkd/attempts/<run_id>`, diffs that
# snapshot against the pre-task snapshot (for the next model's prompt) and resets.

#: One attempt's diff is capped when captured; the prompt caps it again when rendered.
ATTEMPT_DIFF_MAX_CHARS = 16_000

#: Where each intermediate attempt's work is kept once the tree is reset.
ATTEMPT_REF_PREFIX = "refs/dkd/attempts/"


@dataclass(frozen=True)
class TaskState:
    """The tree as the TASK found it — not as the latest attempt did."""

    pre_sha: str | None
    pre_untracked: frozenset[str]
    pre_tracked: dict[str, tuple[str, str]]
    pre_content: dict[str, str | None]
    #: Paths the task row declares (`declared_paths`): a pre-existing untracked file is
    #: only ever the task's business when the row names it.
    declared: tuple[str, ...] = ()
    #: A tree object of the pre-task content: tracked files as they were on disk (the
    #: user's uncommitted edits included) plus declared pre-existing untracked files.
    #: Diffs are taken against THIS, so the user's own pre-task content never appears.
    pre_tree: str | None = None


def _declared(rel: str, declared: tuple[str, ...]) -> bool:
    """Mirror of the engine's `_declared_satisfied` for one path."""
    for d in declared:
        if d.endswith("/") and rel.startswith(d):
            return True
        if rel == d or rel.startswith(d.rstrip("/") + "/"):
            return True
    return False


def _git_env(args: list[str], cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        args, cwd=cwd, capture_output=True, text=True, check=False, env=env)


def _snapshot_tree(repo_root: Path, extra_paths: list[str]) -> str | None:
    """Write a tree of the working state WITHOUT touching the real index or the tree.

    A temporary index (a copy of the real one, so git's stat cache makes this cheap) gets
    every tracked file's working content (`add -u`) plus `extra_paths` (untracked files
    to include); pipeline-owned paths are reset to HEAD in it. Untracked files that are
    not named are never read — a multi-GB pre-existing corpus costs nothing (#55).
    """
    import shutil
    import tempfile

    from dkd.git.worktree import _pipeline_paths

    loc = _run(["git", "rev-parse", "--git-path", "index"], cwd=repo_root).stdout.strip()
    if not loc:
        return None
    real_index = Path(loc) if Path(loc).is_absolute() else repo_root / loc
    with tempfile.TemporaryDirectory() as tmp:
        index = Path(tmp) / "index"
        env = {**project_env(), "GIT_INDEX_FILE": str(index)}
        if real_index.is_file():
            shutil.copy2(real_index, index)
        elif _git_env(["git", "read-tree", "HEAD"], repo_root, env).returncode != 0:
            return None
        if _git_env(["git", "add", "-u", "--", "."], repo_root, env).returncode != 0:
            return None
        for start in range(0, len(extra_paths), 200):
            chunk = extra_paths[start:start + 200]
            if _git_env(["git", "add", "--", *chunk], repo_root, env).returncode != 0:
                return None
        owned = [p.rstrip("/") for p in _pipeline_paths()]
        _git_env(["git", "reset", "-q", "--", *owned], repo_root, env)
        tree = _git_env(["git", "write-tree"], repo_root, env)
        return tree.stdout.strip() if tree.returncode == 0 else None


def capture_task_state(repo_root: Path, *, declared: tuple[str, ...] = ()) -> TaskState | None:
    """Snapshot before attempt 1. None when the engine or git is unavailable (a unit
    test that replaces the executor entirely), in which case attempts are not reset."""
    try:
        from dkify.pipeline import gitops
        from dkify.pipeline.implement import is_pipeline_path
    except ImportError:
        return None
    try:
        sha = gitops.head_sha(repo_root)
        if sha is None:
            return None
        untracked = gitops.untracked_files(repo_root)
        declared = tuple(declared)
        return TaskState(
            pre_sha=sha,
            pre_untracked=frozenset(untracked),
            pre_tracked=gitops.dirty_tracked_snapshot(repo_root),
            pre_content=gitops.content_fingerprints(
                repo_root, (r for r in untracked if not is_pipeline_path(r))),
            declared=declared,
            pre_tree=_snapshot_tree(repo_root, sorted(
                r for r in untracked if not is_pipeline_path(r) and _declared(r, declared))),
        )
    except (OSError, RuntimeError):
        return None


@dataclass(frozen=True)
class AttemptSnapshot:
    ref: str
    sha: str
    tree: str
    #: Untracked files left out because they exceed the D022 limits (count / bytes).
    skipped: tuple[str, ...] = ()


def _within_limits(repo_root: Path, paths: list[str]) -> tuple[list[str], list[str]]:
    """Split untracked `paths` into (kept, skipped) under the D022 rollback limits, so a
    snapshot never hashes a multi-GB file the task happened to write into the object
    store. Smallest first, so one huge file does not crowd out the task's real work."""
    from dkify.pipeline import implement as engine

    limits = engine.rollback_limits(repo_root)
    sized = []
    for rel in paths:
        try:
            sized.append(((repo_root / rel).lstat().st_size, rel))
        except OSError:
            continue
    kept: list[str] = []
    skipped: list[str] = []
    total = 0
    for size, rel in sorted(sized):
        if len(kept) >= limits["max_files"] or total + size > limits["max_bytes"]:
            skipped.append(rel)
            continue
        kept.append(rel)
        total += size
    return sorted(kept), sorted(skipped)


def snapshot_attempt(repo_root: Path, state: TaskState, run_id: str) -> AttemptSnapshot | None:
    """Keep the finished attempt's work at `refs/dkd/attempts/<run_id>` before a reset.

    A commit (parent: the current HEAD) of the attempt's tree: tracked files as they are,
    plus the untracked files the TASK created (and declared pre-existing ones), minus
    pipeline-owned paths. The user's own pre-existing untracked files are not read.
    `git cherry-pick <ref>` or `dkify implement recover --adopt-commit <ref>` brings the
    work back. None when git refuses; a snapshot is retention, never a precondition.
    """
    try:
        from dkify.pipeline import gitops
        from dkify.pipeline.implement import is_pipeline_path

        from dkd.git.worktree import _attribution

        extra = sorted(
            r for r in gitops.untracked_files(repo_root)
            if not is_pipeline_path(r)
            and (r not in state.pre_untracked or _declared(r, state.declared)))
        extra, skipped = _within_limits(repo_root, extra)
        tree = _snapshot_tree(repo_root, extra)
        head = gitops.head_sha(repo_root)
        if not tree or not head:
            return None
        identity, trailer = _attribution(repo_root)
        name, _, email = identity.partition("<")
        env = {**project_env(), "GIT_AUTHOR_NAME": name.strip(), "GIT_COMMITTER_NAME": name.strip(),
               "GIT_AUTHOR_EMAIL": email.rstrip(">").strip(),
               "GIT_COMMITTER_EMAIL": email.rstrip(">").strip()}
        message = (f"dkd: attempt {run_id} (discarded before the next escalation attempt)\n\n"
                   f"Run-Id: {run_id}\n\n{trailer}\n")
        commit = _git_env(["git", "commit-tree", tree, "-p", head, "-m", message], repo_root, env)
        if commit.returncode != 0:
            return None
        sha = commit.stdout.strip()
        ref = ATTEMPT_REF_PREFIX + run_id
        if _run(["git", "update-ref", ref, sha], cwd=repo_root).returncode != 0:
            return None
        return AttemptSnapshot(ref=ref, sha=sha, tree=tree, skipped=tuple(skipped))
    except (ImportError, OSError, RuntimeError):
        return None


def attempt_diff(repo_root: Path, state: TaskState, attempt_tree: str | None) -> str:
    """Unified diff of the attempt: the pre-task snapshot tree against the attempt's.

    Both trees leave out the user's undeclared pre-existing untracked files, and the
    pre-task tree already holds the user's uncommitted tracked edits, so neither can leak
    into the prompt. Pipeline-owned paths are excluded. Redacted and capped; never raises.
    """
    from dkd.git.worktree import _pipeline_paths
    from dkd.telemetry.recorder import redact_text as redact

    if not state.pre_tree or not attempt_tree:
        return ""
    excludes = [f":(exclude){p.rstrip('/')}" for p in _pipeline_paths()]
    proc = _run(["git", "diff", "--no-color", "--no-renames", "--no-ext-diff",
                 state.pre_tree, attempt_tree, "--", ".", *excludes], cwd=repo_root)
    if proc.returncode != 0:
        return ""
    text = redact(proc.stdout)
    if len(text) > ATTEMPT_DIFF_MAX_CHARS:
        text = text[:ATTEMPT_DIFF_MAX_CHARS] + "\n[diff truncated]\n"
    return text


def unreverted_after_reset(repo_root: Path, state: TaskState) -> list[str]:
    """Files the scoped reset deliberately left alone although they changed during the
    attempt: pre-existing dirty tracked files and pre-existing untracked files whose
    content changed. In place, these may hold the attempt's edits on top of the user's
    own; the next prompt names them rather than claiming everything was discarded."""
    try:
        from dkify.pipeline import gitops
        from dkify.pipeline.implement import is_pipeline_path

        changed = set(gitops.dirty_tracked_conflicts(repo_root, state.pre_tracked))
        changed |= {r for r in gitops.content_changed(repo_root, state.pre_content)
                    if (repo_root / r).exists()}
        return sorted(r for r in changed if not is_pipeline_path(r))
    except (ImportError, OSError, RuntimeError):
        return []


def reset_to_task_state(
    repo_root: Path, state: TaskState, *, feature: str, isolated: bool,
    keep: set[str] | frozenset[str] = frozenset(),
) -> str | None:
    """Return the tree to the task's pre-state before the next attempt. Returns a note
    when the reset was refused or incomplete (the attempt then runs on the tree as-is),
    else None.

    `isolated` — the task runs in its OWN worktree (`dkd run --parallel`): nothing in it
    belongs to the user, so HEAD is reset to the task's revision if an attempt moved it,
    and every untracked file the task created is cleaned regardless of size. Pipeline-owned
    untracked paths (`.dk/runs/`, `.dk/telemetry/`, …) always survive.

    In place (the serial path) the reset is exactly the engine's scoped rollback, against
    the TASK's pre-state: only files created or modified since the task began are touched,
    anything untracked or dirty before the task started is never removed or restored,
    the D022 size guard applies, and a refusal leaves the tree alone.

    `keep` adds project-relative paths that must survive either way (the caller's
    telemetry dir when it is not already a pipeline path).
    """
    from dkify.pipeline import gitops
    from dkify.pipeline import implement as engine

    try:
        if isolated:
            if gitops.head_sha(repo_root) != state.pre_sha:
                _run(["git", "reset", "--hard", str(state.pre_sha)], cwd=repo_root)
            gitops.rollback_scoped(
                repo_root, state.pre_sha, keep=set(engine.PIPELINE_PATHS) | set(keep),
                keep_tracked=set(),
                preexisting_untracked=set(state.pre_untracked),
                preexisting_tracked=set(state.pre_tracked), force=True)
            return None
        limits = engine.rollback_limits(repo_root)
        gitops.rollback_scoped(
            repo_root, state.pre_sha,
            keep=set(engine.PIPELINE_PATHS) | limits["protected_paths"] | set(keep),
            keep_tracked=limits["protected_paths"] | {f".dk/specs/{feature}/memory/blockers.md"},
            preexisting_untracked=set(state.pre_untracked),
            preexisting_tracked=set(state.pre_tracked),
            max_files=limits["max_files"], max_bytes=limits["max_bytes"])
        return None
    except gitops.GitError as exc:  # RollbackRefused is a GitError
        return f"reset refused: {exc}"
