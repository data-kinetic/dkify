"""The per-project worktree setup hook (#424). Standard library ONLY.

A fresh task worktree (`git worktree add`) has none of the project's gitignored build
outputs: the generated Prisma client, built workspace packages' `dist/`, `node_modules`.
The gates then fail to resolve workspace imports until the agent itself runs the build,
spending turns on every task and risking a false gate failure when it does not.
`execution.worktree_setup` in `.dk/config.yaml` names the commands that build them:

    execution:
      worktree_setup: pnpm install --prefer-offline && pnpm -r build
      worktree_setup_timeout_s: 600      # seconds, for all the commands together

THE ONE COPY. dkd imports this module as `dkd.worktree_setup` (its waves); the dkify engine
loads THIS SAME FILE from the templates tree it ships (`packaged_dkd_module`), for swarm
lanes and `implement run`'s task worktrees. Nothing here imports dkify or dkd, reads a file
of config, or picks an environment: the caller passes the `execution:` block and the
scrubbed project env (`dkd.envscrub.project_env` / `gates.project_environment`).

ISOLATION. The setup's effects must never count as the task's work. Its outputs have to be
gitignored: the tree's tracked state (HEAD, and every path `git status` lists, with its
content) is snapshotted before and after, and ANY difference fails the setup, naming the
files. So the task's pre-state, taken after this returns, is exactly the checkout the
agent starts from, and the task diff, scope checks, Jev and saved attempts see only what
changed after setup. Gitignored outputs are invisible to all of them, and the engine's
scoped rollback never cleans an ignored path, so they also survive a retry.
"""

from __future__ import annotations

import hashlib
import os
import signal
import subprocess
import tempfile
import time
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path

#: Seconds all the setup commands together may take. A cold `pnpm install` and a build of
#: every workspace package fits; a hung registry does not hold a lane forever.
DEFAULT_TIMEOUT_S = 600

#: How much of the setup's combined output the transcript and the failure keep.
OUTPUT_TAIL_CHARS = 4000

#: How many changed paths a failure names before it says "and N more".
_NAMED = 10

_HEAD = "\0HEAD"  # the snapshot key for HEAD; no path can contain a NUL


@dataclass(frozen=True)
class SetupConfig:
    commands: tuple[str, ...]
    timeout_s: int = DEFAULT_TIMEOUT_S


def settings(execution: object) -> SetupConfig | None:
    """The setup `execution:` declares, or None when it declares none (today's behaviour).

    `worktree_setup` is one shell command or a list of them. A value of any other shape
    raises `ValueError`: running a half-read setup would fail the gates in a way that
    looks like the task's fault. `worktree_setup_timeout_s` is read leniently, like the
    other `execution` timeouts: anything but a positive integer is the default, and
    `dkify config validate` reports it.
    """
    if not isinstance(execution, Mapping):
        return None
    raw = execution.get("worktree_setup")
    if raw is None:
        return None
    items = [raw] if isinstance(raw, str) else raw
    if not isinstance(items, list) or not all(isinstance(c, str) for c in items):
        raise ValueError("execution.worktree_setup must be a shell command or a list of "
                         f"them, got {type(raw).__name__}")
    commands = tuple(c.strip() for c in items if c.strip())
    if not commands:
        return None
    timeout = execution.get("worktree_setup_timeout_s")
    if type(timeout) is not int or timeout <= 0:
        timeout = DEFAULT_TIMEOUT_S
    return SetupConfig(commands, timeout)


@dataclass(frozen=True)
class SetupResult:
    ok: bool
    commands: tuple[str, ...]
    elapsed_ms: int
    output: str                        # the tail of every command's stdout and stderr
    failed_command: str | None = None
    exit_code: int | None = None
    timed_out: bool = False
    changed: tuple[str, ...] = ()      # tracked state the setup changed
    reason: str | None = None          # why it failed, for the blocker

    def event(self) -> dict:
        """The transcript event's fields."""
        return {k: (list(v) if isinstance(v, tuple) else v) for k, v in asdict(self).items()}


def _git(root: Path, env: Mapping[str, str], *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, check=False,  # noqa: S603
                          env=dict(env))


def tracked_state(root: Path, env: Mapping[str, str]) -> dict[str, str]:
    """HEAD, plus every path `git status` lists (modified, staged, deleted, untracked and
    not ignored) with its status and a hash of its content. Ignored paths are not in it."""
    root = Path(root)
    state = {_HEAD: _git(root, env, "rev-parse", "HEAD").stdout.decode().strip()}
    raw = _git(root, env, "status", "--porcelain=v1", "-z", "--untracked-files=all").stdout
    entries = raw.decode("utf-8", "surrogateescape").split("\0")
    i = 0
    while i < len(entries):
        entry = entries[i]
        i += 1
        if len(entry) < 4:
            continue
        code, rel = entry[:2], entry[3:]
        _add(state, rel, f"{code}:{_digest(root / rel)}")
        if ("R" in code or "C" in code) and i < len(entries):
            # A staged rename or copy: the SOURCE follows as its own entry. Recorded too,
            # so a setup that `git mv`s a clean file shows both paths as changed and
            # `restore` puts the source back, not only removes the destination.
            source = entries[i]
            i += 1
            _add(state, source, f"{code}<-:{_digest(root / source)}")
    return state


def _add(state: dict[str, str], rel: str, value: str) -> None:
    """One path can be listed twice (a rename's source, re-created untracked)."""
    state[rel] = f"{state[rel]}|{value}" if rel in state else value


#: `_digest` reads a file this much at a time: an in-place run's untracked files can be a
#: multi-gigabyte corpus (#55), and none of it may be read into memory whole.
_CHUNK = 1 << 20


def _digest(path: Path) -> str:
    try:
        if path.is_symlink():
            return "link:" + os.readlink(path)
        if path.is_file():
            digest = hashlib.sha256()
            with path.open("rb") as fh:
                while chunk := fh.read(_CHUNK):
                    digest.update(chunk)
            return digest.hexdigest()
    except OSError:
        pass
    return "absent" if not path.exists() else "dir"


#: After the group is killed, how long to wait for the shell itself to be reaped.
_REAP_S = 5


def _stop(proc: subprocess.Popen) -> None:
    """Stop the command and everything in its process group, then reap it — bounded, so
    nothing that escaped the group can hold the lane."""
    try:
        if hasattr(os, "killpg"):
            os.killpg(proc.pid, signal.SIGKILL)
        else:  # pragma: no cover — no process groups (Windows)
            proc.kill()
    except (ProcessLookupError, PermissionError):
        pass
    try:
        proc.wait(timeout=_REAP_S)
    except subprocess.TimeoutExpired:  # pragma: no cover — SIGKILL is not ignorable
        pass


def _read_tail(fh) -> str:
    """The end of what a command wrote to its output file."""
    fh.flush()
    size = fh.seek(0, os.SEEK_END)
    fh.seek(max(0, size - OUTPUT_TAIL_CHARS * 4))
    return fh.read().decode("utf-8", "replace")


def _tail(text: str) -> str:
    return text if len(text) <= OUTPUT_TAIL_CHARS else "…" + text[-OUTPUT_TAIL_CHARS:]


def _shown(names: list[str]) -> str:
    return ", ".join(names[:_NAMED]) + (
        f" and {len(names) - _NAMED} more" if len(names) > _NAMED else "")


def _label(key: str) -> str:
    return "HEAD (it committed or checked out)" if key == _HEAD else key


def restore(root: Path, before: dict[str, str], changed: list[str], *,
            env: Mapping[str, str]) -> tuple[list[str], list[str], list[str]]:
    """Undo what a setup changed IN PLACE, relative to the pre-setup snapshot `before`.

    Only a path that was clean before the setup is touched: a tracked file goes back to
    HEAD (index and tree), and a file the setup created that is neither tracked nor
    ignored is deleted. A path already dirty or untracked before the setup is the user's,
    and a moved HEAD cannot be undone safely: both are left as they are and returned as
    `kept`. Ignored paths are never in `changed`, so the setup's real outputs stay.
    Returns `(reverted, removed, kept)`."""
    root = Path(root)
    reverted: list[str] = []
    removed: list[str] = []
    kept: list[str] = []
    for key in changed:
        if key == _HEAD or key in before:
            kept.append(_label(key))
            continue
        in_head = _git(root, env, "cat-file", "-e", f"HEAD:{key}").returncode == 0
        if in_head:
            if _git(root, env, "checkout", "HEAD", "--", key).returncode == 0:
                reverted.append(key)
            else:
                kept.append(key)
            continue
        # New: drop it from the index if the setup staged it, then from the tree.
        _git(root, env, "rm", "-q", "--cached", "--ignore-unmatch", "--", key)
        path = root / key
        try:
            if path.is_symlink() or path.is_file():
                path.unlink()
            removed.append(key)
        except OSError:
            kept.append(key)
            continue
        parent = path.parent
        while parent != root:  # directories the setup made only for this file
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent
    return reverted, removed, kept


def run_setup(worktree: Path, config: SetupConfig, *, env: Mapping[str, str],
              in_place: bool = False) -> SetupResult:
    """Run `config.commands` in `worktree`, in order, each through the shell, under one
    overall timeout. `env` is the scrubbed project env and is required: the setup is the
    project's own toolchain, never the engine's.

    Stops at the first command that fails or runs out of time. Whatever the outcome, the
    tree's tracked state is then compared with the snapshot taken before
    (`tracked_state`): a change fails the setup, and `changed` names what it touched.

    `in_place` — the setup ran in the user's own checkout, not a throwaway worktree. On
    ANY failure there, what it changed is restored (`restore`), so a failed setup never
    leaves the next run refusing an unclean tree; the reason says what was restored and
    what was not. A task worktree is left as it is, for `recover`.
    """
    worktree = Path(worktree)
    before = tracked_state(worktree, env)
    started = time.monotonic()
    deadline = started + config.timeout_s
    output: list[str] = []
    failure: dict = {}

    for command in config.commands:
        output.append(f"$ {command}\n")
        remaining = deadline - time.monotonic()
        # Output goes to a FILE, never a pipe. A pipe is read until EOF, and a daemon the
        # setup starts in its own session (turbo, gradle, sccache) keeps it open after the
        # command exits and after the group is killed: the lane would hang past its
        # timeout. `wait` watches the command itself, so the timeout holds.
        with tempfile.TemporaryFile() as fh:
            proc = subprocess.Popen(command, shell=True, cwd=worktree, env=dict(env),  # noqa: S602 — the project's own configured command
                                    stdin=subprocess.DEVNULL, stdout=fh,
                                    stderr=subprocess.STDOUT, start_new_session=True)
            try:
                proc.wait(timeout=max(remaining, 0.001))
            except subprocess.TimeoutExpired:
                _stop(proc)
                output.append(_read_tail(fh))
                failure = {"failed_command": command, "timed_out": True,
                           "reason": f"the worktree setup did not finish within "
                                     f"{config.timeout_s}s "
                                     f"(execution.worktree_setup_timeout_s); "
                                     f"stopped `{command}`"}
                break
            output.append(_read_tail(fh))
        if proc.returncode != 0:
            failure = {"failed_command": command, "exit_code": proc.returncode,
                       "reason": f"the worktree setup command `{command}` exited "
                                 f"{proc.returncode}"}
            break

    after = tracked_state(worktree, env)
    changed = sorted(k for k in before.keys() | after.keys()
                     if before.get(k) != after.get(k))
    names = [_label(k) for k in changed]
    if changed and not failure:
        failure = {"exit_code": 0,
                   "reason": f"the worktree setup changed tracked files: {_shown(names)}. "
                             "Setup may only write gitignored files (add its outputs to "
                             ".gitignore); anything else would count as the task's work"}
    elif changed:
        failure["reason"] += f"; it had changed tracked files: {_shown(names)}"
    if failure and changed and in_place:
        reverted, removed, kept = restore(worktree, before, changed, env=env)
        done = [f"reverted {_shown(reverted)}"] if reverted else []
        done += [f"removed {_shown(removed)}"] if removed else []
        if done:
            failure["reason"] += ". Restored the checkout: " + "; ".join(done)
        if kept:
            failure["reason"] += (
                f". NOT restored, because they were not clean before the setup or cannot "
                f"be undone safely: {_shown(kept)}. Inspect them with `git status` and "
                "clean up by hand before the next run")
    exit_code = failure.pop("exit_code", None if failure else 0)
    return SetupResult(ok=not failure, commands=config.commands,
                       output=_tail("".join(output)),
                       elapsed_ms=int((time.monotonic() - started) * 1000),
                       exit_code=exit_code, changed=tuple(names), **failure)
