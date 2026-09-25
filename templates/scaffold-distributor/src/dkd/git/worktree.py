"""Ephemeral git worktrees for [P]-task isolation (FR-026)."""

from __future__ import annotations

import functools
import os
import re
import shutil
import socket
import subprocess
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

from dkd.envscrub import project_env


def _run(
    args: list[str], cwd: Path, *, env: dict[str, str] | None = None, input: str | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        args, cwd=cwd, capture_output=True, text=True, check=False, input=input,
        # project-side git: hooks (post-checkout, …) are project code
        env={**project_env(), **(env or {})},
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


#: `ps` prints `lstart` in the CALLER's time zone and locale. Round 3 captured it in the
#: owner's environment and compared it in the walk's, so a live concurrent walk started
#: under a different TZ or LC_ALL read as "pid reused" and was pruned out from under
#: itself. Every `ps` call here runs pinned to one zone and the C locale, when WRITING a
#: lock reason and when CHECKING one, so the same process always reads the same.
def _ps_env() -> dict[str, str]:
    return {**project_env(), "LC_ALL": "C", "TZ": "UTC0"}


def _process_start_time(pid: int) -> str:
    """A start-time token for `pid` that does not depend on anyone's TZ or locale, or
    `""` when it cannot be read (the process already exited, `ps` is unavailable, the pid
    belongs to someone else on a locked-down host). Liveness then falls back to the pid
    and host alone (`_worktree_owner_alive`).

    One path per platform, each prefixed so a reader knows which it is:
    - Linux: `ticks:<n>`, field 22 of `/proc/<pid>/stat` (starttime, in clock ticks since
      boot) — a plain integer, no formatting at all.
    - elsewhere (macOS, the BSDs): `utc:<lstart>`, `ps -o lstart=` under `_ps_env()`,
      spaces turned into `_` so it survives as one field of a lock reason (`_lock_reason`).

    A recorded start WITHOUT one of these prefixes was written by round 3's code, in
    whatever TZ/locale that process had: not comparable, so `_worktree_owner_alive` skips
    the comparison for it rather than guess."""
    stat = Path(f"/proc/{pid}/stat")
    if stat.exists():
        try:
            text = stat.read_text()
        except OSError:
            return ""
        # `comm` (field 2) is parenthesised and may itself contain spaces or `)`; every
        # field after the LAST `)` is plain. Field 3 is the first of those, so field 22
        # (starttime) is index 22 - 3 = 19.
        fields = text[text.rfind(")") + 1:].split()
        return f"ticks:{fields[19]}" if len(fields) > 19 else ""
    proc = subprocess.run(  # noqa: S603, S607
        ["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, check=False,
        env=_ps_env(),
    )
    out = proc.stdout.strip()
    if proc.returncode != 0 or not out:
        return ""
    return "utc:" + "_".join(out.split())


def _lock_reason() -> str:
    """This process's identity, for `git worktree lock --reason` at creation time:
    `dkd pid=<pid> start=<process start time> host=<hostname>`. Read back by
    `_worktree_owner_alive` at prune time to tell a live owner from a dead one — the pid
    alone is not enough once it can be reused."""
    pid = os.getpid()
    return f"dkd pid={pid} start={_process_start_time(pid)} host={socket.gethostname()}"


def _worktree_owner_alive(reason: str) -> bool:
    """True unless a `git worktree lock` reason written by `_lock_reason` PROVES its owner
    is gone. Pruning a live walk's worktree destroys work in progress; leaving a dead
    one's for a later walk costs nothing, so every doubt resolves to "alive":

    - a DIFFERENT host (compared case-insensitively — macOS reports its own name with
      varying case, and renames itself on network changes): alive. Its pid means nothing
      here, so nothing here can prove it dead. The cost: a worktree whose owner died
      before this machine was renamed is never swept automatically; `git worktree
      unlock` it by hand.
    - this host, pid alive, start time comparable and equal, unknown, or from round 3's
      locale-dependent format (no `ticks:`/`utc:` prefix): alive.
    - this host, pid alive, but a comparable start time that differs: the pid was reused
      by a different process — dead.
    - this host, pid gone: dead.
    - unreadable, or a pid no process can have: alive — a doubt, not a death.
    - empty or unparseable (no `pid=`): not a lock this code wrote — orphan, as round 3.
    """
    if reason == _UNREADABLE_LOCK:
        return True  # locked, but we can't see by whom: a doubt, so alive
    if not reason:
        return False
    pid_m = re.search(r"\bpid=(\d+)", reason)
    if not pid_m:
        return False
    pid = int(pid_m.group(1))
    host_m = re.search(r"\bhost=(\S+)", reason)
    if host_m and host_m.group(1).casefold() != socket.gethostname().casefold():
        return True  # another machine's pid: not ours to judge, so never ours to prune
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass  # exists, just not ours to signal — still alive
    except (OverflowError, ValueError):
        return True  # a pid no process can have: a corrupt lock is a doubt, not a death
    except OSError:
        return False
    start_m = re.search(r"\bstart=(\S*)", reason)
    recorded = start_m.group(1) if start_m else ""
    if not recorded.startswith(("ticks:", "utc:")):
        return True  # none recorded, or round 3's TZ/locale-dependent one: can't compare
    current = _process_start_time(pid)
    if current and current.split(":", 1)[0] == recorded.split(":", 1)[0] and current != recorded:
        return False  # same pid, but a different process now — the owner is gone
    return True


#: `_admin_lock_reasons` records a `locked` file it could not read as this, so the prune
#: treats the owner as alive instead of mistaking the lock for an empty one.
_UNREADABLE_LOCK = "\0unreadable"


#: Files in a worktree's git ADMIN dir (`<git-common-dir>/worktrees/<id>/`), never in its
#: working tree — so they can't be committed, can't read as task work, and follow the
#: worktree through `git worktree move` (`preserve_rejected`). The branch is named after
#: a placeholder made before the executor exists (`make_run_id(task_id, "wt")`); the
#: ledger only knows the executor's own run id, so that id is written here the moment
#: the executor has one (`record_worktree_run_id`), and the task id at creation.
_RUN_ID_FILE = ".dk-run-id"
_TASK_ID_FILE = ".dk-task-id"


def _worktree_admin_dir(path: Path) -> Path | None:
    """`<git-common-dir>/worktrees/<id>` for a linked worktree, from its `.git` file
    (`gitdir: <admin dir>`). No subprocess: this is called from inside the executor."""
    try:
        text = (Path(path) / ".git").read_text()
    except OSError:
        return None  # not a linked worktree (a main checkout's `.git` is a directory)
    m = re.match(r"gitdir:\s*(.+)", text.strip())
    if not m:
        return None
    admin = Path(m.group(1).strip())
    return admin if admin.is_absolute() else (Path(path) / admin).resolve()


def _write_admin_file(path: Path, name: str, value: str) -> None:
    admin = _worktree_admin_dir(path)
    if admin is not None and admin.is_dir():
        (admin / name).write_text(value + "\n")


def _read_admin_file(path: Path, name: str) -> str | None:
    admin = _worktree_admin_dir(path)
    if admin is None:
        return None
    try:
        return (admin / name).read_text().strip() or None
    except OSError:
        return None


def record_worktree_run_id(path: Path, run_id: str) -> None:
    """Record the ledger run id now working in the worktree at `path` (the latest wins: an
    escalation's later attempt replaces an earlier one's). A no-op outside a linked
    worktree. Best-effort: never fails the run it is bookkeeping for."""
    try:
        _write_admin_file(path, _RUN_ID_FILE, run_id)
    except OSError:
        pass


def worktree_run_id(path: Path) -> str | None:
    """The run id `record_worktree_run_id` left for this worktree, or None if no run got
    that far (a crash before the executor started)."""
    return _read_admin_file(path, _RUN_ID_FILE)


def worktree_task_id(path: Path) -> str | None:
    return _read_admin_file(path, _TASK_ID_FILE)


_PLACEHOLDER = re.compile(r"\d{4}-\d\d-\d\dT\d\d-\d\d-\d\dZ-(?P<task>.+)-[0-9a-f]{8}")


def ledger_ids(path: Path, placeholder: str) -> tuple[str, str, str | None]:
    """`(preserve_key, ledger_id, task_id)` for a worktree whose branch carries
    `placeholder`, for preserving it and pointing the ledger at it:

    - the executor's real run id, when one was recorded: preserved under
      `runs/<run id>/rejected`, recorded on that run's own ledger row;
    - otherwise (no run ever started) the ledger row is the TASK id, what
      `dkify implement recover <task id>` can find, while the directory keeps the unique
      placeholder so two such orphans of one task never collide on disk.

    The task id comes from `.dk-task-id`, or — for a worktree made before that file
    existed — from the placeholder itself (`<ts>-<task id>-<hash>`)."""
    real = worktree_run_id(path)
    task = worktree_task_id(path)
    if task is None:
        m = _PLACEHOLDER.fullmatch(placeholder)
        task = m.group("task") if m else None
    if real:
        return real, real, task
    return placeholder, task or placeholder, task


@functools.lru_cache(maxsize=1)
def _git_version() -> tuple[int, ...]:
    proc = subprocess.run(["git", "--version"], capture_output=True, text=True,  # noqa: S603, S607
                          check=False, env=project_env())
    m = re.search(r"(\d+)\.(\d+)", proc.stdout)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def _add_supports_lock_reason() -> bool:
    """`git worktree add --lock --reason <r>` — `--reason` on `add` arrived in git 2.33
    (`--lock` alone in 2.17). Below that, `create_worktree` adds, then locks."""
    return _git_version() >= (2, 33)


def create_worktree(
    repo_root: Path, *, run_id: str, parent_branch: str | None = None,
    task_id: str | None = None,
) -> Worktree:
    """Create a new worktree at .dk/telemetry/worktrees/<run_id>/ on a fresh branch, and
    `git worktree lock` it with this process's identity (`_lock_reason`) so
    `prune_orphan_task_worktrees` can tell a live worktree from an orphan later. The lock
    itself is best-effort: a failure here still leaves a perfectly usable worktree, only
    without that liveness signal, so it errs toward being pruned as any OTHER pre-this-
    feature leftover would be — a warning, not a reason to fail the task."""
    base = repo_root / ".dk" / "telemetry" / "worktrees" / run_id
    base.parent.mkdir(parents=True, exist_ok=True)
    if base.exists():
        raise RuntimeError(f"worktree path already exists: {base}")
    parent = parent_branch or _current_branch(repo_root)
    branch = f"dkd/wt/{run_id}"
    reason = _lock_reason()
    with _ADMIN_LOCK:
        locked = False
        if _add_supports_lock_reason():
            # One git call: the worktree is never visible to a concurrent prune unlocked.
            proc = _run(["git", "worktree", "add", "--lock", "--reason", reason,
                         "-b", branch, str(base), parent], cwd=repo_root)
            locked = proc.returncode == 0
            if proc.returncode == 129:  # usage error: this git lacks the option after all
                proc = _run(["git", "worktree", "add", "-b", branch, str(base), parent],
                            cwd=repo_root)
        else:
            proc = _run(["git", "worktree", "add", "-b", branch, str(base), parent],
                        cwd=repo_root)
        if proc.returncode != 0:
            raise RuntimeError(_failure("git worktree add failed", proc))
        if not locked:
            # Older git: add, then lock. `_ADMIN_LOCK` closes the gap against this
            # process's own prune; another process's prune could still see it unlocked
            # for that instant — the reason git >= 2.33 takes the one-call path above.
            lock = _run(["git", "worktree", "lock", str(base), "--reason", reason],
                        cwd=repo_root)
            if lock.returncode != 0:
                import sys
                sys.stderr.write(f"dkd: could not lock worktree {base}: "
                                 f"{lock.stdout.strip()} {lock.stderr.strip()}\n")
    if task_id:
        try:
            _write_admin_file(base, _TASK_ID_FILE, task_id)
        except OSError:
            pass
    return Worktree(path=base, branch=branch, parent_branch=parent)


def remove_worktree(repo_root: Path, wt: Worktree, *, force: bool = False) -> None:
    args = ["git", "worktree", "remove", str(wt.path)]
    if force:
        args.insert(3, "--force")
    with _ADMIN_LOCK:
        # A locked worktree refuses a plain remove; unlock first rather than reaching for
        # `-f -f` so a stray lock never survives normal cleanup (harmless if not locked).
        _run(["git", "worktree", "unlock", str(wt.path)], cwd=repo_root)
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

    Fails CLOSED: if `rev-list` itself cannot answer (a bad or missing parent ref, an
    orphan whose recorded parent no longer exists), that is reason to preserve, not
    reason to guess "nothing to preserve" and let a caller discard real work unseen.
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
    if ahead.returncode != 0:
        return True  # fail closed: preserve rather than risk discarding real work
    try:
        return int(ahead.stdout.strip() or "0") > 0
    except ValueError:
        return True


_AUTHOR_LINE = re.compile(r"^(author|committer) (.*) <(.*)> (\d+ [+-]\d{4})$")


def _drop_owned_changes(wt: Worktree, onto: str, owned: tuple[str, ...]) -> str | None:
    """Rewrite wt.branch so none of its commits changes an `owned` path, then check the
    rewrite out in the worktree. Returns the ORIGINAL tip, or None when no commit touched
    an owned path (nothing was rewritten).

    Each commit keeps its message, author, committer and dates; only its tree changes:
    every owned path carries the merge-base's copy (absent if the base had none). So a
    lane that ticked, edited, deleted or renamed tasks.md lands none of that, and the
    rebase has nothing of it to conflict on. Everything is built with plumbing into a
    private index; the branch moves only at the end, by `reset --keep`, which refuses
    rather than clobbering an uncommitted change. A failure before then leaves the lane
    exactly as it was.
    """
    base = _run(["git", "merge-base", "HEAD", onto], cwd=wt.path)
    orig = _run(["git", "rev-parse", "HEAD"], cwd=wt.path)
    if base.returncode != 0 or orig.returncode != 0:
        raise RuntimeError(_failure(f"merge_back: could not find the base of {wt.branch}",
                                    base if base.returncode else orig))
    base_sha, orig_sha = base.stdout.strip(), orig.stdout.strip()
    touched = _run(["git", "rev-list", f"{base_sha}..{orig_sha}", "--", *owned], cwd=wt.path)
    if touched.returncode != 0:
        raise RuntimeError(_failure("merge_back: could not list the lane's commits", touched))
    if not touched.stdout.strip():
        return None

    def git(*args: str, env: dict[str, str] | None = None, input: str | None = None) -> str:
        proc = _run(["git", *args], cwd=wt.path, env=env, input=input)
        if proc.returncode != 0:
            raise RuntimeError(_failure(f"merge_back: git {args[0]} failed while dropping "
                                        f"{wt.branch}'s changes to {', '.join(owned)}", proc))
        return proc.stdout

    base_entries = {}
    for rel in owned:
        entry = git("ls-tree", base_sha, "--", rel).strip()
        if entry:
            meta, _tab, _path = entry.partition("\t")
            mode, _type, obj = meta.split()
            base_entries[rel] = f"{mode},{obj},{rel}"

    admin = _worktree_admin_dir(wt.path)
    index = (admin or wt.path) / "dkd-owned-index"
    genv = {"GIT_INDEX_FILE": str(index)}
    rewritten: dict[str, str] = {}
    try:
        for line in git("rev-list", "--reverse", "--topo-order", "--parents",
                        f"{base_sha}..{orig_sha}").splitlines():
            sha, *parents = line.split()
            git("read-tree", sha, env=genv)
            for rel in owned:
                if rel in base_entries:
                    git("update-index", "--add", "--cacheinfo", base_entries[rel], env=genv)
                else:
                    git("update-index", "--force-remove", "--", rel, env=genv)
            tree = git("write-tree", env=genv).strip()
            raw = git("cat-file", "commit", sha)
            headers, _sep, message = raw.partition("\n\n")
            cenv = {}
            for header in headers.splitlines():
                m = _AUTHOR_LINE.match(header)
                if m:
                    who = "AUTHOR" if m.group(1) == "author" else "COMMITTER"
                    cenv.update({f"GIT_{who}_NAME": m.group(2), f"GIT_{who}_EMAIL": m.group(3),
                                 f"GIT_{who}_DATE": m.group(4)})
            args = ["commit-tree", tree]
            for parent in parents:
                args += ["-p", rewritten.get(parent, parent)]
            rewritten[sha] = git(*args, "-F", "-", env=cenv, input=message).strip()
    finally:
        index.unlink(missing_ok=True)
    git("reset", "-q", "--keep", rewritten[orig_sha])
    return orig_sha


def merge_back(
    repo_root: Path, wt: Worktree, *, allow_ff_only: bool = True, owned: tuple[str, ...] = (),
) -> str:
    """Land wt.branch on wt.parent_branch: rebase, then fast-forward. Returns the landed
    tip (the rebased task commit).

    The task branch is rebased onto the parent's CURRENT tip inside the dkd-owned task
    worktree, never in the user's checkout; main then only fast-forwards. History stays
    linear, no merge is built in the user's tree, and a fast-forward carries the user's
    unrelated staged changes through untouched. Every task of a wave branches from the
    same tip, so without the rebase all but the first needed a merge. A rebase conflict
    is aborted — the branch is left exactly as it was — and raised with git's output.

    `owned` names files the TARGET owns (paths relative to `repo_root`): the feature's
    tasks.md, which dkd ticks itself after the wave (#391, as swarm does since #384). The
    lane's changes to them are dropped before the rebase (`_drop_owned_changes`), so an
    agent that ticked or edited its own row cannot conflict with the next lane's. A
    conflict in any other file still fails exactly as before.
    """
    with _ADMIN_LOCK:  # checkout and rebase list the worktrees (see _ADMIN_LOCK)
        _run(["git", "checkout", wt.parent_branch], cwd=repo_root)
        tip = _run(["git", "rev-parse", wt.parent_branch], cwd=repo_root).stdout.strip()
        orig = None
        if owned and tip:
            prefix = _run(["git", "rev-parse", "--show-prefix"], cwd=repo_root).stdout.strip()
            orig = _drop_owned_changes(wt, tip, tuple(prefix + rel for rel in owned))
        if allow_ff_only and tip:
            rebase = _run(["git", "rebase", tip], cwd=wt.path)
            if rebase.returncode != 0:
                _run(["git", "rebase", "--abort"], cwd=wt.path)
                if orig:  # put back the lane's own commits, for forensics and recovery
                    _run(["git", "reset", "-q", "--keep", orig], cwd=wt.path)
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
            _run(["git", "worktree", "unlock", str(target)], cwd=repo_root)
            _run(["git", "worktree", "remove", "--force", str(target)], cwd=repo_root)
            if target.exists():
                shutil.rmtree(target)
            _run(["git", "worktree", "prune"], cwd=repo_root)
        # A locked worktree refuses `worktree move`; unlock first (harmless if it was
        # never locked) rather than `move -f -f`, which would carry the OLD owner's now-
        # stale lock reason onto the preserved copy forever.
        _run(["git", "worktree", "unlock", str(wt.path)], cwd=repo_root)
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


@dataclass(frozen=True)
class _ListedWorktree:
    path: Path
    branch: str | None          # None for a detached or bare entry
    locked_reason: str | None   # None = not locked; "" = locked with no reason recorded


def _parse_worktree_list(porcelain: str) -> list[_ListedWorktree]:
    """Every entry from `git worktree list --porcelain`, including its lock state — the
    porcelain format already carries a `locked[ <reason>]` line per entry, so this is the
    only listing call `prune_orphan_task_worktrees` needs."""
    entries: list[_ListedWorktree] = []
    path: Path | None = None
    branch: str | None = None
    locked: str | None = None

    def flush() -> None:
        if path is not None:
            entries.append(_ListedWorktree(path=path, branch=branch, locked_reason=locked))

    for line in porcelain.splitlines():
        if line.startswith("worktree "):
            flush()
            path, branch, locked = Path(line[len("worktree "):]), None, None
        elif line.startswith("branch "):
            branch = line[len("branch "):].removeprefix("refs/heads/")
        elif line == "locked":
            locked = ""
        elif line.startswith("locked "):
            locked = line[len("locked "):]
    flush()
    return entries


def _admin_lock_reasons(repo_root: Path) -> dict[Path, str | None]:
    """Every linked worktree's lock state, read straight from git's admin dir:
    `<git-common-dir>/worktrees/<id>/locked` (absent = unlocked; its content = the
    reason), keyed by the worktree's resolved path (from that admin dir's `gitdir` file,
    which names the worktree's own `.git`).

    Not `worktree list --porcelain`'s `locked` line: git before ~2.31 doesn't print it,
    and reading that silence as "unlocked" would prune a live walk's worktree. The
    `locked` file is what `git worktree lock` itself writes, in every git that has it."""
    proc = _run(["git", "rev-parse", "--git-common-dir"], cwd=repo_root)
    if proc.returncode != 0:
        return {}
    admin_root = (repo_root / proc.stdout.strip()) / "worktrees"
    reasons: dict[Path, str | None] = {}
    if not admin_root.is_dir():
        return reasons
    for admin in admin_root.iterdir():
        try:
            gitdir = Path((admin / "gitdir").read_text().strip())
        except OSError:
            continue
        if not gitdir.is_absolute():
            gitdir = admin / gitdir
        locked = admin / "locked"
        try:
            reason: str | None = locked.read_text().strip() if locked.exists() else None
        except OSError:
            reason = _UNREADABLE_LOCK
        reasons[gitdir.parent.resolve()] = reason
    return reasons


def _branch_parent(repo_root: Path, branch: str) -> str | None:
    """Best-effort: the branch's OWN reflog records "branch: Created from <parent>" the
    moment `git worktree add -b` makes it — the actual parent it branched from, which is
    not necessarily whatever is checked out in `repo_root` right now (another wave may
    have moved on, or this orphan may predate the current walk entirely). `None` if that
    entry is missing (an old git, a branch made some other way, a pruned reflog); callers
    fall back to the CURRENT branch, an approximation, not a guarantee."""
    proc = _run(["git", "log", "-g", "--format=%gs", branch, "--"], cwd=repo_root)
    if proc.returncode != 0:
        return None
    for line in reversed(proc.stdout.splitlines()):  # oldest reflog entry = creation
        if line.startswith("branch: Created from "):
            return line[len("branch: Created from "):].strip() or None
    return None


def prune_orphan_task_worktrees(repo_root: Path) -> list[Path]:
    """Sweep LIVE `dkd/wt/*` task worktrees under `.dk/telemetry/worktrees/` that a hard
    kill (SIGKILL, power) left behind (DK-OS-v3's T020). Call this at walk start, before
    `_run_wave_parallel` creates anything of its own.

    NEVER touches `.dk/telemetry/runs/*/rejected`: those are already-preserved, valid
    worktrees `preserve_rejected` moved out of the live tree on purpose. An earlier
    version of this swept every `dkd/wt/*` worktree regardless of path and re-triaged
    already-preserved ones too — same branch prefix, so it matched them — colliding two
    different runs on the shared literal name `rejected` (`path.name`, not the branch,
    was used as the run-id) and force-removing whichever was preserved first. Restricting
    to the live root, and reading the run-id from the branch (`dkd/wt/<run_id>`) rather
    than the directory name, fixes both at once.

    Ownership: `create_worktree` locks every worktree it makes with this process's pid,
    start time (best-effort, TZ/locale-independent) and hostname (`_lock_reason`). A
    worktree here that is unlocked, or locked on THIS host by a pid that is provably dead
    — or, where a comparable start time was captured, has since been reused by a
    different process — is treated as an orphan. Anything else is left alone: a live
    lock, including a CONCURRENT walk's own in-progress worktree, and any lock from a
    different host, whose liveness can't be judged from here (`_worktree_owner_alive`).

    Each orphan is triaged exactly like an interrupted in-flight task
    (`worktree_has_changes`, against its OWN recorded parent branch where that can be
    recovered — `_branch_parent` — falling back to this walk's current branch only when
    it can't): real work is preserved (`preserve_rejected`) and pointed at from the main
    ledger (`record_retained`, under the executor's REAL run id where one was recorded,
    else the task id — `ledger_ids` — so `dkify implement recover` can find it); an empty one is
    removed along with its throwaway branch (`discard_worktree`). Finishes with
    `git worktree prune` so a worktree whose directory already vanished doesn't linger in
    `.git/worktrees/`. Never raises: a leftover from a hard kill is not worth crashing a
    walk's start over.
    """
    # git reports every worktree path fully resolved; a root reached through a symlink
    # (macOS's /tmp → /private/tmp) would otherwise match none of them.
    repo_root = Path(repo_root).resolve()
    live_root = repo_root / ".dk" / "telemetry" / "worktrees"
    with _ADMIN_LOCK:
        listing = _run(["git", "worktree", "list", "--porcelain"], cwd=repo_root).stdout
        locks = _admin_lock_reasons(repo_root)
        candidates = [
            replace(w, locked_reason=locks.get(w.path.resolve(), w.locked_reason))
            for w in _parse_worktree_list(listing)
            if w.branch and w.branch.startswith("dkd/wt/") and w.path.is_relative_to(live_root)
        ]
    handled: list[Path] = []
    for w in candidates:
        if not w.path.is_dir():
            continue  # already gone; `worktree prune` below clears its admin entry
        if w.locked_reason is not None and _worktree_owner_alive(w.locked_reason):
            continue  # a live process — this walk or a concurrent one — owns it
        placeholder = w.branch.removeprefix("dkd/wt/")  # type: ignore[union-attr]
        run_id, ledger_id, task_id = ledger_ids(w.path, placeholder)
        parent = _branch_parent(repo_root, w.branch) or _current_branch(repo_root)  # type: ignore[arg-type]
        wt = Worktree(path=w.path, branch=w.branch, parent_branch=parent)  # type: ignore[arg-type]
        with _ADMIN_LOCK:
            _run(["git", "worktree", "unlock", str(w.path)], cwd=repo_root)
        try:
            if worktree_has_changes(wt):
                target = preserve_rejected(repo_root, wt, run_id)
                try:
                    from dkd.agent.executor import record_retained

                    record_retained(repo_root, ledger_id, worktree=target,
                                    branch=wt.branch, task_id=task_id)
                except ImportError:
                    pass
            else:
                discard_worktree(repo_root, wt)
            handled.append(w.path)
        except Exception as exc:  # best-effort: never fail a walk's start over this
            import sys
            sys.stderr.write(f"dkd: could not prune orphan worktree {w.path}: {exc}\n")
    with _ADMIN_LOCK:
        _run(["git", "worktree", "prune"], cwd=repo_root)
    return handled
