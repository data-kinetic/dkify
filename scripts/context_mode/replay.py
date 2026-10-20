"""The Context Mode replay harness (T026) and its compaction recorder (T025) — 004-context-mode-36, US5.

**The harness** (`contracts/replay.md`, FR-025 ... FR-029) replays dk-os tasks, read only from dk-os's
`dk.pilot.replay-tasks.v1` file, once with Context Mode (`on`) and once without (`off`), under forced
compaction, ONE agent process at a time. Per case the arm order alternates (even index: off then on; odd: on
then off). Before each run it waits while the 1-minute load exceeds the gate CPU budget (`dkify.budget`,
dkify#607; it keeps no number of its own and refuses to run without it). Each run gets a detached worktree at
the task's `base_sha` and a per-run state directory beside it, both removed after the run together with the
run's process group, which is proved gone. The next case starts only when the leftover check is empty. It
writes `<out>/matrix.json` (one row per case and arm, no path of any kind, no combined score) and the runs'
`dk.run.v3` lines to `<out>/records.ndjson`, never into the live checkout. What dk-os does with them
(selection, statistics, the decision rule, the report) is dk-os 012's.

Its events go to the terminal only (`log=False`): a replay belongs to no project's `events.jsonl`.

**The recorder** is a port of 3.0's `dkify.runtime.compaction` recorder half. A headless Claude run can compact
its context mid-task; the replay appends one line per compaction event to `<run>/compaction-events.jsonl`
so the matrix can report `bailed_attempts` (a PreCompact that never reached a `SessionStart` with source
`compact`).

The recorder lives ONLY in the replay's per-run settings file, merged in through
`wiring.settings(..., extra_hooks=...)`. It is never written to a project file: every interactive session
in a project loads those (AD-5).

`HOOK_SCRIPT` is stdlib only and runs as `<sys.executable> -I -c <HOOK_SCRIPT> <events_path>`; `-I` keeps the
target repo's cwd off `sys.path`. It keeps the event name, trigger, source, session id, transcript path and
its own UTC timestamp, and drops everything else at the source (`custom_instructions` is user-written text).
Values are written as received. It always exits 0 and writes nothing to stdout or stderr: a failing hook can
block a compaction, and a `SessionStart` hook's stdout is added to the model's context.
"""

from __future__ import annotations

import contextlib
import importlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dkify import config, emit, features, proc, report, runlog, swarm, taskrun
from dkify import tasks as task_file
from dkify import usage as capture  # scripts/run_usage is dkify.usage now (#615); the old module names stay
from dkify import usage as run_record
from dkify import usage as schema_check
from dkify import usage as transcript

from . import launch, runtime, wiring

#: Stdlib only, no dkify import, exits 0 whatever stdin holds. argv[1] is the events file. One `os.write`
#: per event on an `O_APPEND` descriptor, so concurrent hooks cannot interleave a line.
HOOK_SCRIPT = """\
import sys
try:
    import json, os
    from datetime import datetime, timezone
    payload = json.loads(sys.stdin.read())
    if isinstance(payload, dict):
        line = {k: payload[k] for k in ("hook_event_name", "trigger", "source",
                                         "session_id", "transcript_path") if k in payload}
        line["at"] = datetime.now(timezone.utc).isoformat()
        data = (json.dumps(line, ensure_ascii=True) + "\\n").encode("ascii")
        fd = os.open(sys.argv[1], os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, data)
        finally:
            os.close(fd)
except BaseException:
    pass
sys.exit(0)
"""

#: (hook event, matcher). `SessionStart` fires on startup/resume/clear too; only the `compact` source marks a
#: completed compaction, so the matcher filters the rest out.
HOOK_EVENTS: tuple[tuple[str, str], ...] = (
    ("PreCompact", ""),
    ("PostCompact", ""),
    ("SessionStart", "compact"),
)

EVENTS_NAME = "compaction-events.jsonl"


def events_path(run_dir: Path | str) -> Path:
    """Where a run's recorder appends, given the run dir."""
    return Path(run_dir) / EVENTS_NAME


def recorder_command(events_path: Path | str) -> str:
    """The shell command for one recorder hook. Every part is quoted: paths contain spaces."""
    return " ".join((
        shlex.quote(sys.executable), "-I", "-c", shlex.quote(HOOK_SCRIPT),
        shlex.quote(str(events_path)),
    ))


def settings_fragment(events_path: Path | str) -> dict[str, Any]:
    """The `hooks` block that records compaction events to `events_path`; a fresh dict each call."""
    command = recorder_command(events_path)
    return {"hooks": {
        event: [{"matcher": matcher, "hooks": [{"type": "command", "command": command}]}]
        for event, matcher in HOOK_EVENTS
    }}


def read_events(path: Path | str) -> dict[str, int]:
    """Count a run's compaction events: `attempts` (PreCompact), `completed` (SessionStart, source compact),
    `bailed` (attempts without a completion, never negative). Torn or malformed lines are dropped."""
    attempts = completed = 0
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    for raw in text.splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(line, dict):
            continue
        name = line.get("hook_event_name")
        if name == "PreCompact":
            attempts += 1
        elif name == "SessionStart" and line.get("source") == "compact":
            completed += 1
    return {"attempts": attempts, "completed": completed, "bailed": max(attempts - completed, 0)}


# -- the harness (T026) ------------------------------------------------------------------------------------------

#: Forced compaction, identical in both arms (brief "Replay method"; verified on Claude Code 2.1.290): Claude
#: compacts at 38 % of a 100,000-token window, so a task of ordinary length compacts at least once.
COMPACT_WINDOW = 100000
COMPACT_PCT = 38
#: FR-029, verbatim: printed last and written into the matrix. No combined score is computed anywhere.
NOTE = "These metrics are reported independently. No overall score is calculated."
MATRIX_SCHEMA = "dk.context-mode-replay.v1"  # contracts/replay.md, data-model.md section 7
TASKS_SCHEMA = "dk.pilot.replay-tasks.v1"  # dk-os 012 contracts/pilot-files.md, data-model.md section 6
#: FR-026 / research R-10: the budget is dkify#607's; without it the harness refuses rather than invent one.
NO_BUDGET = ("the gate CPU budget (dkify#607, DKOSPLAT-101) is not on this dkify line; "
             "the harness keeps no load number of its own")
STOP_REASONS = ("cases-reached", "max-runs", "interrupted", "leftover")  # contracts/replay.md
MATRIX_KEYS = ("schema", "claude_version", "stop_reason", "compact_window", "compact_pct", "rows", "unrunnable",
               "removed", "leftovers", "note")  # contracts/replay.md, pinned by a test
ROW_KEYS = ("case_id", "arm", "order", "outcome", "gates_passed", "tokens", "input_total", "envelope_input_total",
            "peak_context", "compactions", "bailed_attempts", "rereads_after", "wall_s", "list_cost_usd",
            "extensions", "load_at_start")  # data-model.md section 7, pinned by a test
TOKEN_KEYS = ("prompt", "completion", "thinking", "cache_read", "cache_write")  # data-model.md section 2
REMOVED_KEYS = ("worktrees", "state_dirs", "process_groups")
COMPACTION_ENV = {
    "CLAUDE_CODE_AUTO_COMPACT_WINDOW": str(COMPACT_WINDOW),
    "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": str(COMPACT_PCT),
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
}
#: A replay run is no swarm lane: an inherited swarm id would stamp its attempts (and records) `dk-swarm`.
STRIPPED_ENV = ("DKIFY_SWARM_RUN", "DKIFY_WAVE")
PROMPT = "/dk-implement {spec} {task}"  # AD-14: one headless in-session /dk-implement per task and arm
POLL_S = 30.0  # how often a load wait reads the load again
SYNC_TIMEOUT_S = 600  # `dkify sync` in a fresh worktree; the same order as `[execution] worktree_setup_timeout_s`
GROUP_GRACE_S = 10.0  # how long a killed process group may take to be reaped before it counts as left over
SERVER_MARKER_DIR = Path("/tmp")  # research R-08: the server hard-codes /tmp/context-mode-mcp-ready-<pid> on Unix
TASK_ID = re.compile(r"T\d+")
SHA = re.compile(r"[0-9a-f]{7,64}")


class ReplayError(Exception):
    """A refusal before the first agent (exit 2); the message names what is missing."""


def load_budget() -> Any:
    """`dkify.budget` (dkify#607), whose `size(cfg)` is the load the harness waits under."""
    try:
        module = importlib.import_module("dkify.budget")
    except ImportError as exc:
        raise ReplayError(NO_BUDGET) from exc
    if not callable(getattr(module, "size", None)):
        raise ReplayError(NO_BUDGET)
    return module


def load_tasks(path: Path) -> list[dict]:
    """The cases of a `dk.pilot.replay-tasks.v1` file, in its order; anything else is refused."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReplayError(f"--tasks cannot be read as JSON: {exc}") from exc
    schema = data.get("schema") if isinstance(data, dict) else None
    if schema != TASKS_SCHEMA:
        raise ReplayError(f"--tasks is not a {TASKS_SCHEMA} file (its schema is {schema!r}); "
                          "dk-os 012 owns the selection and the harness reads nothing else")
    raw = data.get("tasks")
    if not isinstance(raw, list) or not raw:
        raise ReplayError("--tasks lists no tasks")
    cases, seen = [], set()
    for index, task in enumerate(raw):
        task = task if isinstance(task, dict) else {}
        spec, task_id, base = task.get("spec"), task.get("task_id"), task.get("base_sha")
        if not (isinstance(spec, str) and features.FEATURE_DIR.match(spec)):
            raise ReplayError(f"--tasks entry {index}: spec {spec!r} is not a feature directory name")
        if not (isinstance(task_id, str) and TASK_ID.fullmatch(task_id)):
            raise ReplayError(f"--tasks entry {index}: task_id {task_id!r} is not T + digits")
        if not (isinstance(base, str) and SHA.fullmatch(base)):
            raise ReplayError(f"--tasks entry {index}: base_sha {base!r} is not a commit sha")
        case_id = f"{spec}/{task_id}"
        if case_id in seen:
            raise ReplayError(f"--tasks lists {case_id} twice")
        seen.add(case_id)
        cases.append({"case_id": case_id, "spec": spec, "task_id": task_id, "base_sha": base})
    return cases


# -- the DK-OS binding (FR-028) ------------------------------------------------------------------------------------


def connected(repo: Path, cfg: dict) -> bool:
    """dkify-ops has written its state for the checkout (read at `config.ops_dir`, a worktree's is its main
    checkout's), or `[ops] enabled` is on."""
    return config.ops_dir(Path(repo)).is_dir() or config.get(cfg, "ops.enabled") is True


def ops_status(repo: Path) -> str:
    """`dkify --json ops status` in the checkout: its stdout. Any failure refuses."""
    try:
        code, out, _, late = proc.run(["dkify", "--json", "ops", "status"], cwd=repo, timeout=60)
    except OSError as exc:
        raise ReplayError(f"`dkify --json ops status` could not run: {exc}") from exc
    if late:
        raise ReplayError("`dkify --json ops status` timed out after 60s")
    if code != 0:
        raise ReplayError(f"`dkify --json ops status` exited {code}")
    return out.decode(errors="replace")


def reported_binding(text: str) -> dict:
    """`workspace_id` and `api_base` as the NDJSON lines report them (the last line naming one wins)."""
    found: dict = {}
    for raw in text.splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if isinstance(line, dict):
            found.update({key: line[key] for key in ("workspace_id", "api_base") if key in line})
    return found


def check_binding(repo: Path, cfg: dict, expect_workspace: str | None, expect_api_base: str | None,
                  status: Callable[[Path], str]) -> bool:
    """True when connected and bound to the expected workspace and API base; False when not connected.

    Fail-closed (run-usage-export.md section 6): connected without both expectations, or with a status that
    does not report both fields equal to them, is refused, so replay records cannot reach the live lane.
    """
    if not connected(repo, cfg):
        return False
    if not expect_workspace or not expect_api_base:
        raise ReplayError("this checkout is connected to DK-OS: pass --expect-workspace and --expect-api-base "
                          "(the replay workspace), or its records could reach the live lane")
    got = reported_binding(status(repo))
    for key, want in (("workspace_id", expect_workspace), ("api_base", expect_api_base)):
        if key not in got:
            raise ReplayError(f"connected, but `dkify --json ops status` does not report {key}; "
                              "a connected replay cannot start until it does")
        if got[key] != want:
            raise ReplayError(f"connected with {key} {got[key]!r}, not the expected {want!r}")
    return True


# -- the unit ------------------------------------------------------------------------------------------------------


def unit_argv(claude: str, spec: str, task_id: str, state: Path, model: str, session_id: str, arm: str) -> list[str]:
    """The one agent invocation. Every variadic flag is followed by another option, never by the prompt."""
    argv = [claude, "-p", PROMPT.format(spec=spec, task=task_id), "--output-format", "json",
            "--setting-sources", "project,local", "--mcp-config", str(Path(state) / "mcp.json"), "--strict-mcp-config",
            "--settings", str(Path(state) / "settings.json")]
    if arm == "on":
        argv += ["--disallowedTools", wiring.UPGRADE_TOOL]  # P-6
    return argv + ["--model", model, "--session-id", session_id, "--dangerously-skip-permissions"]


def unit_env(base: Mapping[str, str], state: Path) -> dict:
    """The opt-in's Claude environment (P-5: no config dir, no proxy) plus forced compaction, in both arms."""
    env = wiring.claude_env({k: v for k, v in base.items() if k not in STRIPPED_ENV}, Path(state))
    env.update(COMPACTION_ENV)
    return env


def unit_command(argv: list[str], pgid_file: Path, stderr_file: Path) -> str:
    """The shell line `swarm._shell` runs: record the group id (the session leader's pid), then become claude
    with stdin from /dev/null; stdout (the JSON envelope) goes to `_shell`'s log, stderr to its own file."""
    return (f"printf '%s' \"$$\" > {shlex.quote(str(pgid_file))} && "
            f"exec {shlex.join(argv)} < /dev/null 2> {shlex.quote(str(stderr_file))}")


def one_minute_load() -> float:
    return os.getloadavg()[0]


def context_mode_runtime() -> tuple[str, Path, dict]:
    """`(node, runtime dir, hooks.json)` of a ready runtime, the way the launcher finds it; else ReplayError."""
    problems = runtime.check()
    if problems:
        raise ReplayError("; ".join(problems))
    try:
        facts = runtime.node_facts(shutil.which("node") or "node")
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        raise ReplayError(f"cannot read node facts: {exc}") from exc
    node = (runtime.marker(facts["abi"]) or {}).get("node_path")
    if not node:
        raise ReplayError(f"no runtime marker: run `{runtime.BOOTSTRAP_CMD}`")
    pkg = runtime.runtime_dir(facts["abi"])
    try:
        hooks_json = json.loads((runtime.package_dir(pkg) / "hooks" / "hooks.json").read_text())
        wiring.rewrite_hooks(hooks_json, state=Path("state"), node=node, runtime=pkg)  # the pinned hook set, once
    except (OSError, ValueError, wiring.WiringError) as exc:
        raise ReplayError(f"the runtime's hooks cannot be wired: {exc}") from exc
    return node, pkg, hooks_json


# -- measuring a run -----------------------------------------------------------------------------------------------


def _count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def input_total(tokens: Mapping | None) -> int | None:
    """`prompt + cache_read + cache_write`; null when any of them is unknown."""
    parts = [tokens.get(k) for k in ("prompt", "cache_read", "cache_write")] if isinstance(tokens, Mapping) else []
    return sum(parts) if parts and all(_count(p) for p in parts) else None


def envelope_input_total(envelope: object) -> int | None:
    """Σ over the envelope's `modelUsage` of input + cache-read + cache-creation tokens; null when absent.

    It includes the compaction and side-model calls a transcript does not carry (SC-2), which is why it is a
    column of its own and never replaces `input_total`.
    """
    usage = envelope.get("modelUsage") if isinstance(envelope, dict) else None
    if not isinstance(usage, dict) or not usage:
        return None
    total = 0
    for entry in usage.values():
        parts = [entry.get(k) for k in ("inputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")] \
            if isinstance(entry, dict) else []
        if not parts or not all(_count(p) for p in parts):
            return None
        total += sum(parts)
    return total


def list_cost(envelope: object) -> float | None:
    """The envelope's `total_cost_usd`: a list-price figure, descriptive only (spend is subscription quota)."""
    cost = envelope.get("total_cost_usd") if isinstance(envelope, dict) else None
    return float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) and cost >= 0 else None


def read_envelope(path: Path) -> dict | None:
    """The `--output-format json` envelope `claude -p` printed, or None."""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for candidate in (text, *reversed(text.splitlines())):
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(data, dict):
            return data
    return None


def peak_context(attempt: dict, root: Path) -> int | None:
    """The largest per-message `prompt + cache_read + cache_write` in the attempt's own transcript file and
    window (the file capture measures); null when it cannot be read or any counted message lacks a bucket."""
    sid, window, task = attempt.get("agent_session_id"), transcript.attempt_window(attempt), attempt.get("task")
    if not isinstance(sid, str) or window is None or not isinstance(task, str):
        return None
    main, subagents = transcript.session_files(root, sid)
    found = transcript.find_verify_file(main + subagents, task, window)
    if found is None:
        return None
    path, context = found
    try:
        lines = transcript.read_lines(path)
    except OSError:
        return None
    sizes = [input_total(tokens) for tokens in transcript.message_tokens(lines, window, main=context == "session")]
    return max(sizes) if sizes and all(size is not None for size in sizes) else None


def _extensions(value: object) -> list | None:
    if not isinstance(value, list):
        return None
    return [{k: e.get(k) for k in ("name", "version", "patch_sha")} for e in value if isinstance(e, dict)]


# -- processes, worktrees, state -----------------------------------------------------------------------------------


def _group_alive(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _stop_group(pgid: int, grace: float = GROUP_GRACE_S) -> bool:
    """SIGKILL whatever is left of the run's process group, reap its leader (our child), and wait until
    `killpg(pgid, 0)` says the group is gone. False when it is still there after `grace` seconds."""
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pgid, signal.SIGKILL)
    deadline = time.monotonic() + grace
    while True:
        with contextlib.suppress(ChildProcessError):
            os.waitpid(pgid, os.WNOHANG)
        if not _group_alive(pgid):
            return True
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)


def _listed(repo: Path, wt: Path) -> bool:
    """`wt` is still one of the repository's worktrees."""
    out = swarm.git(repo, "worktree", "list", "--porcelain", check=False).stdout
    target = os.path.realpath(wt)
    return any(line.startswith("worktree ") and os.path.realpath(line[len("worktree "):]) == target
               for line in out.splitlines())


def _remove_worktree(repo: Path, wt: Path) -> None:
    swarm.git(repo, "worktree", "remove", "--force", str(wt), check=False)
    if Path(wt).exists() and not _listed(repo, wt):
        shutil.rmtree(wt, ignore_errors=True)  # a directory git no longer knows, created by this run
    swarm.git(repo, "worktree", "prune", check=False)


def _remove_state(home: Path) -> None:
    shutil.rmtree(home, ignore_errors=True)


def server_pids(state: Path | None) -> list[int]:
    """The Context Mode server pids of a run, from its own marker directory (R1 = A)."""
    try:
        names = os.listdir(Path(state) / "sentinel") if state else []
    except OSError:
        return []
    tails = (name[len(runtime.SENTINEL_PREFIX):] for name in names if name.startswith(runtime.SENTINEL_PREFIX))
    return sorted({int(tail) for tail in tails if tail.isdigit()})


def _read_pgid(path: Path | None) -> int | None:
    try:
        text = Path(path).read_text().strip() if path else ""
    except OSError:
        return None
    return int(text) if text.isdigit() and int(text) > 1 else None


def _write_json(path: Path, data: dict, *, sort_keys: bool = True) -> None:
    """Temp file, then `os.replace`: never half-written."""
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=sort_keys) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _show(value: object) -> str:
    """A metric for a human line: unknown is said, never printed as Python's None."""
    return "unknown" if value is None else str(value)


def _slug(case_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", case_id)


def run_paths(root: Path, case_id: str, arm: str) -> tuple[Path, Path]:
    """`(worktree, per-run state home)` of one case and arm, siblings under the replay root."""
    base = Path(root) / f"{_slug(case_id)}-{arm}"
    return base, base.with_name(base.name + ".state")


@dataclass
class _Run:
    case: dict
    arm: str
    order: int
    wt: Path
    home: Path
    load: float = 0.0
    model: str = ""
    sid: str = ""
    state: Path | None = None  # wiring's session directory, inside `home`
    pgid_file: Path | None = None
    pgid: int | None = None
    started: bool = False
    timed_out: bool = False
    wall_s: float | None = None


class Replay:
    """One serial replay. `run_cases` returns the stop reason; `matrix` is what gets written."""

    def __init__(self, cases: list[dict], *, repo: Path, root: Path, out: Path, max_runs: int, wall_s: float,
                 budget_size: int, claude: str, cm: tuple[str, Path, dict] | None, env: Mapping[str, str],
                 load: Callable[[], float], sleep: Callable[[float], None], clock: Callable[[], float],
                 shell: Callable[..., int | None], marker_dir: Path, schema: dict) -> None:
        self.cases, self.repo, self.root, self.out = cases, repo, root, out
        self.max_runs, self.wall_s, self.budget_size = max_runs, wall_s, budget_size
        self.claude, self.cm, self.env = claude, cm, env
        self.load, self.sleep, self.clock, self.shell = load, sleep, clock, shell
        self.marker_dir, self.schema = marker_dir, schema
        self.projects_root = transcript.projects_root(env)
        self.rows: list[dict] = []
        self.unrunnable: list[dict] = []
        self.leftovers: list[dict] = []
        self.removed = dict.fromkeys(REMOVED_KEYS, 0)
        self.runs = 0
        self.records = 0
        self.versions: set[str] = set()

    # ---- the loop

    def run_cases(self) -> str:
        for index, case in enumerate(self.cases):
            if self.cm is None:  # the `on` arm cannot run, so the pair cannot: no quota is spent on `off` alone
                self._unrunnable(case, "runtime-not-ready")
                continue
            arms = ("off", "on") if index % 2 == 0 else ("on", "off")  # AD-15
            for order, arm in enumerate(arms):
                if self.runs >= self.max_runs:
                    return "max-runs"
                reason = self._arm(case, arm, order)
                if reason is not None:
                    self._unrunnable(case, reason)  # no substitute is drawn: selection is dk-os's
                if self.leftovers:
                    return "leftover"
                if reason is not None:
                    break
        return "cases-reached"

    def _unrunnable(self, case: dict, reason: str) -> None:
        self.unrunnable.append({"case_id": case["case_id"], "reason": reason})
        emit.event("replay.unrunnable", f"{case['case_id']}: unrunnable ({reason})", log=False,
                   case_id=case["case_id"], reason=reason)

    def _arm(self, case: dict, arm: str, order: int) -> str | None:
        """Run one arm of a case; the reason the case is unrunnable, or None. Cleans up whatever happens."""
        wt, home = run_paths(self.root, case["case_id"], arm)
        run = _Run(case, arm, order, wt, home)
        try:
            run.load = self._wait_load(case["case_id"], arm)
            reason = self._prepare(run)
            if reason is not None:
                return reason
            self._unit(run)
            row = self._measure(run)
            self.rows.append(row)
            if arm == "off" and row["outcome"] != "done":
                return row["outcome"]
            return None
        finally:
            self._cleanup(run)

    def _wait_load(self, case_id: str, arm: str) -> float:
        """Wait while the 1-minute load exceeds the gate CPU budget, saying so once per wait (FR-026)."""
        said = False
        while (load := float(self.load())) > self.budget_size:
            if not said:
                emit.event("replay.wait", f"{case_id} {arm}: the 1-minute load {load:.2f} is over the gate CPU "
                           f"budget of {self.budget_size}; waiting", log=False, case_id=case_id, arm=arm,
                           load=round(load, 2), budget=self.budget_size)
                said = True
            self.sleep(POLL_S)
        return load

    # ---- one run

    def _prepare(self, run: _Run) -> str | None:
        """The worktree, `dkify sync`, `[execution] worktree_setup`, the lane model and the per-run wiring;
        identical in both arms but for the wiring. The reason the case cannot run, or None."""
        case, cid = run.case, run.case["case_id"]
        run.home.mkdir(parents=True)
        try:
            swarm.git(self.repo, "worktree", "add", "--detach", str(run.wt), case["base_sha"])  # one at a time
        except swarm.SwarmError as exc:
            emit.warn(f"{cid}: no worktree at {case['base_sha']}: {exc}")
            return "base-unavailable"
        if not (run.wt / ".dk" / "config.toml").is_file():
            return "not-a-3.6-project"
        env = {k: v for k, v in self.env.items() if k not in STRIPPED_ENV}
        with (run.home / "sync.log").open("w", encoding="utf-8") as log:  # agent renders are gitignored
            code = self.shell(shlex.join([sys.executable, "-m", "dkify", "sync"]), run.wt, env, SYNC_TIMEOUT_S, log)
        if code != 0:
            emit.warn(f"{cid} {run.arm}: `dkify sync` {'timed out' if code is None else f'exited {code}'}")
            return "setup-failed"
        cfg, _ = config.load(run.wt)
        try:
            commands, timeout = swarm.setup_commands(cfg)
        except swarm.SwarmError as exc:
            emit.warn(f"{cid} {run.arm}: {exc}")
            return "setup-failed"
        if commands:
            why = swarm.run_setup(run.wt, commands, timeout,
                                  {**env, "DK_TASK_ID": case["task_id"], "DK_WORKTREE": str(run.wt)},
                                  run.home / "setup.log")
            if why:
                emit.warn(f"{cid} {run.arm}: worktree setup failed: {why}")
                return "setup-failed"
        row = self._task_row(run.wt, case)
        if row is None:
            return "task-not-found"
        model = config.get(cfg, f"lanes.{taskrun.lane_for(row)}.claude")  # A-11: the row's lane, both arms
        if not isinstance(model, str) or not model:
            return "no-lane-model"
        rules = launch.ask_rules(run.wt)
        if rules:  # P-7: checked on whichever arm comes first, so a refused case spends no run
            for rule in rules:
                emit.warn(f"{cid}: permissions.ask rule {rule}: an `ask` prompt blocks an unattended run (P-7)")
            return "ask-rules"
        run.model, run.sid = model, str(uuid.uuid4())
        node, pkg, hooks_json = self.cm if run.arm == "on" else ("node", Path(), {})
        try:
            state = wiring.write_session(run.home, run.sid, run.arm, node=node, runtime=pkg, hooks_json=hooks_json,
                                         now=datetime.now(timezone.utc))
            settings = wiring.settings(run.arm, state=state, node=node, runtime=pkg, hooks_json=hooks_json,
                                       extra_hooks=settings_fragment(events_path(state))["hooks"])
        except wiring.WiringError as exc:
            emit.warn(f"{cid} {run.arm}: {exc}")
            return "runtime-not-ready"
        _write_json(state / "settings.json", settings)  # write_session's file plus the recorder, both arms
        run.state = state
        return None

    @staticmethod
    def _task_row(wt: Path, case: dict):
        try:
            parsed = task_file.parse(features.resolve(wt, case["spec"]) / "tasks.md")
        except (features.FeatureError, OSError):
            return None
        return next((row for row in parsed.rows if row.id == case["task_id"]), None)

    def _unit(self, run: _Run) -> None:
        cid = run.case["case_id"]
        argv = unit_argv(self.claude, run.case["spec"], run.case["task_id"], run.state, run.model, run.sid, run.arm)
        run.pgid_file = run.home / "pgid"
        command = unit_command(argv, run.pgid_file, run.home / "claude.stderr")
        emit.event("replay.run", f"{cid} {run.arm} (order {run.order}): started at load {run.load:.2f} on "
                   f"{run.model}", log=False, case_id=cid, arm=run.arm, order=run.order, model=run.model,
                   load_at_start=round(run.load, 2))
        run.started = True
        self.runs += 1
        with (run.home / "envelope.json").open("w", encoding="utf-8") as envelope:
            began = self.clock()
            try:
                code = self.shell(command, run.wt, unit_env(self.env, run.state), self.wall_s, envelope)
            finally:
                run.wall_s = round(self.clock() - began, 3)
        run.timed_out = code is None
        run.pgid = _read_pgid(run.pgid_file)

    def _measure(self, run: _Run) -> dict:
        """The run's row, and its attempts' `dk.run.v3` lines appended to `<out>/records.ndjson`."""
        case, cid = run.case, run.case["case_id"]
        attempts = [a for a in report.attempt_lines(runlog.attempts(run.wt))
                    if a.get("task") == case["task_id"] and a.get("feature") == case["spec"]]
        usages = []
        for attempt in attempts:
            usage = capture.measure(run.home, attempt, root=self.projects_root)  # request.json is under home
            usage.pop("_warning", None)
            usages.append(usage)
            self._record(attempt, usage)
        latest, usage = (attempts[-1], usages[-1]) if attempts else (None, None)
        envelope = read_envelope(run.home / "envelope.json")
        tokens = {k: (usage["tokens"] or {}).get(k) for k in TOKEN_KEYS} if usage else dict.fromkeys(TOKEN_KEYS)
        found = usage.get("compactions") if usage else None
        if usage and isinstance(usage.get("claude_version"), str):
            self.versions.add(usage["claude_version"])
        outcome = "timeout" if run.timed_out else latest.get("outcome") if latest else "no-attempt"
        row = {
            "case_id": cid,
            "arm": run.arm,
            "order": run.order,
            "outcome": outcome if isinstance(outcome, str) else "no-attempt",
            "gates_passed": bool(latest and latest.get("outcome") == "done"),
            "tokens": tokens,
            "input_total": input_total(tokens),
            "envelope_input_total": envelope_input_total(envelope),
            "peak_context": peak_context(latest, self.projects_root) if latest else None,
            "compactions": len(found) if isinstance(found, list) else None,
            "bailed_attempts": read_events(events_path(run.state))["bailed"],
            "rereads_after": [c.get("rereads_after") for c in found] if isinstance(found, list) else None,
            "wall_s": run.wall_s,
            "list_cost_usd": list_cost(envelope),
            "extensions": _extensions(usage.get("extensions")) if usage else None,
            "load_at_start": round(run.load, 2),
        }
        emit.event("replay.row", f"{cid} {run.arm}: {row['outcome']}, input {_show(row['input_total'])}, "
                   f"{_show(row['compactions'])} compaction(s), {_show(row['wall_s'])}s", log=False, **row)
        return row

    def _record(self, attempt: dict, usage: dict) -> None:
        """One attempt's `dk.run.v3` line, by export's projection and rules (FR-014): an unknown cohort or an
        invalid document is withheld and named, never written."""
        rid, task = attempt.get("run_id"), attempt.get("task")
        if usage.get("extensions") is None:
            emit.warn(f"withheld {rid} ({task}): cohort-unknown; the session's main transcript cannot be read")
            return
        document = run_record.project_run(attempt, usage)
        problem = schema_check.first_problem(document, self.schema)
        if problem is not None:
            emit.warn(f"withheld {rid} ({task}): invalid at {problem[0] or '(document root)'}: {problem[1]}")
            return
        with (self.out / "records.ndjson").open("a", encoding="utf-8") as fh:
            fh.write(run_record.line(document))
        self.records += 1

    def _cleanup(self, run: _Run) -> None:
        """Remove what the run created, in an order nothing can undo: the process group first (a survivor could
        write into the worktree), then the worktree, then the state, then dead servers' /tmp markers. Then the
        leftover check, whose findings stop the replay (FR-027)."""
        servers = server_pids(run.state)  # read before the state goes
        pgid = run.pgid if run.pgid is not None else _read_pgid(run.pgid_file)
        if pgid is not None and _stop_group(pgid):
            self.removed["process_groups"] += 1
        if run.wt.exists() or _listed(self.repo, run.wt):
            _remove_worktree(self.repo, run.wt)
            if not run.wt.exists() and not _listed(self.repo, run.wt):
                self.removed["worktrees"] += 1
        if run.home.exists():
            _remove_state(run.home)
            if not run.home.exists():
                self.removed["state_dirs"] += 1
        for pid in servers:
            if not _pid_alive(pid):
                with contextlib.suppress(OSError):
                    (self.marker_dir / f"{runtime.SENTINEL_PREFIX}{pid}").unlink()
        kinds = self._leftover_kinds(run, pgid, servers)
        cid = run.case["case_id"]
        for kind in kinds:
            where = {"worktree": run.wt, "state_dir": run.home, "process_group": f"process group {pgid}",
                     "server_marker": self.marker_dir}[kind]
            emit.warn(f"{cid} {run.arm}: could not remove the {kind.replace('_', ' ')} ({where}); remove it, "
                      "then run the replay again")
        self.leftovers.extend({"case_id": cid, "arm": run.arm, "kind": kind} for kind in kinds)
        emit.event("replay.cleanup", f"{cid} {run.arm}: cleaned up" + (f"; left over: {', '.join(kinds)}"
                   if kinds else ""), log=False, case_id=cid, arm=run.arm, leftovers=kinds)

    def _leftover_kinds(self, run: _Run, pgid: int | None, servers: list[int]) -> list[str]:
        kinds = []
        if run.wt.exists() or _listed(self.repo, run.wt):
            kinds.append("worktree")
        if run.home.exists():
            kinds.append("state_dir")
        if (pgid is not None and _group_alive(pgid)) or (run.started and pgid is None):
            kinds.append("process_group")  # a run whose group id is unknown cannot be proved gone
        if any(not _pid_alive(pid) and (self.marker_dir / f"{runtime.SENTINEL_PREFIX}{pid}").exists()
               for pid in servers):
            kinds.append("server_marker")
        return kinds

    # ---- the outputs

    def matrix(self, stop_reason: str) -> dict:
        return {
            "schema": MATRIX_SCHEMA,
            "claude_version": ", ".join(sorted(self.versions)) or None,
            "stop_reason": stop_reason,
            "compact_window": COMPACT_WINDOW,
            "compact_pct": COMPACT_PCT,
            "rows": self.rows,
            "unrunnable": self.unrunnable,
            "removed": dict(self.removed),
            "leftovers": self.leftovers,
            "note": NOTE,
        }

    def summary(self, matrix: dict) -> str:
        lines = [f"replay: {len(matrix['rows'])} row(s), {len(matrix['unrunnable'])} unrunnable case(s), "
                 f"stopped: {matrix['stop_reason']}"]
        lines += [f"  {r['case_id']} {r['arm']} (order {r['order']}): {r['outcome']}; input {_show(r['input_total'])}, "
                  f"envelope input {_show(r['envelope_input_total'])}, peak context {_show(r['peak_context'])}, "
                  f"compactions {_show(r['compactions'])}, bailed {r['bailed_attempts']}, wall {_show(r['wall_s'])}s, "
                  f"load at start {r['load_at_start']}" for r in matrix["rows"]]
        lines += [f"  unrunnable {u['case_id']}: {u['reason']}" for u in matrix["unrunnable"]]
        removed = matrix["removed"]
        left = ", ".join(f"{x['case_id']} {x['arm']} {x['kind']}" for x in matrix["leftovers"]) or "none"
        lines.append(f"removed {removed['worktrees']} worktree(s), {removed['state_dirs']} state dir(s), "
                     f"{removed['process_groups']} process group(s); left over: {left}")
        lines.append(f"wrote {self.out / 'matrix.json'} and {self.out / 'records.ndjson'} ({self.records} record(s))")
        lines.append(NOTE)
        return "\n".join(lines)


def run(*, tasks: Path, repo: Path, root: Path, out: Path, max_runs: int | None = None, wall_s: float = 3600.0,
        expect_workspace: str | None = None, expect_api_base: str | None = None,
        load: Callable[[], float] = one_minute_load, sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic, shell: Callable[..., int | None] | None = None,
        status: Callable[[Path], str] = ops_status,
        cm_runtime: Callable[[], tuple[str, Path, dict]] = context_mode_runtime,
        marker_dir: Path = SERVER_MARKER_DIR, env: Mapping[str, str] | None = None,
        which: Callable[[str], str | None] = shutil.which) -> int:
    """The replay: 0 when it ran to its end or its run cap, 1 when it was interrupted, stopped on a leftover or
    produced no row, 2 when a precondition refused it before the first agent."""
    env = os.environ if env is None else env
    repo, root, out = Path(repo).resolve(), Path(root).resolve(), Path(out).resolve()
    try:
        budget = load_budget()
        cases = load_tasks(tasks)
        if swarm.git(repo, "rev-parse", "--git-dir", check=False).returncode != 0:
            raise ReplayError(f"--repo {repo} is not a git checkout")
        cfg, _ = config.load(repo)
        budget_size = budget.size(cfg)
        max_runs = 2 * len(cases) if max_runs is None else max_runs
        if max_runs < 1 or wall_s <= 0:
            raise ReplayError("--max-runs and --wall-s must be positive")
        claude = which("claude")
        if not claude:
            raise ReplayError("claude is not on PATH")
        if out.is_relative_to(repo / runlog.runs_dir(Path())):
            raise ReplayError("--out is inside the checkout's .dk/runs/: replay records never go to the live checkout")
        for name in ("matrix.json", "records.ndjson"):
            if (out / name).exists():
                raise ReplayError(f"--out already holds {name}; give the replay a fresh directory")
        for case in cases:
            for arm in ("off", "on"):
                for path in run_paths(root, case["case_id"], arm):
                    if path.exists():
                        raise ReplayError(f"{path} already exists (an earlier replay's leftover?); remove it first")
        bound = check_binding(repo, cfg, expect_workspace, expect_api_base, status)
        schema = schema_check.load_run_v3()
        schema_check.problems({}, schema)  # the schema itself is checkable before any run is spent
    except (ReplayError, OSError, ValueError, schema_check.UnsupportedKeyword) as exc:
        emit.warn(f"replay refused: {exc}")
        return 2
    if not bound:
        emit.say("not connected to DK-OS: the records stay in --out")
    try:
        cm = cm_runtime()
    except ReplayError as exc:
        cm = None
        emit.warn(f"Context Mode's runtime is not ready, so no case can run its `on` arm: {exc}")
    root.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    (out / "records.ndjson").write_text("", encoding="utf-8")
    harness = Replay(cases, repo=repo, root=root, out=out, max_runs=max_runs, wall_s=wall_s, budget_size=budget_size,
                     claude=claude, cm=cm, env=env, load=load, sleep=sleep, clock=clock,
                     shell=shell or swarm._shell, marker_dir=Path(marker_dir), schema=schema)
    try:
        stop = harness.run_cases()
    except KeyboardInterrupt:
        stop = "interrupted"
        emit.warn("interrupted: the current case was cleaned up; the matrix says so")
    except Exception as exc:  # the case in hand was cleaned up by its `finally`; record what ran
        stop = "interrupted"
        emit.warn(f"the replay stopped on an error: {exc!r}")
    matrix = harness.matrix(stop)
    _write_json(out / "matrix.json", matrix, sort_keys=False)  # the contract's key order
    emit.result(matrix, harness.summary(matrix))
    return 0 if stop in ("cases-reached", "max-runs") and matrix["rows"] else 1


def main(args: Any) -> int:
    """`context_mode replay` (the CLI is in `__main__`)."""
    return run(tasks=args.tasks, repo=args.repo, root=args.root, out=args.out, max_runs=args.max_runs,
               wall_s=args.wall_s, expect_workspace=args.expect_workspace, expect_api_base=args.expect_api_base)
