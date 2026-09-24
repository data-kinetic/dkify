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
# captures the TASK's pre-state once, before attempt 1, and before every later attempt
# saves the previous attempt's diff (for the next model's prompt) and resets to it.

#: One attempt's diff is capped when captured; the prompt caps it again when rendered.
ATTEMPT_DIFF_MAX_CHARS = 16_000


@dataclass(frozen=True)
class TaskState:
    """The tree as the TASK found it — not as the latest attempt did."""

    pre_sha: str | None
    pre_untracked: frozenset[str]
    pre_tracked: dict[str, tuple[str, str]]
    pre_content: dict[str, str | None]


def capture_task_state(repo_root: Path) -> TaskState | None:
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
        return TaskState(
            pre_sha=sha,
            pre_untracked=frozenset(untracked),
            pre_tracked=gitops.dirty_tracked_snapshot(repo_root),
            pre_content=gitops.content_fingerprints(
                repo_root, (r for r in untracked if not is_pipeline_path(r))),
        )
    except (OSError, RuntimeError):
        return None


def attempt_changes(repo_root: Path, state: TaskState) -> list[str]:
    """Non-pipeline paths the attempts changed since `state`, content-based."""
    from dkify.pipeline import gitops
    from dkify.pipeline.implement import is_pipeline_path

    excluded = set(state.pre_untracked) | set(state.pre_tracked)
    changed = {r for r in gitops.changed_files(repo_root, state.pre_sha) if r not in excluded}
    changed |= {r for r in gitops.content_changed(repo_root, state.pre_content)}
    changed |= set(gitops.dirty_tracked_conflicts(repo_root, state.pre_tracked))
    return sorted(r for r in changed if not is_pipeline_path(r))


def attempt_diff(repo_root: Path, state: TaskState) -> str:
    """Unified diff of what the attempt changed, against the task's starting revision.
    Redacted and capped; never raises (a diff is context, not a precondition)."""
    import difflib

    from dkd.telemetry.recorder import redact

    try:
        paths = attempt_changes(repo_root, state)
    except Exception:  # context only
        return ""
    out: list[str] = []
    root = repo_root.resolve()
    for rel in paths:
        path = repo_root / rel
        if not path.resolve().is_relative_to(root):
            continue
        before = b""
        if rel not in state.pre_untracked and state.pre_sha:
            proc = subprocess.run(  # noqa: S603
                ["git", "show", f"{state.pre_sha}:{rel}"], cwd=repo_root,
                capture_output=True, check=False, env=project_env())
            before = proc.stdout if proc.returncode == 0 else b""
        try:
            after = path.read_bytes() if path.is_file() else b""
        except OSError:
            continue
        if b"\0" in before[:8192] or b"\0" in after[:8192]:
            out.append(f"Binary file {rel} changed\n")
            continue
        out.extend(difflib.unified_diff(
            before.decode(errors="replace").splitlines(True),
            after.decode(errors="replace").splitlines(True),
            fromfile=f"a/{rel}", tofile=f"b/{rel}"))
        if sum(len(x) for x in out) > ATTEMPT_DIFF_MAX_CHARS:
            break
    text = redact("".join(out))
    if len(text) > ATTEMPT_DIFF_MAX_CHARS:
        text = text[:ATTEMPT_DIFF_MAX_CHARS] + "\n[diff truncated]\n"
    return text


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
    from dkify.pipeline.implement import PIPELINE_PATHS, rollback_limits

    try:
        if isolated:
            if gitops.head_sha(repo_root) != state.pre_sha:
                _run(["git", "reset", "--hard", str(state.pre_sha)], cwd=repo_root)
            gitops.rollback_scoped(
                repo_root, state.pre_sha, keep=set(PIPELINE_PATHS) | set(keep), keep_tracked=set(),
                preexisting_untracked=set(state.pre_untracked),
                preexisting_tracked=set(state.pre_tracked), force=True)
            return None
        limits = rollback_limits(repo_root)
        gitops.rollback_scoped(
            repo_root, state.pre_sha,
            keep=set(PIPELINE_PATHS) | limits["protected_paths"] | set(keep),
            keep_tracked=limits["protected_paths"] | {f".dk/specs/{feature}/memory/blockers.md"},
            preexisting_untracked=set(state.pre_untracked),
            preexisting_tracked=set(state.pre_tracked),
            max_files=limits["max_files"], max_bytes=limits["max_bytes"])
        return None
    except gitops.GitError as exc:  # RollbackRefused is a GitError
        return f"retry reset not performed ({exc}); the next attempt runs on the tree as-is"
