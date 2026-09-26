"""The per-project worktree setup hook (#424). Standard library ONLY.

A fresh task worktree (`git worktree add`) has none of the project's gitignored build
outputs: the generated Prisma client, built workspace packages' `dist/`, `node_modules`.
The gates then fail to resolve workspace imports until the agent itself runs the build,
spending turns on every task and risking a false gate failure when it does not.
`execution.worktree_setup` in `.dk/config.yaml` names the commands that build them:

    execution:
      worktree_setup: pnpm install --prefer-offline && pnpm -r build
      worktree_setup_timeout: 600      # seconds, for all the commands together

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
    looks like the task's fault. `worktree_setup_timeout` is read leniently, like the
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
    timeout = execution.get("worktree_setup_timeout")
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
        if "R" in code or "C" in code:
            i += 1  # the rename's source path follows; the destination is the one to hash
        state[rel] = f"{code}:{_digest(root / rel)}"
    return state


def _digest(path: Path) -> str:
    try:
        if path.is_file() and not path.is_symlink():
            return hashlib.sha256(path.read_bytes()).hexdigest()
        if path.is_symlink():
            return "link:" + os.readlink(path)
    except OSError:
        pass
    return "absent" if not path.exists() else "dir"


def _stop(proc: subprocess.Popen) -> None:
    """Stop the command and everything it started (its own process group)."""
    try:
        if hasattr(os, "killpg"):
            os.killpg(proc.pid, signal.SIGKILL)
        else:  # pragma: no cover — no process groups (Windows)
            proc.kill()
    except (ProcessLookupError, PermissionError):
        pass


def _tail(text: str) -> str:
    return text if len(text) <= OUTPUT_TAIL_CHARS else "…" + text[-OUTPUT_TAIL_CHARS:]


def run_setup(worktree: Path, config: SetupConfig, *, env: Mapping[str, str]) -> SetupResult:
    """Run `config.commands` in `worktree`, in order, each through the shell, under one
    overall timeout. `env` is the scrubbed project env and is required: the setup is the
    project's own toolchain, never the engine's.

    Stops at the first command that fails or runs out of time. On success the tree's
    tracked state must be exactly what it was before (`tracked_state`); otherwise the
    setup fails and `changed` names what it touched.
    """
    worktree = Path(worktree)
    before = tracked_state(worktree, env)
    started = time.monotonic()
    deadline = started + config.timeout_s
    output: list[str] = []

    def result(**kw) -> SetupResult:
        return SetupResult(commands=config.commands, output=_tail("".join(output)),
                           elapsed_ms=int((time.monotonic() - started) * 1000), **kw)

    for command in config.commands:
        output.append(f"$ {command}\n")
        remaining = deadline - time.monotonic()
        proc = subprocess.Popen(command, shell=True, cwd=worktree, env=dict(env),  # noqa: S602 — the project's own configured command
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, start_new_session=True)
        try:
            out, _ = proc.communicate(timeout=max(remaining, 0.001))
        except subprocess.TimeoutExpired:
            _stop(proc)
            out, _ = proc.communicate()
            output.append(out.decode("utf-8", "replace"))
            return result(ok=False, failed_command=command, timed_out=True,
                          reason=f"the worktree setup did not finish within "
                                 f"{config.timeout_s}s (execution.worktree_setup_timeout); "
                                 f"stopped `{command}`")
        output.append(out.decode("utf-8", "replace"))
        if proc.returncode != 0:
            return result(ok=False, failed_command=command, exit_code=proc.returncode,
                          reason=f"the worktree setup command `{command}` exited "
                                 f"{proc.returncode}")

    after = tracked_state(worktree, env)
    changed = sorted(k for k in before.keys() | after.keys()
                     if before.get(k) != after.get(k))
    if changed:
        names = ["HEAD (it committed or checked out)" if k == _HEAD else k for k in changed]
        shown = ", ".join(names[:_NAMED]) + (
            f" and {len(names) - _NAMED} more" if len(names) > _NAMED else "")
        return result(ok=False, exit_code=0, changed=tuple(names),
                      reason=f"the worktree setup changed tracked files: {shown}. Setup "
                             "may only write gitignored files (add its outputs to "
                             ".gitignore); anything else would count as the task's work")
    return result(ok=True, exit_code=0)
