"""Tasks clean up after themselves (DKOSPLAT-103). [NOLOG]

2026-10-06: cleaning a 14-core Mac by hand removed 114 orphaned anonymous Docker volumes
(Aug 24 to Oct 2) and 7 test containers whose task worktrees were gone. dk-os's
`scripts/test-db.sh` labels each worktree's Postgres `dkos.test-db=<worktree>`, and
nothing ever removed one.

AFTER EVERY TASK that reached its agent, whatever its outcome (done, failed, rolled
back, cancelled), `TaskCleanup.finish` does two things, in order:

1. `teardown:` from `.dk/gates.yaml`, when declared. One shell command runs in the
   task's tree with the gate environment (`DK_RUN_ID`, `DK_TASK_ID`, `DK_WORKTREE`, …),
   in its own process group, under its `timeout_s`. Its output goes to the task's
   transcript, and a failure is also said on stderr. It runs while a stop is in
   progress too: cleaning up is what a stop needs.
2. Docker containers labelled `dk.run=<the task's run>` are removed with their anonymous
   volumes (`docker rm -fv`), and so are volumes carrying the label. This happens only
   when a `docker` binary is on PATH and its daemon answers. A removal that fails is an
   error on stderr and in the transcript, and names `dkify clean` as the way to finish.

A TASK IS LIVE while it holds `~/.dk/tasks/<run_id>.lock`, an flock the kernel drops if
dkify dies. `dkify clean` reads it to tell a finished run from a running one. The ledger
cannot: a task's record is ended when its agent ends, before its gates and teardown.

THE LABELS a project puts on what its gates start: `dk.run=$DK_RUN_ID`,
`dk.task=$DK_TASK_ID`, `dk.worktree=$DK_WORKTREE`. `dkify clean` removes only what carries
`dk.run`, unless a project rule says otherwise: a key in `clean.worktree_labels` whose
value is a worktree path that is gone (dk-os's old per-worktree `dkos.test-db=<path>`
containers). Any label valued `shared` protects a resource from everything here: dk-os
runs one shared test container (`dkos.test-db=shared`) holding every worktree's database,
which a label cannot describe, so the project reaps those itself, through
`clean.command` (e.g. `bash scripts/test-db.sh --reap --yes`) and per task through
`teardown:` (`bash scripts/test-db.sh --teardown`). A resource with none of these labels
is never touched.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO

LABEL_RUN = "dk.run"
LABEL_TASK = "dk.task"
LABEL_WORKTREE = "dk.worktree"

#: A label with this value marks a resource every worktree shares: dk-os's one
#: `dkos-test-pg-shared` (`dkos.test-db=shared`) holds each worktree's database. Nothing
#: here ever removes it, not `dkify clean` and not a task's own reap. ANY label counts,
#: declared or not, so where `dkify clean` runs from cannot decide it.
SHARED = "shared"


def _shared(labels: Mapping[str, str]) -> str | None:
    """The `key=shared` label that protects this resource, if it carries one."""
    for key, value in sorted(labels.items()):
        if value == SHARED:
            return f"{key}={SHARED}"
    return None

#: Seconds one `docker` call may take.
DOCKER_TIMEOUT_S = 120
#: Seconds `dkify clean` lets the project's `clean.command` run.
CLEAN_COMMAND_TIMEOUT_S = 600

#: What a `docker` CLI prints when there is no daemon to talk to: nothing can be running.
_NO_DAEMON = re.compile(r"cannot connect to the docker daemon|is the docker daemon running|"
                        r"error during connect|docker desktop is not running", re.I)


# ---------- the project's rules ----------

@dataclass(frozen=True)
class CleanSettings:
    """`clean:` in `.dk/config.yaml`, read leniently (`dkify config validate` reports)."""

    worktree_labels: tuple[str, ...] = ()
    #: The project's own reaper, run by `dkify clean`, e.g. dk-os's
    #: `bash scripts/test-db.sh --reap --yes` for the databases inside its shared container.
    command: str | None = None
    #: What `dkify clean --dry-run` runs instead (`... --reap`); unset, it only says what
    #: `command` would be.
    dry_run_command: str | None = None


def clean_settings(project_root: Path | None) -> CleanSettings:
    if project_root is None:
        return CleanSettings()
    from dkify.config import read_config

    block = read_config(project_root).get("clean")
    block = block if isinstance(block, dict) else {}
    keys = block.get("worktree_labels")
    keys = tuple(k for k in keys if isinstance(k, str) and k) if isinstance(keys, list) else ()

    def text(name: str) -> str | None:
        value = block.get(name)
        return value if isinstance(value, str) and value.strip() else None

    return CleanSettings(keys, text("command"), text("dry_run_command"))


# ---------- the task lock ----------

def task_lock_dir() -> Path:
    return Path.home() / ".dk" / "tasks"


def _lock_path(run_id: str) -> Path:
    return task_lock_dir() / f"{run_id}.lock"


def hold(run_id: str, record: Mapping[str, str]) -> IO[str]:
    """Mark the task live until `release`. Keep the handle open to hold it."""
    path = _lock_path(run_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        handle.seek(0)
        handle.truncate()
        handle.write(json.dumps({"pid": os.getpid(), "host": socket.gethostname(), **record}))
        handle.flush()
    except BaseException:
        handle.close()
        raise
    return handle


def release(handle: IO[str] | None, run_id: str) -> None:
    if handle is None:
        return
    try:
        _lock_path(run_id).unlink(missing_ok=True)  # still held: no prober can mistake it
    except OSError:
        pass
    try:
        fcntl.flock(handle, fcntl.LOCK_UN)
    finally:
        handle.close()


def live(run_id: str) -> bool:
    """Whether a dkify process holds this task's lock now. The kernel decides."""
    try:
        handle = _lock_path(run_id).open("r")
    except (FileNotFoundError, NotADirectoryError):
        return False
    with handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(handle, fcntl.LOCK_UN)
    return False


# ---------- teardown ----------

@dataclass(frozen=True)
class Teardown:
    command: str
    timeout_s: int = 120


def run_teardown(spec: Teardown, root: Path, env: Mapping[str, str]) -> dict:
    """Run the teardown command once and describe it as a transcript event.

    Its own session, so a timeout or an interrupt ends its whole group
    (`agent_process.terminate`). Not `agent_process.run`, which refuses to start
    anything while a stop is in progress, and a stop is exactly when this must run.
    Output goes to a file, never a pipe: a daemon the command leaves behind would hold a
    pipe open and the wait would outlast the timeout.
    """
    import tempfile

    from dkify.ledger.store import redact_text
    from dkify.runtime import agent_process

    start = time.monotonic()
    exit_code: int | None = None
    timed_out = False
    with tempfile.TemporaryFile() as out:
        try:
            proc = subprocess.Popen(  # the project's own configured command
                ["/bin/sh", "-c", spec.command], cwd=str(root), env=dict(env),
                stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                start_new_session=True)
        except OSError as exc:
            return {"command": spec.command, "exit_code": None, "elapsed_ms": 0,
                    "output": f"could not start: {exc}"}
        try:
            exit_code = proc.wait(timeout=spec.timeout_s)
            agent_process.terminate(proc, grace=1.0)  # what it left behind goes too
        except subprocess.TimeoutExpired:
            timed_out = True
            agent_process.terminate(proc)
        except BaseException:
            agent_process.terminate(proc)
            raise
        out.seek(0)
        output = out.read()[-4096:].decode("utf-8", errors="replace")
    event = {"command": spec.command, "exit_code": exit_code,
             "elapsed_ms": int((time.monotonic() - start) * 1000),
             "output": redact_text(output)}
    if timed_out:
        event["timed_out"] = f"after {spec.timeout_s}s"
    return event


# ---------- docker ----------

class DockerUnavailable(RuntimeError):
    """No daemon answers: nothing of dkify's can be running in Docker."""


class DockerError(RuntimeError):
    """A docker call failed for any other reason."""


class Docker:
    """The `docker` CLI, as little of it as cleaning up needs."""

    def __init__(self, binary: str):
        self.binary = binary

    @classmethod
    def find(cls) -> Docker | None:
        binary = shutil.which("docker")
        return cls(binary) if binary else None

    def _run(self, *args: str) -> str:
        try:
            proc = subprocess.run([self.binary, *args], capture_output=True, text=True,
                                  timeout=DOCKER_TIMEOUT_S, stdin=subprocess.DEVNULL, check=False)
        except subprocess.TimeoutExpired:
            raise DockerError(f"`docker {args[0]}` did not answer within {DOCKER_TIMEOUT_S}s") from None
        except OSError as exc:
            raise DockerError(f"`docker` could not run: {exc}") from None
        if proc.returncode != 0:
            message = (proc.stderr or proc.stdout).strip()
            if _NO_DAEMON.search(message):
                raise DockerUnavailable(message.splitlines()[0] if message else "no daemon")
            raise DockerError(f"`docker {' '.join(args[:2])}` exited {proc.returncode}: {message}")
        return proc.stdout

    def ids(self, kind: str, label: str) -> list[str]:
        """Containers (`kind="container"`) or volumes carrying `label` (`key` or `key=value`)."""
        args = (["ps", "-aq", "--no-trunc"] if kind == "container" else ["volume", "ls", "-q"])
        return [line for line in self._run(*args, "--filter", f"label={label}").split() if line]

    def inspect(self, kind: str, ids: list[str]) -> list[dict]:
        """`{id, name, labels}` for each, in the order docker reports them."""
        if not ids:
            return []
        args = ["inspect"] if kind == "container" else ["volume", "inspect"]
        rows = json.loads(self._run(*args, *ids) or "[]")
        out = []
        for row in rows:
            if kind == "container":
                labels = (row.get("Config") or {}).get("Labels") or {}
                out.append({"id": row.get("Id", ""), "name": (row.get("Name") or "").lstrip("/"),
                            "labels": labels})
            else:
                out.append({"id": row.get("Name", ""), "name": row.get("Name", ""),
                            "labels": row.get("Labels") or {}})
        return out

    def remove(self, kind: str, ids: list[str]) -> None:
        if ids:
            self._run(*(["rm", "-fv"] if kind == "container" else ["volume", "rm", "-f"]), *ids)


@dataclass
class Reaped:
    """What `reap_run` did: ids removed, or why nothing was tried, or what failed."""

    containers: list[str] = field(default_factory=list)
    volumes: list[str] = field(default_factory=list)
    #: Labelled with the run but marked shared, so left alone.
    kept: list[str] = field(default_factory=list)
    skipped: str | None = None
    error: str | None = None

    def event(self, run_id: str) -> dict:
        return {"label": f"{LABEL_RUN}={run_id}", "containers": self.containers,
                "volumes": self.volumes, "kept": self.kept, "skipped": self.skipped,
                "error": self.error}


def reap_run(run_id: str, docker: Docker | None = None) -> Reaped:
    """Remove the containers (with their anonymous volumes) and the volumes labelled
    `dk.run=<run_id>`, except any marked shared (`SHARED`). Never raises: a failure is
    returned for the caller to say loudly."""
    docker = docker or Docker.find()
    if docker is None:
        return Reaped(skipped="no docker on PATH")
    label = f"{LABEL_RUN}={run_id}"
    reaped = Reaped()

    def removable(kind: str) -> list[str]:
        ids = docker.ids(kind, label)
        if not ids:
            return []
        rows = docker.inspect(kind, ids)
        reaped.kept += [f"{row['name'] or row['id']} ({_shared(row['labels'])})"
                        for row in rows if _shared(row["labels"])]
        return [row["id"] for row in rows if not _shared(row["labels"])]

    try:
        reaped.containers = removable("container")
        docker.remove("container", reaped.containers)
        reaped.volumes = removable("volume")  # after the containers that used them
        docker.remove("volume", reaped.volumes)
    except DockerUnavailable as exc:
        return Reaped(skipped=f"docker daemon not reachable: {exc}")
    except (DockerError, ValueError) as exc:
        reaped.error = str(exc)
    return reaped


# ---------- after every task ----------

def _say(line: str) -> None:
    sys.stderr.write(f"  {line}\n")
    sys.stderr.flush()


@dataclass
class TaskCleanup:
    """Armed by `implement_task` once a task reaches its agent; `finish` runs on every exit."""

    root: Path | None = None
    log_root: Path | None = None
    task_id: str = ""
    run_id: str = ""
    env: dict = field(default_factory=dict)
    teardown: Teardown | None = None
    _lock: IO[str] | None = None

    def arm(self, *, root: Path, log_root: Path, task_id: str, env: Mapping[str, str],
            teardown: Teardown | None) -> None:
        self.root, self.log_root, self.task_id = Path(root), Path(log_root), task_id
        self.env, self.teardown = dict(env), teardown

    def started(self, run_id: str, env: Mapping[str, str]) -> None:
        """The task's run id is known: hold its lock from here until `finish`."""
        self.run_id, self.env = run_id, dict(env)
        try:
            self._lock = hold(run_id, {"run": run_id, "task": self.task_id,
                                       "worktree": str(self.root)})
        except OSError as exc:
            # Only `dkify clean` reads the lock; a task whose agent has run goes on.
            _say(f"could not mark {self.task_id} live in {task_lock_dir()} ({exc}); "
                 "`dkify clean` may take this run for a finished one until it ends")

    def finish(self) -> None:
        if self.root is None:
            return  # never reached its agent: nothing to clean
        try:
            if self.teardown is not None:
                event = run_teardown(self.teardown, self.root, self.env)
                self._log("teardown", event)
                if event.get("exit_code") != 0:
                    why = (f"timed out {event['timed_out']}" if event.get("timed_out")
                           else f"exited {event.get('exit_code')}")
                    _say(f"teardown for {self.task_id} {why}: `{self.teardown.command}`"
                         + (f"; transcript: run {self.run_id}" if self.run_id else ""))
            if self.run_id:
                reaped = reap_run(self.run_id)
                self._log("docker_reap", reaped.event(self.run_id))
                if reaped.error:
                    _say(f"ERROR: could not remove the Docker resources labelled "
                         f"{LABEL_RUN}={self.run_id} after {self.task_id}: {reaped.error}. "
                         "Run `dkify clean` to remove them")
        finally:
            release(self._lock, self.run_id)
            self._lock = None

    def _log(self, kind: str, event: dict) -> None:
        if not self.run_id or self.log_root is None:
            return
        from dkify.ledger import Ledger

        try:
            with Ledger(self.log_root).transcript(self.run_id) as tx:
                tx.event(kind, task_id=self.task_id, **event)
        except OSError as exc:
            _say(f"could not log {kind} for {self.task_id}: {exc}")


# ---------- dkify clean ----------

@dataclass
class Leftover:
    kind: str                 # container | volume
    id: str
    name: str
    labels: dict
    reason: str               # why it goes, or why it stays
    remove: bool


def _decide(labels: Mapping[str, str], worktree_keys: tuple[str, ...]) -> tuple[bool, str]:
    """Whether a labelled resource goes, and why. In order:

    1. any label with the value `shared` keeps it, whatever else it carries;
    2. a live `dk.run` keeps it;
    3. with `dk.run`: a worktree label naming an absolute path that is gone, or else the
       run being finished, removes it;
    4. without `dk.run`, only a project rule (`clean.worktree_labels`) can remove it: its
       absolute path is gone. `dk.worktree` or `dk.task` alone never does.

    Only an ABSOLUTE path is judged: `dkos.test-db=shared` read against the cwd is a path
    that does not exist, and the shared database would have gone.
    """
    shared = _shared(labels)
    if shared:
        return False, f"{shared}: a shared resource is never removed"
    run = labels.get(LABEL_RUN)
    if run and live(run):
        return False, f"run {run} is live"
    judged = (LABEL_WORKTREE, *worktree_keys) if run else worktree_keys
    paths = [(key, labels[key]) for key in judged if labels.get(key)]
    for key, value in paths:
        if os.path.isabs(value) and not Path(value).exists():
            return True, f"worktree gone ({key}={value})"
    if run:
        return True, f"run {run} finished"
    if paths:
        key, value = paths[0]
        if not os.path.isabs(value):
            return False, f"{key}={value} is not a worktree path"
        return False, f"worktree exists ({key}={value})"
    return False, "no dk.run label, and no project rule (clean.worktree_labels) removes it"


def survey(docker: Docker, worktree_labels: tuple[str, ...] = ()) -> list[Leftover]:
    """Every container and volume carrying a dk label or a declared worktree label."""
    keys = (LABEL_RUN, LABEL_TASK, LABEL_WORKTREE, *worktree_labels)
    out: list[Leftover] = []
    for kind in ("container", "volume"):
        ids: list[str] = []
        for key in keys:
            ids += [i for i in docker.ids(kind, key) if i not in ids]
        for row in docker.inspect(kind, ids):
            remove, reason = _decide(row["labels"], tuple(worktree_labels))
            out.append(Leftover(kind, row["id"], row["name"], row["labels"], reason, remove))
    return out


def clean(docker: Docker, leftovers: list[Leftover]) -> list[str]:
    """Remove what `survey` marked, containers before volumes; return the errors."""
    errors = []
    for kind in ("container", "volume"):
        ids = [item.id for item in leftovers if item.kind == kind and item.remove]
        try:
            docker.remove(kind, ids)
        except (DockerError, DockerUnavailable) as exc:
            errors.append(str(exc))
    return errors


# ---------- task worktrees and branches no run accounts for ----------

#: Where the engine cuts a task's branch: `implement run` and `swarm`.
TASK_BRANCHES = ("dkify/task/", "dkify/wt/")


@dataclass
class Orphan:
    """A task worktree or task branch that no ledger record and no registration names."""

    run: str
    task: str
    worktree: Path | None
    branch: str | None
    remove: bool
    reason: str
    dirty: list[str] = field(default_factory=list)  # uncommitted paths in the worktree

    @property
    def what(self) -> str:
        parts = ([f"worktree {self.worktree}"] if self.worktree else []) + (
            [f"branch {self.branch}"] if self.branch else [])
        return " and ".join(parts)

    @property
    def saved_ref(self) -> str:
        return f"refs/dkify/attempts/{self.run}/{self.task}"


def _unmerged(root: Path, branch: str) -> int:
    """Commits on `branch` that are not in HEAD's history. Unknown counts as some."""
    from dkify.pipeline import gitops

    out = gitops._git(root, "rev-list", "--count", f"HEAD..{branch}", check=False)
    return int(out.stdout.strip()) if out.returncode == 0 and out.stdout.strip().isdigit() else 1


def task_orphans(project_root: Path) -> list[Orphan]:
    """Task worktrees under `.dk/runs/*/worktrees/` and `dkify/task/*` / `dkify/wt/*`
    branches that nothing accounts for: no ledger record of their run names them, and no
    registration (`attempts/<task>.json`, DKOSPLAT-102) does. Before registration existed,
    an interrupt at the wrong moment left exactly these, visible to no dkify command.

    One with commits that are not in HEAD is never removed. A worktree's uncommitted
    files are listed, and `remove_orphans` saves them to a ref first.
    """
    import json

    from dkify.ledger import Ledger
    from dkify.pipeline import gitops

    root = Path(project_root)
    runs = root / ".dk" / "runs"
    worktrees = sorted(p for p in runs.glob("*/worktrees/*") if p.is_dir())
    refs = gitops._git(root, "for-each-ref", "--format=%(refname:short)",
                       *(f"refs/heads/{prefix}" for prefix in TASK_BRANCHES), check=False)
    branches = [b for b in refs.stdout.split() if b] if refs.returncode == 0 else []
    if not worktrees and not branches:
        return []

    ledger = Ledger(root)
    rows = ledger.index()
    known: dict[str, set[str]] = {}

    def accounted(run: str) -> set[str]:
        """Every worktree (resolved path) and branch a record or registration of `run` names."""
        if run not in known:
            entries: list[dict] = []
            for row in rows:
                if run in (row.get("parent_run_id"), row.get("run_id")):
                    record = ledger.load(row["run_id"]) or {}
                    entries.append({"worktree": record.get("worktree")})
                    entries.append((record.get("result") or {}).get("recovery") or {})
            for path in (runs / run / "attempts").glob("*.json"):
                try:
                    entries.append(json.loads(path.read_text()))
                except (OSError, ValueError):  # unreadable, but a registration all the same
                    entries.append({"worktree": runs / run / "worktrees" / path.stem})
            known[run] = ({str(Path(e["worktree"]).resolve()) for e in entries if e.get("worktree")}
                          | {str(e["branch"]) for e in entries if e.get("branch")})
        return known[run]

    found: list[Orphan] = []
    seen: set[str] = set()
    for path in worktrees:
        run, task = path.parent.parent.name, path.name
        head = gitops._git(path, "rev-parse", "--abbrev-ref", "HEAD", check=False)
        branch = head.stdout.strip() if head.returncode == 0 else None
        if branch:
            seen.add(branch)
        if str(path.resolve()) in accounted(run) or (branch and branch in accounted(run)):
            continue
        if not branch or gitops._git(path, "rev-parse", "--show-toplevel", check=False
                                     ).stdout.strip() != str(path.resolve()):
            found.append(Orphan(run, task, path, None, False, "not a git worktree; left alone"))
            continue
        if not branch.startswith(TASK_BRANCHES):
            found.append(Orphan(run, task, path, None, False,
                                f"on {branch}, not a dkify task branch; left alone"))
            continue
        ahead = _unmerged(root, branch)
        dirty = gitops.changed_files(path, gitops.head_sha(path))
        found.append(Orphan(
            run, task, path, branch, ahead == 0, dirty=dirty,
            reason=("no run accounts for it" if ahead == 0
                    else f"{ahead} commit(s) on {branch} are not in HEAD")))
    for branch in branches:
        run, _, task = branch.split("/", 2)[2].rpartition("-")
        if branch in seen or branch in accounted(run):
            continue
        ahead = _unmerged(root, branch)
        found.append(Orphan(run, task, None, branch, ahead == 0,
                            "no run accounts for it" if ahead == 0
                            else f"{ahead} commit(s) are not in HEAD"))
    return found


def remove_orphans(project_root: Path, orphans: list[Orphan]) -> list[tuple[Orphan, str]]:
    """Remove what `task_orphans` marked; return each one that could not be removed, with
    why. A worktree's uncommitted files are committed to `refs/dkify/attempts/<run>/<task>`
    first, so nothing is destroyed."""
    from dkify import attribution
    from dkify.pipeline import gitops

    root, errors = Path(project_root), []
    for orphan in (o for o in orphans if o.remove):
        try:
            if orphan.worktree is not None:
                if orphan.dirty:
                    gitops.save_attempt(
                        orphan.worktree, gitops.head_sha(orphan.worktree), orphan.saved_ref,
                        f"dkify clean: {orphan.task} of {orphan.run}, saved before its "
                        "unrecorded worktree was removed",
                        identity=attribution.name_email(root), paths=orphan.dirty)
                gitops.worktree_remove(root, orphan.worktree, force=True)
                gitops.worktree_prune(root)
            if orphan.branch and gitops.branch_exists(root, orphan.branch):
                gitops.branch_delete(root, orphan.branch)
        except (gitops.GitError, OSError) as exc:
            errors.append((orphan, str(exc)))
    return errors
