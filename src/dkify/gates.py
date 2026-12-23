"""Verification gates: what `dkify task verify` runs before it commits anything.

A gate is a shell command with a policy:

    {name, run, timeout_s, must_exit=0, min_tests?, max_skips?, forbid_output[]?, changed_only?, workers?}

  The policy reads the output without ANSI codes and ignores case, as 3.x did: forbid_output
  "No tests found" also forbids "no tests found", and "2 PASSED" counts for min_tests.

- The stack's preset comes first (`[gates] preset`, default auto from the stack), then
  `[gates] extra`. Gates run in order and STOP at the first one that is not green.
- `changed_only` gates get the task's changed files (appended, or substituted for
  `{files}`): a list of suffixes such as [".py"], or true for every changed file. Nothing
  relevant changed -> green, "nothing to check". If git cannot say what changed the gate
  is NOT green: a gate that cannot see the diff must not pass it (#57.3).
- `changed_only = "affected"` (a lane's `test:affected`, #759) gets the changed tests plus the tests named
  for each changed file, never a source file; a change with no test of its own runs the whole gate.
- Five outcomes, never merged: pass, fail, unavailable (exit 127, a tool that cannot be
  resolved, or a named environment signature — an environment fault, not a code fault),
  timeout (exit -1, partial output kept), interrupted (exit -<signal>: SIGINT, SIGTERM or
  SIGHUP reached dkify while the gate ran; its whole group was ended, and the command exits
  128 + the signal).
- Each gate runs inside the machine's gate budget (`dkify.budget`): it takes at least one worker
  slot, at most its `workers`, and its command reads the number from DK_GATE_WORKERS (its children
  DK_GATE_SLOT_PID, so a nested verify runs inside the grant). A preset gate asks for 1 (lint,
  typecheck) or min(4, budget) (tests); an `extra` gate for its own `workers`, unset = all. No slot
  within `[gates] budget_timeout_s` is `unavailable`: the gate never ran.
- Every run writes the FULL stdout/stderr, secrets redacted first, to
  `.dk/runs/<run_id>/gates/<name>.log`, capped at `[capture] max_mb` keeping head and tail.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import shlex
import shutil
import subprocess
import time
import tomllib
from dataclasses import dataclass, field, replace
from fnmatch import fnmatch
from pathlib import Path

from dkify import emit, paths, proc
from dkify.gitsrc import LOCATING_ENV

OUTCOMES = ("pass", "fail", "unavailable", "timeout", "interrupted")
SERIAL_PRESETS = {"ruff", "mypy", "lint", "tsc", "go-vet", "cargo-check"}  # 1 slot; the preset's tests get min(4, budget)
GATE_KEYS = {"name", "run", "timeout_s", "must_exit", "min_tests", "max_skips", "forbid_output", "changed_only",
             "workers"}
ALWAYS_EXCLUDED = ("vendor/*", "third_party/*", "*/vendor/*", "*/third_party/*")
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
PASSED = re.compile(r"(\d+) passed")
SKIPPED = re.compile(r"(\d+) skipped")
SCRUBBED_ENV = ("PYTHONPATH", "PYTHONHOME")  # dkify's own interpreter must not leak into the project's
TOOL_TIMEOUT_MS = 600_000  # the longest call an agent's shell tool allows (Claude Code's Bash)
# the shell's own words: no PATH lookup finds them on Linux (macOS ships /usr/bin/cd), and the gate runs in a shell
TEST_NAMES = ("test_*", "*_test.*", "*.test.*", "*.spec.*")  # basename globs of a test file (`<gate>:affected`)
SHELL_WORDS = {"cd", "export", "source", ".", "set", "unset", "exec", "eval", "command", "if", "for", "while",
               "until", "case", "{", "(", "!", "time"}


class GateConfigError(Exception):
    pass


@dataclass
class Gate:
    name: str
    run: str
    timeout_s: int = 180
    must_exit: int = 0
    min_tests: int | None = None
    max_skips: int | None = None
    forbid_output: list[str] = field(default_factory=list)
    changed_only: list[str] | bool | str | None = None
    source: str = "preset"
    workers: int | None = None  # slots asked of the machine's gate budget; None = all of it (preset gates: configured())

    def as_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


@dataclass
class GateResult:
    name: str
    outcome: str  # pass | skipped | fail | unavailable | timeout | interrupted
    exit: int | None
    ms: int
    log: str | None
    reason: str = ""
    env_category: str | None = None
    signature: str | None = None
    command: str = ""
    tail: str = ""
    metrics: dict = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return self.outcome in ("pass", "skipped")  # a skipped gate decided nothing, and green is the list

    def record(self) -> dict:
        """The dk.task-attempt.v1 `gates[]` entry (plus additive detail)."""
        out = {"name": self.name, "exit": self.exit, "passed": self.passed, "ms": self.ms, "log": self.log,
               "outcome": self.outcome, "command": redact(self.command)}
        if self.metrics:
            out["metrics"] = self.metrics
        if self.reason:
            out["reason"] = self.reason
        if self.env_category:
            out["env_category"] = self.env_category
            out["signature"] = self.signature
        return out


# ----------------------------------------------------------------------------- presets


def _pyproject(root: Path) -> tuple[dict, str]:
    path = root / "pyproject.toml"
    try:
        text = path.read_text()
        return tomllib.loads(text), text
    except (OSError, tomllib.TOMLDecodeError):
        return {}, ""


def _configured(root: Path, tool: str) -> bool:
    """A tool is configured if pyproject has [tool.<tool>], it has its own config file, or it is a dependency."""
    data, text = _pyproject(root)
    if tool in data.get("tool", {}):
        return True
    own = {"ruff": ("ruff.toml", ".ruff.toml"), "mypy": ("mypy.ini", ".mypy.ini")}.get(tool, ())
    if any((root / name).is_file() for name in own):
        return True
    if tool == "mypy" and (root / "setup.cfg").is_file() and "[mypy" in (root / "setup.cfg").read_text(errors="replace"):
        return True
    return bool(re.search(rf"""["']{re.escape(tool)}\b""", text))


def preset(root: Path, name: str) -> list[Gate]:
    """The gates a stack gets by default. `none` is an explicit empty list."""
    from dkify import stack

    if name in ("python", "uv-workspace"):
        uv = (root / "uv.lock").is_file() or name == "uv-workspace"
        prefix = "uv run --all-packages " if name == "uv-workspace" else ("uv run " if uv else "")
        gates = []
        if _configured(root, "ruff"):
            gates.append(Gate("ruff", f"{prefix}ruff check", 60, changed_only=[".py"]))
        if _configured(root, "mypy"):
            gates.append(Gate("mypy", f"{prefix}mypy", 120, changed_only=[".py"]))
        # --verbosity=-1, not -q: it sets the level outright, so a repo's own `addopts = "-q"` cannot
        # stack it to -qq, which drops the "N passed" line min_tests reads (#515).
        gates.append(Gate("pytest", f"{prefix}pytest -x --verbosity=-1", 180, min_tests=1,
                          forbid_output=["no tests ran", "collected 0 items"]))
        return gates
    if name == "node":
        runner = stack.node_runner(root)
        gates = [Gate("lint", f"{runner} run --if-present lint", 60)]
        if (root / "tsconfig.json").is_file():
            # `bun exec` does not put node_modules/.bin on PATH; `bun x` resolves the local bin (#945).
            tsc = "bun x tsc --noEmit" if runner == "bun" else f"{runner} exec tsc --noEmit"
            gates.append(Gate("tsc", tsc, 120))
        gates.append(Gate("test", f"{runner} test", 180))
        return gates
    if name == "go":
        return [Gate("go-vet", "go vet ./...", 60), Gate("go-test", "go test ./...", 180)]
    if name == "rust":
        return [Gate("cargo-check", "cargo check --all-targets", 180), Gate("cargo-test", "cargo test", 300)]
    if name == "none":
        return []
    raise GateConfigError(f"unknown gate preset {name!r}; choose auto, python, uv-workspace, node, go, rust or none")


def _extra(raw: object) -> list[Gate]:
    if not isinstance(raw, list):
        raise GateConfigError("[gates] extra must be a list of tables: [{ name = \"e2e\", run = \"…\" }]")
    gates = []
    for i, entry in enumerate(raw):
        if not isinstance(entry, dict) or not entry.get("name") or not entry.get("run"):
            raise GateConfigError(f"[gates] extra[{i}] needs a name and a run command")
        unknown = set(entry) - GATE_KEYS
        if unknown:
            raise GateConfigError(f"[gates] extra[{i}] ({entry['name']}): unknown key(s) {', '.join(sorted(unknown))}")
        forbid = entry.get("forbid_output", [])
        if not isinstance(forbid, list):
            raise GateConfigError(f"[gates] extra[{i}] ({entry['name']}): forbid_output must be a list of strings")
        workers = entry.get("workers")
        if workers is not None and (type(workers) is not int or workers < 1):
            raise GateConfigError(f"[gates] extra[{i}] ({entry['name']}): workers must be a whole number, 1 or more")
        for key in ("timeout_s", "must_exit", "min_tests", "max_skips"):  # "600" is no number, and true is 1 to int()
            if type(entry.get(key, 0)) not in ((int, float) if key == "timeout_s" else (int,)):
                raise GateConfigError(f"[gates] extra[{i}] ({entry['name']}): {key} must be a {'' if key == 'timeout_s' else 'whole '}number")
        gates.append(Gate(
            name=str(entry["name"]), run=str(entry["run"]), timeout_s=entry.get("timeout_s", 180),
            must_exit=int(entry.get("must_exit", 0)), min_tests=entry.get("min_tests"),
            max_skips=entry.get("max_skips"), forbid_output=[str(s) for s in forbid],
            changed_only=entry.get("changed_only"), source="extra", workers=workers,
        ))
    return gates


def configured(project: Path, cfg: dict) -> tuple[str, list[Gate]]:
    """(preset name actually used, gates in run order). Names must be unique."""
    from dkify import budget, config, stack

    section = cfg.get("gates", {}) if isinstance(cfg.get("gates"), dict) else {}
    chosen = section.get("preset", "auto")
    own_stack = config.choice(cfg, "stack", "auto")  # a misspelt stack is not "auto", and a misspelt capture mode
    config.choice(cfg, "capture.mode", "failures")  # is not "failures": a ConfigError (main() says it), no gate runs
    config.refuse(cfg, "gates", "capture")  # a budget, timeout or log cap of another type is no number
    if chosen == "auto":
        chosen = stack.effective(project, own_stack)
    share = min(4, budget.size(cfg))  # a preset gate never asks for the whole machine (#734)
    gates = [replace(g, workers=1 if g.name in SERIAL_PRESETS else share) for g in preset(project, chosen)]
    gates += _extra(section.get("extra", []))
    names = [g.name for g in gates]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        raise GateConfigError(f"gate names must be unique: {', '.join(dupes)}")
    return chosen, gates


def lane_gates(cfg: dict, gates: list[Gate]) -> list[Gate]:
    """`[gates] lane` (#666): the gates `task verify` runs in a swarm lane's worktree, in their listed order. `test:changed`
    runs that gate on the changed files only, `test:.py,.pyi` on those with these suffixes, `test:affected` on the
    tests the change affects (`affected`). Empty: every gate."""
    from dkify import config

    by_name, picked = {g.name: g for g in gates}, []
    for entry in config.get(cfg, "gates.lane") or []:
        key = str(entry)
        name, colon, scope = (key, "", "") if key in by_name else key.rpartition(":")
        if colon and scope not in ("affected", "changed") and not all(
                ext.startswith(".") and len(ext) > 1 for ext in scope.split(",")):
            raise GateConfigError(f"[gates] lane: no gate or valid scope {entry!r}")
        if name not in by_name or colon and not scope:
            raise GateConfigError(f"[gates] lane: no gate {entry!r}; name one from `dkify gates list` (e.g. \"test:changed\")")
        picked.append(replace(by_name[name], changed_only=True if scope == "changed" else scope if scope == "affected"
                              else scope.split(",")) if scope else by_name[name])
    return picked or gates


def verify_timeout_ms(cfg: dict, gates: list[Gate], wait: bool = True, *, cap: bool = True) -> int:
    """The shell-tool timeout for `task verify` (#666): every gate's timeout_s, one wait for the gate budget, each plugin
    gate, the teardown and a minute for dkify itself, capped at TOOL_TIMEOUT_MS. `wait=False` returns the run alone.
    `cap=False` includes the budget wait without applying an agent shell limit to a direct service subprocess."""
    from dkify import config

    def num(key: str, default: float) -> float:
        value = config.get(cfg, f"gates.{key}", default)
        return float(value) if isinstance(value, (int, float)) else default

    run = (sum(g.timeout_s for g in gates) + 60 + num("plugin_timeout_s", 300) * len(config.get(cfg, "gates.plugins") or [])
           + (num("teardown_timeout_s", 120) if config.get(cfg, "gates.teardown") else 0))
    if not wait:
        return int(run * 1000)
    # A trusted foreground verifier has its own deadline and no agent shell tool cap.
    total = int((run + num("budget_timeout_s", 3600)) * 1000)
    return min(total, TOOL_TIMEOUT_MS) if cap else total


# ----------------------------------------------------------------------------- redaction and capture

_SECRETS = paths.data("secret-patterns")  # one list, shared with validate; `log_only` is for logs alone
SECRET_PATTERNS = tuple(re.compile(p) for p in _SECRETS["patterns"] + _SECRETS["log_only"])
ASSIGNMENT = re.compile(
    r"(?i)\b([A-Z0-9_]*(?:api[_-]?key|token|secret|password|passwd|credential|auth)[A-Z0-9_]*)"
    r"(\s*[:=]\s*[\"']?)([^\s\"',;]{6,})"
)


def redact(text: str) -> str:
    """Replace obvious credentials. Runs before any truncation, so a cut never exposes half a key."""
    for pattern in SECRET_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    return ASSIGNMENT.sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", text)


def cap(text: str, max_bytes: int) -> str:
    data = text.encode("utf-8", "replace")
    if max_bytes <= 0 or len(data) <= max_bytes:
        return text
    half = max_bytes // 2
    elided = len(data) - 2 * half
    head = data[:half].decode("utf-8", "ignore")
    tail = data[-half:].decode("utf-8", "ignore")
    return f"{head}\n\n… [dkify: {elided} bytes elided — head and tail kept, cap {max_bytes} bytes] …\n\n{tail}"


# ----------------------------------------------------------------------------- environment faults

# Named signatures only: anything else is the code's fault and belongs to the agent.
# `gate` signatures are read from gate output; `agent` ones from what an agent CLI or a
# worktree setup reported (a test that asserts a 401 must not look like missing credentials).
ENV_SIGNATURES = tuple((w, c, re.compile(p)) for w, c, p in paths.data("env-signatures")["signatures"])


def environment_signature(output: str, exit_code: int | None = None, source: str = "gate") -> tuple[str, str] | None:
    """(category, the matching line) when a failure is the environment's, not the code's."""
    clean = ANSI.sub("", output)
    for where, category, pattern in ENV_SIGNATURES:
        if where != source:
            continue
        m = pattern.search(clean)
        if m:
            return category, m.group(0).strip()[:300]
    if exit_code == 127:
        return "tool_missing", "exit 127: the command never ran"
    return None


def _tool_of(command: str) -> tuple[str | None, str | None]:
    """(binary to resolve, tool uv will run) for a gate command; None if it cannot be parsed."""
    try:
        words = shlex.split(command)
    except ValueError:
        return None, None
    words = [w for w in words if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", w)] or [""]
    binary = words[0]
    if binary == "uv" and len(words) > 1 and words[1] == "run":
        rest = [w for w in words[2:] if not w.startswith("-")]
        return "uv", rest[0] if rest else None
    return binary, None


def preflight(project: Path, gates: list[Gate], env: dict | None = None) -> list[GateResult]:
    """Every gate whose tool cannot be resolved, as an `unavailable` result. Nothing is run."""
    path = (env or os.environ).get("PATH")
    missing = []
    for gate in gates:
        binary, _ = _tool_of(gate.run)
        if not binary or binary in SHELL_WORDS:
            continue
        found = (project / binary).exists() if "/" in binary else shutil.which(binary, path=path)
        if not found:
            missing.append(GateResult(gate.name, "unavailable", 127, 0, None,
                                      reason=f"{binary} is not installed or not on PATH",
                                      env_category="tool_missing", signature=f"{binary}: command not found",
                                      command=gate.run))
    return missing


# ----------------------------------------------------------------------------- changed files


class GitError(Exception):
    pass


def _excluded(project: Path) -> list[str]:
    extra = project / ".dk" / "gate-exclude"
    globs = list(ALWAYS_EXCLUDED)
    if extra.is_file():
        globs += [l.strip() for l in extra.read_text().splitlines() if l.strip() and not l.startswith("#")]
    return globs


def working_changes(project: Path, base: str = "HEAD") -> list[str]:
    """Tracked changes against `base` plus untracked files. Raises GitError if git cannot say."""
    found: set[str] = set()
    for argv in (["git", "diff", "--name-only", "-z", "--no-renames", "--relative", base],
                 ["git", "ls-files", "--others", "--exclude-standard", "-z"]):
        try:
            out = subprocess.run(argv, cwd=project, capture_output=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise GitError(f"{' '.join(argv)}: {exc}") from None
        if out.returncode != 0:
            raise GitError(f"{' '.join(argv)}: {out.stderr.decode(errors='replace').strip()}")
        found.update(p for p in out.stdout.decode().split("\0") if p)
    return sorted(found)


def affected(project: Path, changed: list[str]) -> list[str] | None:
    """The changed tests plus the tracked tests named for each changed file's stem (`foo.py` -> `test_foo.py`,
    `foo.test.ts`); None (run the whole gate) when a changed or deleted file is no test and has none (#759)."""
    is_test = lambda rel: any(fnmatch(Path(rel).name, g) for g in TEST_NAMES)
    stem = lambda rel: Path(rel).name.split(".")[0]  # foo.test.ts -> foo
    subject = lambda rel: stem(rel).removeprefix("test_").removesuffix("_test")
    tests: dict[str, list[str]] = {}
    for rel in (paths.git(project, "ls-files", "--cached", "--others", "--exclude-standard") or "").splitlines():
        if is_test(rel) and (project / rel).is_file():
            tests.setdefault(subject(rel), []).append(rel)
    picked: set[str] = set()
    for rel in changed:
        if is_test(rel):
            picked.update([rel] if (project / rel).is_file() else [])
        elif not (found := tests.get(stem(rel))):
            return None
        else:
            picked.update(found)
    return sorted(picked)


def relevant(project: Path, gate: Gate, changed: list[str]) -> list[str]:
    excluded = _excluded(project)
    keep = []
    for rel in changed:
        if not (project / rel).is_file() or any(fnmatch(rel, g) for g in excluded):
            continue  # deletions are not checkable
        if isinstance(gate.changed_only, list) and not rel.endswith(tuple(gate.changed_only)):
            continue
        keep.append(rel)
    return keep


# ----------------------------------------------------------------------------- running


def _policy(gate: Gate, output: str) -> str:
    clean = ANSI.sub("", output).lower()  # case-blind as in 3.x: "No tests found" catches "no tests found"
    reasons = []
    for needle in gate.forbid_output:
        if needle.lower() in clean:
            reasons.append(f"output contains forbidden {needle!r}")
    if gate.min_tests is not None:
        passed = sum(int(n) for n in PASSED.findall(clean))
        if passed < gate.min_tests:
            reasons.append(f"{passed} test(s) passed, at least {gate.min_tests} required")
    if gate.max_skips is not None:
        skipped = sum(int(n) for n in SKIPPED.findall(clean))
        if skipped > gate.max_skips:
            reasons.append(f"{skipped} test(s) skipped, at most {gate.max_skips} allowed")
    return "; ".join(reasons)


def _spawn(command: str, project: Path, env: dict, timeout_s: int) -> tuple[int, str, str, bool]:
    """Run one shell command as the leader of its own session, and own its whole group on every way out
    (`dkify.proc`): whatever the gate left running goes with it a second after it exits."""
    code, out, err, timed_out = proc.run(command, cwd=project, env=env, timeout=timeout_s, reap=1.0)
    return code, out.decode("utf-8", "replace"), err.decode("utf-8", "replace"), timed_out


@contextlib.contextmanager
def task_run(project: Path, cfg: dict, context: dict[str, str]):
    """Hold `<dk home>/tasks/<run_id>.lock` (an flock dkify 3.0 holds too: a cleaner's sign the run is live) while
    the gates work; then, whatever happened, run `[gates] teardown` (log `.dk/runs/<run_id>/teardown.log`)."""
    from dkify import config, runlog

    config.refuse(cfg, "gates", "capture", "rollback")  # what verify, abandon and the teardown read: stop before any of it
    lock, section = paths.dk_home() / "tasks" / f"{context['DK_RUN_ID']}.lock", cfg.get("gates") or {}
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            try:
                if command := section.get("teardown"):
                    teardown_start = time.monotonic()
                    code, out, err, late = _spawn(command, project, gate_env(project, context),
                                                  section.get("teardown_timeout_s") or 120)
                    log = runlog.run_dir(project, context["DK_RUN_ID"]) / "teardown.log"
                    log.write_text(redact(f"$ {command}\n# exit {code}\n{out}{err}"), encoding="utf-8")
                    emit.event("task.teardown", f"  teardown {'TIMEOUT' if late else f'exit {code}'} → "
                               f"{log.relative_to(project)}", run_id=context["DK_RUN_ID"], exit=code, timed_out=late,
                               ms=round((time.monotonic() - teardown_start) * 1000))
            except proc.Signalled as exc:
                emit.event("task.teardown", f"  teardown INTERRUPTED by {exc.name}", run_id=context["DK_RUN_ID"],
                           exit=-exc.signum, interrupted=exc.name)
                raise
            finally:
                lock.unlink(missing_ok=True)  # while still held, so no prober can mistake it


def gate_env(project: Path, context: dict[str, str], base: dict | None = None) -> dict:
    env = dict(base if base is not None else os.environ)
    for key in (*SCRUBBED_ENV, *LOCATING_ENV):  # git exports GIT_DIR/GIT_INDEX_FILE to hooks in a linked worktree:
        env.pop(key, None)  # a gate's `git init` or `git config` would land in this repository, not its own
    env.update({k: v for k, v in context.items() if v is not None})
    return env


def budget_env(env: dict, workers: int) -> dict:
    """`env` plus the gate's grant, and DK_GATE_SLOT_PID: the pid holding it. `pytest -n auto` starts
    PYTEST_XDIST_AUTO_NUM_WORKERS workers (an explicit `-n 8` is left alone, and a smaller inherited value is kept).
    Vitest's own variables are NOT set: they override `fileParallelism: false` upwards, so pass
    `--maxWorkers=$DK_GATE_WORKERS` instead."""
    inherited = env.get("PYTEST_XDIST_AUTO_NUM_WORKERS", "")
    xdist = inherited if inherited.isdigit() and 0 < int(inherited) < workers else str(workers)
    return {**env, "DK_GATE_WORKERS": str(workers), "PYTEST_XDIST_AUTO_NUM_WORKERS": xdist,
            "DK_GATE_SLOT_PID": str(getattr(workers, "holder", os.getpid()))}


def run_one(project: Path, gate: Gate, *, run_id: str, changed: list[str] | None, env: dict,
            cfg: dict) -> GateResult:
    """Run a single gate and write its full, redacted log. `changed=None` means git failed."""
    metrics = {}
    result = _run_measured(project, gate, run_id, changed, env, cfg, metrics)
    result.metrics = metrics
    return result


def _run_measured(project, gate, run_id, changed, env, cfg, metrics) -> GateResult:
    from dkify import budget

    command = gate.run
    if gate.changed_only:
        if changed is None:
            return GateResult(gate.name, "fail", None, 0, None, command=command,
                              reason="git could not list the changed files; refusing green")
        files = affected(project, changed) if gate.changed_only == "affected" else relevant(project, gate, changed)
        if gate.changed_only == "affected":
            metrics["selection"] = "full_no_mapping" if files is None else "affected"
        if files == []:
            scope = "any changed file" if gate.changed_only is True else " ".join(gate.changed_only or [])
            return GateResult(gate.name, "skipped", None, 0, None, command=command,
                              reason=f"no changed file matches {scope}")
        quoted = " ".join(shlex.quote(f) for f in files or [])  # None: a change with no test of its own, the whole gate
        command = command.replace("{files}", quoted) if "{files}" in command else f"{command} {quoted}".rstrip()
    metrics.update(requested=gate.workers or budget.size(cfg), granted=0)
    waiting = started = time.monotonic()
    try:
        with budget.hold(cfg, gate.name, gate.workers, env) as workers:
            started = time.monotonic()  # the wait for a slot is not the gate's time
            metrics.update(wait_ms=round((started - waiting) * 1000, 3), granted=int(workers))
            code, out, err, timed_out = _spawn(command, project, budget_env(env, workers), gate.timeout_s)
    except TimeoutError as exc:
        metrics["wait_ms"] = round((time.monotonic() - waiting) * 1000, 3)
        return GateResult(gate.name, "unavailable", None, 0, None, command=command, reason=f"{gate.name}: {exc}",
                          env_category="gate_budget", signature="no free slot in the machine's gate budget")
    except proc.Signalled as exc:  # its group is gone; not a pass, and never a silent nothing
        return GateResult(gate.name, "interrupted", -exc.signum, int((time.monotonic() - started) * 1000), None,
                          command=command, reason=f"{gate.name}: interrupted by {exc.name}")
    ms = int((time.monotonic() - started) * 1000)
    combined = out + ("\n" if out and err else "") + err
    if "FULL TURBO" in combined and code == gate.must_exit and not timed_out:  # #877: a replay is not an execution
        emit.warn(f"{gate.name}: the output says FULL TURBO — a cached replay, not the tests running. The gate passed on "
                  f"a cache hit: declare it with a cache-busting flag (e.g. `--force`) if a task's change must execute "
                  f"here", gate=gate.name)
    if timed_out:
        code = -1
        err += f"\nTIMEOUT after {gate.timeout_s}s"
    log = _write_log(project, run_id, gate, command, code, ms, out, err, cfg)
    tail = redact(ANSI.sub("", combined))[-1500:]
    if timed_out:  # #785: say what the machine was doing, so a timeout under load is not read as a slow gate
        try:
            note = budget.state(cfg)
        except Exception:  # the reason must never cost the record
            note = ""
        return GateResult(gate.name, "timeout", -1, ms, log, command=command, tail=tail,
                          reason=f"{gate.name} timed out after {gate.timeout_s}s (ran {ms / 1000:.1f}s)"
                                 + (f"; {note}" if note else ""))
    if code != gate.must_exit:
        env_fault = environment_signature(combined, code)
        if env_fault:
            return GateResult(gate.name, "unavailable", code, ms, log, command=command, tail=tail,
                              reason=f"{gate.name}: environment fault ({env_fault[0]})",
                              env_category=env_fault[0], signature=env_fault[1])
        return GateResult(gate.name, "fail", code, ms, log, command=command, tail=tail,
                          reason=f"{gate.name}: exit {code}")
    policy = _policy(gate, combined)
    if policy:
        return GateResult(gate.name, "fail", code, ms, log, command=command, tail=tail,
                          reason=f"{gate.name}: {policy}")
    return GateResult(gate.name, "pass", code, ms, log, command=command)


def _write_log(project: Path, run_id: str, gate: Gate, command: str, code: int, ms: int,
               out: str, err: str, cfg: dict) -> str | None:
    from dkify import runlog

    mode, max_bytes = runlog.capture_settings(cfg)
    if mode == "off":
        return None
    body = (f"$ {command}\n# gate {gate.name} · exit {code} · {ms} ms · timeout {gate.timeout_s}s\n"
            f"\n===== stdout =====\n{out}\n===== stderr =====\n{err}\n")
    text = cap(redact(body), max_bytes)
    directory = runlog.runs_dir(project) / run_id / "gates"
    directory.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", gate.name)
    target = directory / f"{safe}.log"
    tmp = directory / f".{safe}.log.tmp"
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, target)
    return str(target.relative_to(project))


def _describe(result: GateResult) -> str:
    label = {"pass": "pass", "skipped": "SKIPPED", "fail": "FAIL", "unavailable": "UNAVAILABLE",
             "timeout": "TIMEOUT", "interrupted": "INTERRUPTED"}[result.outcome]
    line = f"  gate {result.name:<12} {label:<11} {result.ms / 1000:6.1f}s"
    if result.reason and result.outcome != "pass":
        line += f"  {result.reason}"
    elif result.reason:
        line += f"  ({result.reason})"
    if result.log and result.outcome != "pass":
        line += f"  → {result.log}"
    return line


def run_all(project: Path, gates: list[Gate], *, run_id: str, changed: list[str] | None, context: dict[str, str],
            cfg: dict, env: dict | None = None) -> list[GateResult]:
    """Run gates in order, stopping at the first that is not green. Streams one line per gate."""
    full_env = gate_env(project, context, env)
    if changed is not None:
        full_env["DK_CHANGED_FILES"] = "\n".join(changed)
    results: list[GateResult] = []
    for result in preflight(project, gates, full_env):
        results.append(result)
    if results:
        for result in results:
            emit.event("gate.result", _describe(result), **result.record(), run_id=run_id)
        return results
    for gate in gates:
        result = run_one(project, gate, run_id=run_id, changed=changed, env=full_env, cfg=cfg)
        results.append(result)
        emit.event("gate.result", _describe(result), **result.record(), run_id=run_id)
        if not result.passed:
            break
    return results


def verdict(results: list[GateResult]) -> str:
    """pass | fail | unavailable | timeout | interrupted — the first non-green outcome decides.

    A skipped gate is green: its `changed_only` scope matched nothing, so it has no verdict to give. The run's own
    record keeps the skip, which is what makes a short list honest (FR-010)."""
    for result in results:
        if not result.passed:
            return result.outcome
    return "pass"


# ----------------------------------------------------------------------------- CLI: dkify gates list|run


FULL_RECORD = "full-gates.json"  # in .dk/runs/: the last run of every configured gate, #666's `full_gates` shape


def tag_gate(project: Path, cfg: dict) -> dict:
    """The principle-tag check as a gate-shaped record (#939): the full-gates verdict is the last word before the
    default branch, so a tag violation fails it there rather than surfacing a wave later."""
    from dkify import tags

    hits = tags.check(project, cfg, severity="error")
    reason = None
    if hits:
        shown = "; ".join(f"{h['tag']} {h['path']}:{h.get('line') or 0} {h['message']}" for h in hits[:3])
        reason = f"{len(hits)} tag violation(s): {shown}" + (" …" if len(hits) > 3 else "")
    return {"name": "tags", "exit": 1 if hits else 0, "passed": not hits, "ms": 0, "log": None,
            "outcome": "fail" if hits else "pass", "command": "dkify tag check", "reason": reason}


def save_full(project: Path, record: dict) -> None:
    from dkify import runlog

    record = {**record, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    runlog.write_json(runlog.runs_dir(project) / FULL_RECORD, record)
    emit.event("gates.full", f"full-gates record for {record['head'][:12]}: {record['verdict']}",
               head=record["head"], verdict=record["verdict"], failed=record.get("failed"))


def merge_unverified(project: Path) -> str | None:
    """#708: the NOT VERIFIED line while HEAD's own first-parent history merges the default branch and no green
    full-gates record on HEAD (or an ancestor of it) contains that merge; None when nothing is merged or one does."""
    from dkify import runlog, tags

    git = lambda *a: paths.git(project, *a)  # noqa: E731
    if not (branch := tags.default_branch(project)):
        return None
    twin = branch.removeprefix("origin/") if branch.startswith("origin/") else f"origin/{branch}"
    refs = [r for r in (branch, twin) if git("rev-parse", "--verify", "--quiet", r) is not None]
    merges = (git("rev-list", "--first-parent", "--merges", "--parents", "HEAD", "--not", *refs) or "").splitlines()
    merge = next((c[0] for c in map(str.split, merges)
                  if any(git("merge-base", "--is-ancestor", p, r) is not None for p in c[2:] for r in refs)), None)
    if merge is None:
        return None
    try:
        got = json.loads((runlog.runs_dir(project) / FULL_RECORD).read_text())
    except (OSError, ValueError):
        got = {}
    head = got.get("head") or ""
    covers = bool(head) and all(git("merge-base", "--is-ancestor", a, b) is not None
                                for a, b in ((merge, head), (head, "HEAD")))
    if covers and got.get("verdict") == "pass":
        return None
    why = (f"the full gates on {head[:12]} are not green ({got.get('verdict')}): {got.get('failed') or got.get('reason')}"
           if covers else "no full gates have passed since")
    return f"NOT VERIFIED: HEAD merges {branch} ({merge[:12]}) and {why}; run `dkify gates run` on this head"


def cmd_list(args) -> int:
    from dkify import config

    project = paths.require_project()
    cfg, _ = config.load(project)
    try:
        chosen, gates = configured(project, cfg)
    except GateConfigError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    if not emit.JSON:
        emit.say(f"preset: {chosen}" + ("" if gates else " — no gates: `dkify task verify` checks the diff only"))
        for gate in gates:
            scope = ""
            if gate.changed_only:
                scope = "  [affected tests]" if gate.changed_only == "affected" else \
                    f"  [changed {'files' if gate.changed_only is True else ' '.join(gate.changed_only)}]"
            policy = []
            if gate.min_tests is not None:
                policy.append(f"min_tests={gate.min_tests}")
            if gate.max_skips is not None:
                policy.append(f"max_skips={gate.max_skips}")
            if gate.forbid_output:
                policy.append(f"forbid={gate.forbid_output}")
            emit.say(f"  {gate.name:<12} {gate.run}  (timeout {gate.timeout_s}s){scope}"
                     + (f"  {' '.join(policy)}" if policy else "") + f"  [{gate.source}]")
    required, capped = verify_timeout_ms(cfg, gates, wait=False), verify_timeout_ms(cfg, gates)
    if required > capped:  # #780: the cap is real, so say it rather than advertise a timeout the gates overrun
        emit.warn(f"the gates need {required // 1000}s but one shell call waits {capped // 1000}s: a foreground "
                  "`dkify task verify` is moved to the background, and its result is read with `dkify task wait`. Set "
                  "[gates] lane (e.g. [\"typecheck\", \"test:changed\"]) to bring a lane's verify under the cap")
    emit.result({"preset": chosen, "gates": [g.as_dict() for g in gates], "verify_timeout_ms": capped,
                 "verify_timeout_required_ms": required,
                 "verify_timeout_uncapped_ms": verify_timeout_ms(cfg, gates, cap=False)})
    return 0


def cmd_run(args) -> int:
    from dkify import config, runlog

    project = paths.require_project()
    cfg, _ = config.load(project)
    try:
        _, gates = configured(project, cfg)
    except GateConfigError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    if args.only:
        wanted = set(args.only.split(","))
        gates = [g for g in gates if g.name in wanted]
        unknown = wanted - {g.name for g in gates}
        if unknown:
            emit.event("error", f"no gate named {', '.join(sorted(unknown))}; `dkify gates list` shows them", log=False)
            return 2
    if not gates:
        emit.result({"verdict": "pass", "gates": []}, "no gates configured; nothing to run")
        return 3
    try:
        changed: list[str] | None = working_changes(project, args.base)
    except GitError as exc:
        emit.warn(f"git failed, changed-only gates will refuse green: {exc}")
        changed = None
    run_id = runlog.new_run_id()
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=project, capture_output=True, text=True).stdout.strip()
    context = {"DK_RUN_ID": run_id, "DK_PRE_SHA": head, "DK_TASK_ID": "", "DK_FEATURE": "", "DK_WORKTREE": str(project)}
    results, stopped = None, None
    try:
        with task_run(project, cfg, context):
            results = run_all(project, gates, run_id=run_id, changed=changed, cfg=cfg, context=context)
    except proc.Signalled as exc:  # in the teardown: the gates' verdict stands, the exit says what stopped it
        if results is None:
            raise
        stopped = exc
    outcome = verdict(results)
    tags_run = None if args.only else tag_gate(project, cfg)  # #939: the last word before the default branch
    if tags_run is not None and not tags_run["passed"]:
        outcome = "fail"
    if not args.only:  # every configured gate: the full-gates record for this head (#708)
        failed = next((r for r in results if not r.passed), None)
        save_full(project, {"verdict": outcome,
                            "failed": "tags" if tags_run and not tags_run["passed"] else (failed and failed.name),
                            "reason": (tags_run["reason"] if tags_run and not tags_run["passed"] else None)
                            or (failed and failed.reason),
                            "exit": 1 if tags_run and not tags_run["passed"] else (failed and failed.exit),
                            "gates": [r.record() for r in results] + ([tags_run] if tags_run else []), "head": head})
    skipped = sum(1 for r in results if r.outcome == "skipped")
    emit.result({"verdict": outcome, "run_id": run_id, "skipped": skipped,
                 "gates": [r.record() for r in results] + ([tags_run] if tags_run else [])},
                f"gates: {outcome}" + (f" ({skipped} skipped)" if skipped else "")
                + ("" if outcome == "pass" else f" — logs in .dk/runs/{run_id}/gates/"))
    if outcome == "interrupted" or stopped:
        return stopped.status if stopped else 128 - results[-1].exit
    return 0 if outcome == "pass" else 1


def register_cli(sub) -> None:
    p = sub.add_parser("gates", help="list or run this project's verification gates")
    gsub = p.add_subparsers(dest="gates_action", metavar="<action>")
    q = gsub.add_parser("list", help="show the gates `dkify task verify` runs, in order")
    q.set_defaults(fn=cmd_list)
    q = gsub.add_parser("run", help="run the gates against the working tree (no commit, no rollback)")
    q.add_argument("--only", help="comma list of gate names to run")
    q.add_argument("--base", default="HEAD", help="what changed-only gates diff against (default HEAD)")
    q.set_defaults(fn=cmd_run)
    p.set_defaults(fn=lambda args: (p.print_help(), 2)[1])
