"""One CPU budget for every verification gate on the machine (DKOSPLAT-101). [NOLOG]

2026-10-06, a 14-core Mac at load 36: one task's `pytest -n auto` (fourteen workers) ran
beside two Vitest gates from other sessions and their Postgres containers. Each test
runner sized itself to the whole machine, and none of them knew the others existed.

THE BUDGET is `execution.gate_budget` worker slots: half the CPU cores, rounded down and
at least one, unless `.dk/config.yaml` says otherwise. A slot is a file under
`~/.dk/gate-budget/`, and holding it is an exclusive `flock` on that file. Every dkify
process on the machine (every project, session and swarm lane) takes slots from the same
files, so concurrent gates share one budget whatever started them.

A GATE TAKES WHAT IS FREE: at least one slot, at most what it asks for (`workers:` on the
gate in `.dk/gates.yaml`, the whole budget when unset). Its command learns how many it got
from `Grant.env`:

* `DK_GATE_WORKERS`, always. A gate command passes it on where a runner reads no
  variable: `vitest run --maxWorkers=$DK_GATE_WORKERS`, `jest --maxWorkers=…`,
  `node --test --test-concurrency=…` (Node refuses that flag in `NODE_OPTIONS`).
* `PYTEST_XDIST_AUTO_NUM_WORKERS`, which is what `pytest -n auto` (and `-n logical`)
  starts. An explicit `-n 8` is the project's own number and is not changed. A smaller
  value already in the environment is kept: the grant caps, it never raises.
* NOT Vitest's variables. `VITEST_MAX_WORKERS` (4+) and `VITEST_MAX_THREADS`/
  `VITEST_MAX_FORKS` (3.x) are applied after the project's config, so they RAISE a
  `fileParallelism: false` or `maxWorkers: 1` to the grant (checked on 3.2.4 and 5.0.2):
  a database suite that runs its files one at a time on purpose would run them in
  parallel. `--maxWorkers` on the command line honours `fileParallelism`.

THE FLOCK IS THE TRUTH, as in `liveness.py`. The kernel drops a lock when the process
holding it dies, however it dies, so a crashed or SIGKILLed holder frees its slots without
anyone having to notice. The pid recorded in a slot names the holder in another gate's
waiting line; it never decides whether a slot is free (#415: a reused pid kept a dead run
live). Python opens the slot files non-inheritable (PEP 446), so a gate's own children
cannot keep a slot once dkify itself is gone.

TAKING AND GIVING BACK happen under one short exclusive lock, `turnstile.lock`. Without it
a gate that starts while another hands back seven slots one at a time could take the
first one and run single-threaded beside six idle slots.

WAITING is a sleep between tries, never a spin. One line on stderr says a gate is waiting
and who holds the budget, one more when it gets its slots. `GateBudgetUnavailable` ends
the wait after `execution.gate_budget_timeout_s`, or as soon as the pipeline is being
stopped (`agent_process.stopping()`), so an interrupted swarm does not sit in the queue.
Either way the gate never ran, and the caller records `gate_unavailable`.

TWO BUDGETS ON ONE MACHINE. A process uses slots `0 … budget-1`, so projects configured
for 4 and 8 together hold at most 8, and the one with 4 never holds more than 4.

THE FILES ARE A CONTRACT, `dk.gate-budget.v1`, shared with dkify 3.6 (`main`), so a 3.0 and
a 3.6 CLI on one machine respect ONE budget. Anything that takes part must do exactly this:

* the directory is `$HOME/.dk/gate-budget/`;
* slot `i` is `slot-{i:03d}.lock`; a process with budget N uses only slots `0 … N-1`;
* holding a slot is `flock(LOCK_EX | LOCK_NB)` (BSD `flock(2)`, never `fcntl`/`lockf`
  record locks, which do not conflict with it) on that file, kept open for the gate;
* `turnstile.lock` is held with a blocking `flock(LOCK_EX)` while slots are taken and
  while they are given back, and never while a gate runs;
* a held slot's content is one JSON object, `{"format": "dk.gate-budget.v1", "pid", "host",
  "gate", "since", ...}`, informational only; it is emptied before release.

`tests/test_gate_budget.py::test_a_protocol_only_holder_shares_the_budget` holds slots with
nothing but this list, no dkify import, as the other version's CLI would.
"""

from __future__ import annotations

import fcntl
import json
import os
import socket
import sys
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO

from dkify.config.registry import DEFAULT_GATE_BUDGET_TIMEOUT_S

#: Seconds between tries while every slot is taken.
POLL_S = 1.0
#: Held only while slots are taken or given back.
TURNSTILE = "turnstile.lock"
#: The on-disk protocol's name (see the module docstring), shared with dkify 3.6.
LOCK_FORMAT = "dk.gate-budget.v1"


def default_size(cpus: int | None = None) -> int:
    """Half the CPU cores, rounded down, and never less than one."""
    cpus = os.cpu_count() if cpus is None else cpus
    return max(1, (cpus or 1) // 2)


def budget_dir() -> Path:
    """Where the slots live: machine-wide, so every project and session shares them."""
    return Path.home() / ".dk" / "gate-budget"


@dataclass(frozen=True)
class Settings:
    size: int
    timeout_s: int


def settings(project_root_or_config) -> Settings:
    """`execution.gate_budget` / `gate_budget_timeout_s`, read leniently.

    As `dkify.config.agent_timeouts` does: a missing block or key, or a value that is not
    a positive integer, gets the default. `dkify config validate` is what reports a bad
    value; a gate declines to die on it.
    """
    from dkify.config import read_config

    config = (project_root_or_config if isinstance(project_root_or_config, dict)
              else read_config(project_root_or_config))
    block = config.get("execution")
    block = block if isinstance(block, dict) else {}
    size = block.get("gate_budget")
    timeout = block.get("gate_budget_timeout_s")
    return Settings(
        size=size if type(size) is int and size >= 1 else default_size(),
        timeout_s=(timeout if type(timeout) is int and timeout >= 1
                   else DEFAULT_GATE_BUDGET_TIMEOUT_S),
    )


class GateBudgetUnavailable(RuntimeError):
    """A gate could not get a slot: the wait timed out, or the pipeline is stopping.

    The gate never ran. `results` holds the gates of the same task that did run before
    it (set by `gates.run_all`).
    """

    def __init__(self, gate: str, reason: str):
        self.gate = gate
        self.results: list = []
        super().__init__(reason)


def _slot(directory: Path, index: int) -> Path:
    return directory / f"slot-{index:03d}.lock"


@contextmanager
def _turnstile(directory: Path) -> Iterator[None]:
    with (directory / TURNSTILE).open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _read(handle: IO[str]) -> dict:
    try:
        handle.seek(0)
        data = json.loads(handle.read() or "{}")
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(handle: IO[str], record: dict) -> None:
    try:
        handle.seek(0)
        handle.truncate()
        handle.write(json.dumps(record))
        handle.flush()
    except OSError:
        pass  # the record only names the holder; the lock is what counts


def _take(directory: Path, size: int, want: int, record: dict) -> tuple[list[IO[str]], list[dict]]:
    """Lock up to `want` free slots among `0 … size-1`; also return the busy slots' records."""
    taken: list[IO[str]] = []
    busy: list[dict] = []
    with _turnstile(directory):
        try:
            for index in range(size):
                if len(taken) == want:
                    break
                handle = _slot(directory, index).open("a+")
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    busy.append(_read(handle))
                    handle.close()
                    continue
                except BaseException:
                    handle.close()
                    raise
                taken.append(handle)
            for handle in taken:
                _write(handle, record)
        except BaseException:
            for handle in taken:
                handle.close()  # closing the descriptor drops its lock
            raise
    return taken, busy


def describe(busy: list[dict]) -> str:
    """Who holds the slots, one entry per gate: `pid 41 (dk-os T012 pnpm, 7 slots)`."""
    names = ("project", "task", "gate")
    by_holder: dict[tuple, int] = {}
    for record in busy:
        key = (record.get("pid"), *(record.get(name) for name in names))
        by_holder[key] = by_holder.get(key, 0) + 1
    parts = []
    for (pid, *labels), count in by_holder.items():
        what = " ".join(str(label) for label in labels if label)
        slots = f"{count} slot{'s' if count != 1 else ''}"
        who = f"pid {pid}" if pid else "an unnamed holder"
        parts.append(f"{who} ({what + ', ' if what else ''}{slots})")
    return ", ".join(parts) or "nobody (the slots are being handed back)"


@dataclass
class Grant:
    """Slots one gate holds. Give them back with `release()` (idempotent)."""

    workers: int
    waited_s: float = 0.0
    _handles: list = field(default_factory=list, repr=False)
    _directory: Path | None = field(default=None, repr=False)

    def env(self, base: Mapping[str, str]) -> dict[str, str]:
        """`base` plus what tells the gate's runners how many workers they may start."""
        out = dict(base)
        count = str(self.workers)
        out["DK_GATE_WORKERS"] = count
        inherited = base.get("PYTEST_XDIST_AUTO_NUM_WORKERS", "")
        smaller = inherited.isdigit() and 0 < int(inherited) < self.workers
        out["PYTEST_XDIST_AUTO_NUM_WORKERS"] = inherited if smaller else count
        return out

    def release(self) -> None:
        handles, self._handles = self._handles, []
        if not handles:
            return

        def give_back() -> None:
            for handle in handles:
                if handle.closed:
                    continue
                try:
                    _write(handle, {})
                    fcntl.flock(handle, fcntl.LOCK_UN)
                except OSError:
                    pass
                finally:
                    handle.close()

        try:
            with _turnstile(self._directory):
                give_back()
        except OSError:
            give_back()  # no turnstile (the directory went away): closing still frees them


def _stderr(line: str) -> None:
    sys.stderr.write(f"  {line}\n")
    sys.stderr.flush()


@dataclass(frozen=True)
class Budget:
    """The machine's gate budget as one project sees it.

    `holder` names this process in other gates' waiting lines (`project`, `task`, `run`).
    `directory`, `poll_s` and `say` exist for tests; production uses the defaults.
    """

    size: int
    timeout_s: int = DEFAULT_GATE_BUDGET_TIMEOUT_S
    holder: Mapping[str, str] = field(default_factory=dict)
    directory: Path | None = None
    poll_s: float = POLL_S
    say: Callable[[str], None] | None = None

    @classmethod
    def for_project(cls, project_root: Path, **holder: str) -> Budget:
        configured = settings(project_root)
        return cls(size=configured.size, timeout_s=configured.timeout_s,
                   holder={key: value for key, value in holder.items() if value})

    def acquire(self, gate: str, request: int | None = None) -> Grant:
        """At least one slot and at most `request` (the whole budget when None), waiting
        while none is free. Raises `GateBudgetUnavailable` on timeout or a stop."""
        from dkify.ledger import utc_now
        from dkify.runtime import agent_process

        say = self.say or _stderr
        want = max(1, min(request or self.size, self.size))
        directory = self.directory or budget_dir()
        directory.mkdir(parents=True, exist_ok=True)
        record = {"format": LOCK_FORMAT, "pid": os.getpid(), "host": socket.gethostname(),
                  "gate": gate, **self.holder, "since": utc_now().isoformat()}
        start = time.monotonic()
        deadline = start + self.timeout_s
        waiting = False
        while True:
            if agent_process.stopping():
                raise GateBudgetUnavailable(
                    gate, f"{gate}: not started; the pipeline is being stopped"
                          + (" while the gate waited for the machine's gate budget" if waiting else ""))
            taken, busy = _take(directory, self.size, want, record)
            if taken:
                waited = time.monotonic() - start
                if waiting:
                    say(f"gate budget: {gate} got {len(taken)} of {want} slot(s) "
                        f"after {waited:.0f}s")
                return Grant(len(taken), waited, taken, directory)
            now = time.monotonic()
            if now >= deadline:
                raise GateBudgetUnavailable(
                    gate, f"{gate}: no slot in this machine's gate budget "
                          f"(execution.gate_budget: {self.size}) within {self.timeout_s}s "
                          f"(execution.gate_budget_timeout_s); held by {describe(busy)}")
            if not waiting:
                say(f"waiting for gate budget: {gate} needs a slot, and all {self.size} "
                    f"are held by {describe(busy)}")
                waiting = True
            time.sleep(max(0.0, min(self.poll_s, deadline - now)))

    @contextmanager
    def hold(self, gate: str, request: int | None = None) -> Iterator[Grant]:
        grant = self.acquire(gate, request)
        try:
            yield grant
        finally:
            grant.release()
