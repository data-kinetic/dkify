"""The coordinated swarm's deterministic half: `dkify swarm prepare|report|merge|status|abort`.

The lead (the `dk-swarm` skill, in the user's own agent session) dispatches one `dk-worker`
per task; dkify does what must not be left to a model:

    prepare  the next runnable wave (graph + state, `--stage` scopes it), capped at
             min(swarm.max_workers, --max-workers). Refuse a dirty tasks.md or declared file
             (#669); never stash, commit or revert the rest of the tree. Worktrees are created ONE AT A TIME (`git worktree add` races on .git
             metadata) at .dk/runs/<run>/worktrees/<task> on dkify/wt/<run>-<task>, then
             `[execution] worktree_setup` runs in each: a failure, a timeout or ANY change
             to tracked state is an environment blocker and that lane gets no worker.
             Each lane gets a brief; the board (.dk/runs/<run>/board.jsonl) gets a line.
    report   the lead appends a worker's final JSON line to the board.
    merge    serially, in wave order, every lane whose own attempt log says `done`:
             `git merge --no-ff`, keeping the target's tasks.md (lanes branch from one tip,
             so their ticks would conflict). Any other conflict → `git merge --abort`, keep
             the branch, report the paths — never resolved automatically. git refuses a merge
             over uncommitted work: that lane is kept, the work left alone. The ticks go in ONE
             tasks.md-only commit; `[gates] lane`'s full gates run only on a clean tree (825).
    abort    remove unmerged lanes (branches with commits are kept unless --force).

Workers record attempts in their worktree's `.dk/runs/`; that content is mirrored into the
lead's tree before a worktree is removed, so the review and the dashboard see every lane.
A lane is connected to DK-OS through the lead's checkout (`paths.connection_root`): nothing
of the connection is copied into a worktree, or back.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import time
from pathlib import Path

from dkify import graph as graph_mod
from dkify import emit, paths, proc, runlog

LANES = ("fast", "mid", "premium")
OUTCOMES = ("done", "gate_failed", "blocked", "env_failed", "timeout", "abandoned")
MERGE_STATES = ("merged", "conflict", "merge_failed", "aborted", "kept")
REQ_ID = re.compile(r"\b(?:FR|SC|NFR)-\d+\b")
ACCEPTANCE_LINES, ACCEPTANCE_BYTES = 20, 4096


class SwarmError(Exception):
    """A precondition failed: exit 2 with the message, which names the remedy."""


# ----------------------------------------------------------------------------- git, files


def git(cwd: Path, *args: str, check: bool = True, input: str | None = None,
        env: dict | None = None) -> subprocess.CompletedProcess:
    """git in its own session (`dkify.proc`): the hooks a merge or `worktree add` runs end with it on a signal."""
    code, out, err, late = proc.run(["git", *args], cwd=cwd, env={**os.environ, **(env or {})}, timeout=600,
                                    input=None if input is None else input.encode(), watchdog=False)
    done = subprocess.CompletedProcess(["git", *args], code, out.decode(errors="replace"), err.decode(errors="replace"))
    if late or (check and code != 0):
        raise SwarmError(f"git {' '.join(args[:3])} " + ("timed out after 600s" if late else
                                                         f"failed: {done.stderr.strip() or done.stdout.strip()}"))
    return done


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


LANE_CONFIG_KEYS = ("lane", "budget", "budget_timeout_s", "plugins", "plugin_timeout_s")


def _toml_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _lane_config(project: Path, wt: Path, cfg: dict) -> None:
    """The lead's effective gate policy into the lane's `.dk/config.local.toml` (#832, #846): a lane that verified with
    other gates, or with the packaged slot budget instead of the lead's, verified something the lead did not ask for.
    The machine-local layer is gitignored, so nothing of it reaches the repository."""
    from dkify import config

    lines = ["# dkify swarm lane: the lead's effective gate policy, written by `dkify swarm prepare` (#832, #846).",
             "# Gitignored, like every config.local.toml.", "[gates]"]
    lines += [f"{key} = {_toml_value(config.get(cfg, f'gates.{key}'))}" for key in LANE_CONFIG_KEYS]
    (wt / ".dk").mkdir(parents=True, exist_ok=True)
    (wt / ".dk" / "config.local.toml").write_text("\n".join(lines) + "\n")


def _link_node_modules(project: Path, wt: Path) -> str | None:
    """A lane with no `[execution] worktree_setup` gets the lead's installed dependencies linked in (#841): `tsc` and
    its neighbours are then on the lane's PATH without a network install. A lead without one writes nothing, and a
    lane that already has one keeps it."""
    lead, lane = project / "node_modules", wt / "node_modules"
    if not lead.is_dir() or lane.exists() or lane.is_symlink():
        return None
    try:
        lane.symlink_to(lead, target_is_directory=True)
    except OSError as exc:
        return f"no node_modules link ({exc}); set [execution] worktree_setup to install this lane's dependencies"
    return f"node_modules linked from the lead checkout ({_rel(project, lead)})"


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _rel(project: Path, path: Path) -> str:
    try:
        return str(path.relative_to(project))
    except ValueError:
        return str(path)


def _lane_policy(wt: Path) -> str | None:
    path = wt / ".dk/config.local.toml"
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() and not path.is_symlink() else None


def _lane_dirty(wt: Path, lane: dict) -> bool:
    policy = _lane_policy(wt)
    if not policy or policy != lane.get("policy_sha256"):
        return True
    # The generated local config can be untracked in projects without DK's ignore rules.
    changes = git(wt, "status", "--porcelain", "--untracked-files=all", "-z").stdout
    return any(line and line != "?? .dk/config.local.toml" for line in changes.split("\0"))


def _dirty(project: Path) -> bool:
    return bool(git(project, "status", "--porcelain", "--untracked-files=all").stdout.strip())


@contextlib.contextmanager
def _lock(project: Path):
    """One swarm mutation at a time per project (prepare, merge and abort all move HEAD)."""
    path = runlog.runs_dir(project) / "swarm.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as fh:
        try:
            import fcntl
            fcntl.flock(fh, fcntl.LOCK_EX)
        except ImportError:  # no flock on this platform: the serial loops still hold
            pass
        yield


def lane_for(row) -> str:
    """The row's [model:] marker when it names a worker lane, else the kind default.
    Workers write code, so docs work goes to `fast` and `judge` is never a worker lane."""
    from dkify.taskrun import KIND_LANE

    for candidate in (row.model, KIND_LANE.get(row.kind)):
        candidate = "fast" if candidate == "docs" else candidate
        if candidate in LANES:
            return candidate
    return "mid"


# ----------------------------------------------------------------------------- run manifest, board


def manifest_path(project: Path, run: str) -> Path:
    return runlog.runs_dir(project) / run / "swarm.json"


def manifests(project: Path) -> list[dict]:
    base = runlog.runs_dir(project)
    found = []
    if base.is_dir():
        for path in base.glob("*/swarm.json"):
            try:
                m = json.loads(path.read_text())
            except ValueError:
                continue
            if isinstance(m, dict) and m.get("run"):  # a truncated or empty manifest is not a run
                found.append(m)
    return sorted(found, key=lambda m: (m.get("created", 0), m["run"]))


def pick_run(project: Path, run: str | None = None, wave: str | None = None) -> dict:
    runs = manifests(project)
    if run:
        runs = [m for m in runs if m["run"] == run]
    if wave is not None:
        runs = [m for m in runs if str(m.get("wave")) == str(wave)]
    if not runs:
        what = f"run {run}" if run else (f"a run for wave {wave}" if wave is not None else "a swarm run")
        raise SwarmError(f"no {what} under .dk/runs/; `dkify swarm prepare` starts one")
    return runs[-1]


def save_manifest(project: Path, m: dict) -> None:
    runlog.write_json(manifest_path(project, m["run"]), m)


def board_path(project: Path, run: str) -> Path:
    return runlog.runs_dir(project) / run / "board.jsonl"


def board_append(project: Path, run: str, **fields: object) -> dict:
    line = {"ts": _now(), **fields}
    path = board_path(project, run)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(line, default=str) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    return line


def board(project: Path, run: str) -> list[dict]:
    path = board_path(project, run)
    if not path.is_file():
        return []
    lines = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        with contextlib.suppress(ValueError):
            lines.append(json.loads(raw))
    return lines


def lanes(project: Path, m: dict) -> dict[str, dict]:
    """Per task: the board folded (later lines win) plus the lane's own attempt log. A lane is
    `finished` once its worker reported, setup failed, or its log says done."""
    folded: dict[str, dict] = {t: {"task": t} for t in m["tasks"]}
    for line in board(project, m["run"]):
        if line.get("task") in folded:
            entry = folded[line["task"]]
            entry.update({k: v for k, v in line.items() if v is not None})
            if line.get("source") == "worker":
                entry["reported"] = line.get("outcome")
    for tid, entry in folded.items():
        wt = Path(entry.get("worktree") or "")
        attempt = runlog.latest_by_task(wt, m["feature"]).get(tid) if entry.get("worktree") and wt.is_dir() else None
        entry["attempt"] = attempt
        entry["verified"] = (attempt or {}).get("outcome")
        entry["outcome"] = entry["verified"] if entry["verified"] == "done" else (
            entry.get("reported") or entry["verified"] or ("env_failed" if entry.get("status") == "env_failed" else None))
        entry["commit"] = (attempt or {}).get("commit") if entry["verified"] == "done" else entry.get("commit")
        entry["finished"] = bool(entry.get("reported") or entry["verified"] == "done"
                                 or entry.get("status") in ("env_failed", *MERGE_STATES))
        entry["agent"] = f"dk-worker-{entry.get('lane', 'mid')}"
        failed = next((g for g in (attempt or {}).get("gates") or [] if not g.get("passed")), None)
        entry["log"] = (failed or {}).get("log") or entry.get("setup_log")
    return folded


# ----------------------------------------------------------------------------- worktree setup


def setup_commands(cfg: dict) -> tuple[list[str], int]:
    from dkify import config

    config.refuse(cfg, "execution.worktree_setup_timeout_s")
    raw = config.get(cfg, "execution.worktree_setup")
    timeout = config.get(cfg, "execution.worktree_setup_timeout_s") or 600
    if raw in (None, "", []):
        return [], timeout
    if isinstance(raw, str):
        return [raw], timeout
    if isinstance(raw, list) and raw and all(isinstance(c, str) and c.strip() for c in raw):
        return list(raw), timeout
    raise SwarmError("[execution] worktree_setup must be a command string or a list of command strings")


def tracked_state(wt: Path) -> dict:
    """HEAD plus every path `git status` reports, with its content hash."""
    found: dict[str, list] = {}
    out = git(wt, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames").stdout
    for entry in (e for e in out.split("\0") if e):
        rel = entry[3:]
        digest = git(wt, "hash-object", "--", rel, check=False).stdout.strip() if (wt / rel).is_file() else None
        found[rel] = [entry[:2], digest]
    return {"head": git(wt, "rev-parse", "HEAD").stdout.strip(), "paths": found}


def _shell(command: str, cwd: Path, env: dict, timeout: float, log) -> int | None:
    """Run one shell command in its own process group (`dkify.proc`); None on timeout (the group is killed)."""
    code, _, _, timed_out = proc.run(command, cwd=cwd, env=env, timeout=max(timeout, 0.1), stdout=log,
                                     stderr=subprocess.STDOUT)
    return None if timed_out else code


def run_setup(wt: Path, commands: list[str], timeout: int, env: dict, log_path: Path) -> str | None:
    """None when the worktree is ready; else why it is an environment failure."""
    before = tracked_state(wt)
    deadline = time.monotonic() + timeout
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("w", encoding="utf-8") as log:
        for command in commands:
            log.write(f"$ {command}\n")
            log.flush()
            code = _shell(command, wt, env, deadline - time.monotonic(), log)
            if code is None:
                return f"`{command}` timed out after {timeout}s"
            if code != 0:
                return f"`{command}` exited {code}"
    after = tracked_state(wt)
    if after != before:
        moved = ["HEAD"] if after["head"] != before["head"] else []
        changed = sorted(p for p in set(before["paths"]) | set(after["paths"])
                         if before["paths"].get(p) != after["paths"].get(p))
        return (f"changed tracked state ({', '.join((moved + changed)[:5])}); setup outputs must be gitignored")
    return None


# ----------------------------------------------------------------------------- brief


def acceptance(feature_dir: Path, row) -> list[str]:
    ids = sorted(set(REQ_ID.findall(row.raw)))
    spec = feature_dir / "spec.md"
    if not ids or not spec.is_file():
        return []
    patterns = [re.compile(re.escape(i) + r"\b") for i in ids]
    found, size = [], 0
    for line in spec.read_text(encoding="utf-8").splitlines():
        if any(p.search(line) for p in patterns):
            size += len(line.encode())
            if len(found) >= ACCEPTANCE_LINES or size > ACCEPTANCE_BYTES:
                break
            found.append(line.strip())
    return found


def plan_pointer(feature_dir: Path, row) -> str:
    plan = feature_dir / "plan.md"
    if not plan.is_file():
        return "no plan.md for this feature"
    names = [f.rstrip("/") for f in row.files] + [row.id]
    hits = [n for n, line in enumerate(plan.read_text(encoding="utf-8").splitlines(), 1)
            if any(name and name in line for name in names)][:8]
    return f"`{plan}`" + (f" — your task's files or id appear at line(s) {', '.join(map(str, hits))}" if hits
                          else " — read the approach section")


def brief_text(m: dict, feature_dir: Path, row, lane: str, wt: Path, verify_ms: int = 600_000, over: bool = False) -> str:
    feature, run, wave, task = m["feature"], m["run"], m["wave"], row.id
    lines = acceptance(feature_dir, row)
    cited = ", ".join(sorted(set(REQ_ID.findall(row.raw)))) or "none"
    files = ", ".join(f"`{f}`" for f in row.files) or "none declared — touch only what the row describes"
    worker_json = json.dumps({"task": task, "outcome": "done|gate_failed|blocked|env_failed", "commit": "<sha or null>",
                              "summary": "<one sentence>", "blocker": "<reason or null>"})
    return "\n".join([
        f"# Brief — {task} (swarm {run}, wave {wave})",
        "",
        f"- Feature: `{feature}`",
        f"- Lane: `{lane}` (worker agent `dk-worker-{lane}`)",
        f"- Worktree: `{wt}` — work ONLY inside this path",
        f"- Branch: `dkify/wt/{run}-{task}` (dkify merges it; you never do)",
        "",
        "## Task",
        "",
        row.raw.strip(),
        "",
        f"Declared files: {files}",
        "",
        f"## Acceptance (spec.md, cited: {cited})",
        "",
        *([f"- {line.lstrip('-* ')}" for line in lines] or [f"The row cites no FR/SC ids: read `{feature_dir / 'spec.md'}`."]),
        "",
        "## Plan",
        "",
        plan_pointer(feature_dir, row),
        "",
        "## Commands (exactly these, from the worktree)",
        "",
        "```",
        f"cd {wt}",
        f"export DKIFY_SWARM_RUN={run} DKIFY_WAVE={wave}",
        f"dkify task begin {task} --feature {feature}",
        f"# ... implement {task} only: no commits, no tick, no other task ...",
        f"dkify task verify {task}   # foreground, shell-tool timeout {verify_ms} ms",
        "```",
        "",
        f"Run verify in the foreground with that timeout ({verify_ms} ms, from `[gates]`); never background it; never "
        "write your own wait loop (no Monitor, sleep, pgrep or grep polling). Backgrounded anyway: "
        f"`dkify task wait {task}` (timeout 600000 ms) is the only way to wait; exit 4 = still running, run it again."
        + (" Warning: this project's gates can run longer than that timeout, so expect to need `task wait`." if over else ""),
        "",
        f"Red: read the log it names, fix, and `dkify task verify {task}` again (at most twice more). "
        "Blocked (credentials, a missing tool, an ambiguous requirement): stop and say so.",
        "",
        "## Finish",
        "",
        "End with exactly one JSON line and nothing after it, ONCE, after verify returns. Woken again after it: "
        f"reply `already reported {task}` and stop (`.dk/runs/current/{task}.reported` holds the recorded attempt).",
        "",
        "```",
        worker_json,
        "```",
        "",
    ])


# ----------------------------------------------------------------------------- prepare


def _attribution(project: Path, cfg: dict):
    from dkify import taskrun

    attrib = taskrun.attribution(project, cfg)  # a misspelt `attribution` is a ConfigError: main() says it, exit 2
    env = {}
    if attrib.author:
        name, _, email = attrib.author.rpartition("<")
        env = {"GIT_AUTHOR_NAME": name.strip(), "GIT_AUTHOR_EMAIL": email.rstrip(">").strip()}
    return attrib, env


def _message(subject: str, run: str, attrib) -> str:
    body = f"{subject}\n\nRun-Id: {run}\n"
    return body + (f"\n{attrib.trailer}\n" if attrib.trailer else "")


def _blocker(project: Path, m: dict, feature_dir: Path, tid: str, lane: str, reason: str, log: Path, cfg: dict) -> str:
    """Setup failed: record the blocker in the lead's blockers.md, commit it alone, log env_failed."""
    from dkify import taskrun

    bid, added = taskrun.add_blocker(feature_dir, tid, f"worktree setup failed — {reason}",
                                 detail=f"Swarm run {m['run']}; log `{_rel(project, log)}`. Not dispatched: no model "
                                        "can fix the environment. Fix `[execution] worktree_setup`, then re-run the task.")
    rel = _rel(project, taskrun.blockers_file(feature_dir))
    attrib, env = _attribution(project, cfg)
    if added:  # the same blocker again (a re-run whose setup fails the same way) is already committed
        git(project, "add", "--", rel)
        git(project, "commit", "-q", "-F", "-", "--", rel, input=_message(f"{tid}: blocker {bid} (swarm {m['run']})",
                                                                          m["run"], attrib), env=env)
    runlog.record_attempt(project, feature=m["feature"], task=tid, attempt=0, run_id=m["run"], agent="dkify",
                          lane=lane, outcome="env_failed", gates=[], files=[], commit=None, attempt_ref=None,
                          blockers=[bid], env_category="worktree_setup", wave=m["wave"], swarm_run=m["run"])
    return bid


def prepare(project: Path, args: argparse.Namespace) -> int:
    from dkify import config, features, state, taskrun
    from dkify import stage as stage_mod

    try:
        feature_dir = features.resolve(project, args.feature)
    except features.FeatureError as exc:
        raise SwarmError(str(exc)) from None
    if not state.tasks_path(feature_dir).is_file():
        emit.result({"feature": feature_dir.name, "lanes": [], "reason": "no tasks.md"},
                    f"{feature_dir.name}: no tasks.md yet — /dk-tasks writes one")
        return 3
    unmerged = [m for m in manifests(project) if m["feature"] == feature_dir.name
                and m.get("status") in ("prepared", "unverified")]
    if unmerged and unmerged[-1]["status"] == "unverified":
        raise SwarmError(not_verified(unmerged[-1])[0])
    if unmerged:
        r = unmerged[-1]["run"]
        raise SwarmError(f"swarm run {r} (wave {unmerged[-1]['wave']}) is not merged yet: "
                         f"`dkify swarm merge --run {r}` or `dkify swarm abort --run {r}` first")
    if taskrun.open_tasks(project):
        raise SwarmError(f"{', '.join(taskrun.open_tasks(project))} is open in this tree; verify or abandon it first")
    if git(project, "check-ignore", "-q", ".dk/runs/x", check=False).returncode != 0:
        raise SwarmError(".dk/runs/ is not gitignored, so the lanes' worktrees would show as untracked work; "
                         "add `.dk/runs/` to .gitignore (`dkify sync` does)")
    cfg, _ = config.load(project)
    cap = config.choice(cfg, "swarm.max_workers", 4) or 4  # "many" and true are no width: a ConfigError
    if args.max_workers:
        cap = min(cap, args.max_workers)
    if cap < 1:
        raise SwarmError("swarm.max_workers must be at least 1")
    commands, timeout = setup_commands(cfg)
    from dkify import gates

    try:
        full = gates.configured(project, cfg)[1]
        lane_set, merge_ms = gates.lane_gates(cfg, full), gates.verify_timeout_ms(cfg, full)
        verify_ms, over = gates.verify_timeout_ms(cfg, lane_set), gates.verify_timeout_ms(cfg, lane_set, False) > gates.TOOL_TIMEOUT_MS
        if lane_set is not full and gates.verify_timeout_ms(cfg, full, False) > gates.TOOL_TIMEOUT_MS:
            emit.warn("the full gates `swarm merge` runs can outlast a 600000 ms shell call; if merge is cut off, run "
                      "it again in the foreground: it resumes")
    except gates.GateConfigError as exc:
        raise SwarmError(str(exc)) from None
    try:
        view = state.view(project, feature_dir)
    except state.StateError as exc:
        raise SwarmError(str(exc)) from None
    if view.graph.cycles():
        emit.result({"feature": view.feature, "lanes": [], "cycles": view.graph.cycles()},
                    "cannot plan waves: dependency cycle (`dkify graph check`)")
        return 1
    pending = view.pending
    if args.stage:
        sf = stage_mod.load(feature_dir)
        if sf is None or sf.pointer is None:
            raise SwarmError(f"--stage: {feature_dir.name} has no stage-status.md with a current stage pointer")
        current = sf.stage(sf.pointer)
        pending = {t for t in pending if current.contains(t)}
    runnable = set(view.ids(state.RUNNABLE))
    if getattr(args, "task", None):
        # explicit lanes: the lead picked them (single-lane build, critical-path order)
        wave = [t.strip() for t in args.task.split(",") if t.strip()]
        if len(wave) > cap:
            raise SwarmError(f"--task names {len(wave)} tasks; the cap is {cap}")
        not_ready = [t for t in wave if t not in runnable or t not in pending]
        if not_ready:
            raise SwarmError(f"not runnable now: {', '.join(not_ready)} (`dkify tasks` says why)")
        if len(set(wave)) != len(wave) or worker_wave(view, wave)[1]:
            raise SwarmError("--task requires distinct worker tasks, not [intent:verify] rows")
        clash = [(a, b) for i, a in enumerate(wave) for b in wave[i + 1:]
                 if any(graph_mod.overlaps(x, y) for x in view.tasks[a].row.files for y in view.tasks[b].row.files)]
        if clash:
            raise SwarmError("these tasks declare the same files and cannot share a wave: "
                             + ", ".join(f"{a}/{b}" for a, b in clash))
    else:
        eligible, hand = worker_wave(view, sorted(pending & runnable, key=graph_mod.id_key))
        waves, _ = view.graph.waves(cap, landed=view.landed, pending=set(eligible))
        wave = waves[0] if waves else []
        if hand:
            emit.warn(f"{', '.join(hand)}: [intent:verify] row(s) are not a worker's — no lane was created. Verify "
                      "them in this checkout (`dkify task verify <T>`) when the evidence exists, or defer them",
                      tasks=hand)
    if not wave:
        emit.result({"feature": view.feature, "lanes": [], "awaiting_merge": view.ids(state.AWAITING)},
                    f"{view.feature}: nothing runnable" + (" in the current stage" if args.stage else "")
                    + " — `dkify tasks` says why")
        return 3
    # #672: every lane starts at HEAD; an untracked marker would leave the lanes outside a dkify project.
    if git(project, "cat-file", "-e", "HEAD:.dk/config.toml", check=False).returncode != 0:
        raise SwarmError(".dk/config.toml is not committed in HEAD; swarm lanes need this project marker. "
                         "Nothing was stashed or created. Commit first: "
                         "git add -- .dk/config.toml && git commit -m 'Commit project marker'")
    # #669: lanes start from HEAD, so an uncommitted row or declared file of the wave would be missing from them
    declared = [_rel(project, state.tasks_path(feature_dir))] + [f for t in wave for f in view.tasks[t].row.files]
    dirty = sorted({p for p in git(project, "diff", "HEAD", "--name-only", "--no-renames", "-z").stdout.split("\0")
                    + git(project, "ls-files", "--others", "--exclude-standard", "-z").stdout.split("\0")
                    if p and any(graph_mod.overlaps(p, d) for d in declared)})
    if dirty:
        raise SwarmError(f"{', '.join(dirty)} has uncommitted changes that wave {', '.join(wave)} needs; its lanes "
                         f"start from HEAD without them. Nothing was stashed or created. Commit first: "
                         f"{shlex.join(['git', 'add', '--', *dirty])} && git commit -m 'Ready the wave'")
    done_runs = [m for m in manifests(project) if m["feature"] == view.feature]
    label = args.wave if args.wave is not None else (int(done_runs[-1].get("wave") or 0) + 1 if done_runs else 1)
    branch = git(project, "branch", "--show-current").stdout.strip()
    if not branch:
        raise SwarmError("HEAD is detached; check out the branch the lanes should merge into")
    run = runlog.new_run_id()
    rdir = runlog.run_dir(project, run)
    base = git(project, "rev-parse", "HEAD").stdout.strip()
    m = {"schema": "dk.swarm-run.v1", "run": run, "feature": view.feature, "wave": label, "base": base,
         "lead_branch": branch, "tasks": wave, "cap": cap, "created": time.time(), "status": "prepared",
         "stash": None, "stash_restored": False, "stage": bool(args.stage)}
    save_manifest(project, m)
    emit.event("swarm.prepare", f"swarm {run}: wave {label}: {', '.join(wave)} (at most {cap} per wave)",
               run=run, feature=view.feature, wave=label, tasks=wave, base=base)
    out: list[dict] = []
    for tid in wave:  # SERIAL: `git worktree add` races on .git metadata
        row = view.tasks[tid].row
        lane = lane_for(row)
        wt = rdir / "worktrees" / tid
        br = f"dkify/wt/{run}-{tid}"
        started = time.time()
        git(project, "worktree", "add", "-q", "-b", br, str(wt), base)
        _lane_config(project, wt, cfg)
        seed_lane(project, m, wt)  # #942: evidence from before the wave travels with the lane, not away from it
        if not commands and (note := _link_node_modules(project, wt)):
            emit.event("swarm.lane_deps", f"  {tid}: {note}", run=run, task=tid)
        brief = rdir / tid / "brief.md"
        _write_text(brief, brief_text(m, feature_dir, row, lane, wt, verify_ms, over))
        board_append(project, run, task=tid, lane=lane, worktree=str(wt), branch=br, brief=str(brief),
                     status="prepared", wave=label, policy_sha256=_lane_policy(wt), created_start=started, created_end=time.time())
        emit.event("swarm.worktree", f"  {tid}: worktree {_rel(project, wt)} on {br}", run=run, task=tid,
                   worktree=str(wt), branch=br)
        out.append({"task": tid, "lane": lane, "agent": f"dk-worker-{lane}", "worktree": str(wt),
                    "brief": str(brief), "branch": br, "status": "ready", "verify_timeout_ms": verify_ms})
    if commands:
        def setup(entry: dict) -> str | None:
            env = {**os.environ, "DKIFY_SWARM_RUN": run, "DKIFY_WAVE": str(label), "DK_TASK_ID": entry["task"],
                   "DK_WORKTREE": entry["worktree"]}
            return run_setup(Path(entry["worktree"]), commands, timeout, env, rdir / entry["task"] / "setup.log")
        # One thread a lane. A signal raises in this thread, whichever thread the kernel gave it to: every lane's
        # setup group ends, and from then on a lane's thread starts no further command (`proc.run` refuses).
        failures = proc.fan_out(setup, out)
        for entry, reason in zip(out, failures):
            if reason is None:
                continue
            log = rdir / entry["task"] / "setup.log"
            bid = _blocker(project, m, feature_dir, entry["task"], entry["lane"], reason, log, cfg)
            entry.update(status="env_failed", blocker=bid, reason=reason, setup_log=_rel(project, log))
            board_append(project, run, task=entry["task"], status="env_failed", outcome="env_failed", blocker=bid,
                         summary=reason, setup_log=_rel(project, log))
            emit.event("swarm.blocker", f"  {entry['task']}: setup failed — {reason}; blocker {bid}, no worker",
                       run=run, task=entry["task"], blocker=bid, log=_rel(project, log))
    ready = [e for e in out if e["status"] == "ready"]
    lines = [f"swarm {run} — wave {label} of {view.feature}: {len(ready)} ready, {len(out) - len(ready)} blocked",
             f"{'TASK':<6} {'LANE':<8} {'AGENT':<18} {'STATUS':<11} WORKTREE / BRIEF"]
    for e in out:
        lines.append(f"{e['task']:<6} {e['lane']:<8} {e['agent']:<18} {e['status']:<11} {e['worktree']}")
        lines.append(f"{'':<46}{e['brief']}" + (f"  ({e['reason']})" if e.get("reason") else ""))
    lines.append(f"next: dispatch {', '.join(e['agent'] + ' → ' + e['task'] for e in ready)} in ONE message; "
                 f"then `dkify swarm merge --run {run}`" if ready else
                 f"next: every lane is blocked; fix the environment, then `dkify swarm abort --run {run}`")
    emit.result({"run": run, "feature": view.feature, "wave": label, "base": base, "cap": cap,
                 "stash": m["stash"], "lanes": out, "merge_timeout_ms": merge_ms, "env": {"DKIFY_SWARM_RUN": run, "DKIFY_WAVE": str(label)}},
                "\n".join(lines))
    return 0 if ready else 1


# ----------------------------------------------------------------------------- mirror, cleanup


def _copy_quiet(src, dst):
    """`shutil.copy2`, except a file that is already there and cannot be replaced (0444) is left as it is."""
    try:
        return shutil.copy2(src, dst)
    except PermissionError:
        if Path(dst).is_file() and Path(src).read_bytes() == Path(dst).read_bytes():
            return dst
        raise


def seed_lane(project: Path, m: dict, wt: Path) -> dict[str, int]:
    """The lead's run records into a fresh lane (#942): a task verified before this wave is evidence the lane's state
    machine must see, and the mirror starts past the seeded lines so none of them come back twice."""
    src, dst = runlog.runs_dir(project), runlog.runs_dir(wt)
    if not src.is_dir() or src == dst:
        return {}
    offsets: dict[str, int] = {}
    cursor = {}
    dst.mkdir(parents=True, exist_ok=True)
    for name in ("tasks.jsonl", "events.jsonl"):
        origin = src / name
        if origin.is_file():
            data = origin.read_bytes()
            end = data.rfind(b"\n") + 1
            (dst / name).write_bytes(data[:end])
            offsets[name] = data.count(b"\n")
            cursor[name] = end
    if offsets:
        runlog.write_json(dst / m["run"] / "seed.json", {"bytes": cursor})
    return offsets


def mirror(project: Path, m: dict, tid: str, wt: Path) -> None:
    """Copy the lane's `.dk/runs/` into the lead's: new attempt/event lines are appended (an
    offset file makes it idempotent), attempt directories are copied."""
    src = wt / ".dk" / "runs"
    if not src.is_dir():
        return
    dst = runlog.runs_dir(project)
    dst.mkdir(parents=True, exist_ok=True)
    marker = dst / m["run"] / tid / "mirror.json"
    offsets = json.loads(marker.read_text()) if marker.is_file() else {}
    if not offsets:  # #942: the lane was seeded from the lead, so the seed's length is where its own lines start
        seed = runlog.runs_dir(wt) / m["run"] / "seed.json"
        offsets = json.loads(seed.read_text()) if seed.is_file() else {}

    def skip_existing(directory, names):
        here = Path(directory)
        target = dst / here.relative_to(src)
        return [name for name in names if name == ".git" or (
            (here / name).is_symlink() and (target / name).is_symlink()
            and os.readlink(here / name) == os.readlink(target / name))]

    for child in src.iterdir():  # never `ops/`: a lane has no connection of its own, the lead's is not replaced
        if child.is_dir() and child.name not in ("current", "ops"):
            try:  # a nested `.git` is a repo of its own; a read-only copy from the last mirror is not an error
                shutil.copytree(child, dst / child.name, dirs_exist_ok=True, ignore=skip_existing,
                                copy_function=_copy_quiet, symlinks=True)  # #847: a link stays a link in the mirror
            except OSError as exc:
                raise SwarmError(f"{tid}: evidence copy failed, retaining worktree: {exc}") from exc
    cursor = offsets.get("bytes", {})
    for name in ("tasks.jsonl", "events.jsonl"):
        path = src / name
        if not path.is_file():
            continue
        with path.open("rb") as reader:
            if name not in cursor:  # migrate legacy line-count markers once
                for _ in range(offsets.get(name, 0)):
                    if not reader.readline().endswith(b"\n"):
                        raise SwarmError(f"{tid}: truncated {name}")
                cursor[name] = reader.tell()
            if reader.seek(0, 2) < cursor[name]:
                raise SwarmError(f"{tid}: truncated {name}")
            reader.seek(cursor[name])
            data = reader.read()
        end = data.rfind(b"\n") + 1
        if end:
            with (dst / name).open("ab") as writer:
                writer.write(data[:end])
                writer.flush()
                os.fsync(writer.fileno())
            cursor[name] += end
    runlog.write_json(marker, {"bytes": cursor})


def remove_worktree(project: Path, m: dict, tid: str, wt: Path) -> tuple[bool, str]:
    """Remove a lane's worktree and say whether it is gone: (ok, why not). A locked or occupied path is
    named, never counted as cleaned (#922)."""
    error = ""
    if wt.is_dir():
        mirror(project, m, tid, wt)
        removed = git(project, "worktree", "remove", "--force", str(wt), check=False)
        if removed.returncode != 0:
            error = (removed.stderr or removed.stdout).strip()
        elif wt.is_dir():  # a removal that reported success but left the path
            error = f"{wt} is still on disk after `git worktree remove`"
    pruned = git(project, "worktree", "prune", check=False)
    if not error and pruned.returncode != 0:
        error = (pruned.stderr or pruned.stdout).strip()
    return (not error, error)


def _ahead(project: Path, base: str, branch: str) -> int | None:
    out = git(project, "rev-list", "--count", f"{base}..{branch}", check=False)
    return int(out.stdout.strip()) if out.returncode == 0 else None


# ----------------------------------------------------------------------------- merge


def _append_merge(project: Path, rel: str) -> bool:
    """A feature memory file both lanes only APPENDED to: base + ours' tail + theirs' tail (#462)."""
    base, ours, theirs = (git(project, "show", f":{n}:{rel}", check=False) for n in (1, 2, 3))
    b = base.stdout if base.returncode == 0 else ""
    if not re.match(r"\.dk/specs/[^/]+/memory/[^/]+\.md$", rel) or ours.returncode or theirs.returncode \
            or not (ours.stdout.startswith(b) and theirs.stdout.startswith(b)):
        return False
    (project / rel).write_text(ours.stdout + theirs.stdout[len(b):], encoding="utf-8")
    emit.event("swarm.memory_merge", f"  merged both lanes' appends to {rel}", path=rel)
    return git(project, "add", "--", rel).returncode == 0


def merge_lane(project: Path, m: dict, tid: str, branch: str, tasks_rel: str, attrib, env: dict
               ) -> tuple[str, str | None, list[str]]:
    """(merged|conflict|merge_failed, merge sha, paths or reason). The target's tasks.md always
    wins: the tick goes in its own commit afterwards."""
    attempt = git(project, "merge", "--no-ff", "--no-commit", branch, check=False, env=env)
    in_merge = git(project, "rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode == 0
    if not in_merge:  # git lists, indented, the uncommitted paths it will not merge over (staged, or in the way)
        said = (attempt.stderr or attempt.stdout).strip() or "git merge made no merge"
        held = [line.strip() for line in said.splitlines() if line[:1] in (" ", "\t") and line.strip()]
        return "merge_failed", None, [f"{', '.join(held)}: uncommitted work in the tree, left alone (git will not "
                                      "merge over it)" if held else said]
    conflicted = [p for p in git(project, "diff", "--name-only", "--diff-filter=U").stdout.splitlines() if p]
    other = [p for p in conflicted if p != tasks_rel and not _append_merge(project, p)]
    base = git(project, "merge-base", "HEAD", "MERGE_HEAD", check=False).stdout.strip()
    moved = git(project, "diff", "--name-status", "-M", base, "MERGE_HEAD", "--", tasks_rel, check=False).stdout
    if any(line.startswith(("R", "D")) for line in moved.splitlines()):  # #390: a rename would land a stray copy
        other.append(f"{tasks_rel} (the lane renamed or deleted it)")
    if other:
        git(project, "merge", "--abort", check=False)
        return "conflict", None, other
    if adopted := _lane_row_text(project, base, tasks_rel, tid):  # #873: the lane expanded its own row
        (project / tasks_rel).write_text(adopted)
        git(project, "add", "--", tasks_rel, check=False)
        emit.event("swarm.row_adopted", f"merge {tid}: {tasks_rel} takes the lane's expanded row",
                   run=m["run"], task=tid)
    else:
        if dropped := _lane_task_edits(project, base, tasks_rel):
            emit.warn(f"{tid}: the lane's edits to {tasks_rel} beyond ticks are not merged (the target's copy wins); "
                      f"re-apply them on the target: {'; '.join(dropped[:3])}{' …' if len(dropped) > 3 else ''}",
                      task=tid, dropped=dropped)
        git(project, "checkout", "HEAD", "--", tasks_rel, check=False)
    message = _message(f"Swarm: merge {tid} (wave {m['wave']})", m["run"], attrib)
    done = git(project, "commit", "-q", "-F", "-", check=False, input=message, env=env)
    if done.returncode != 0:
        git(project, "merge", "--abort", check=False)
        return "merge_failed", None, [done.stderr.strip() or done.stdout.strip()]
    return "merged", git(project, "rev-parse", "HEAD").stdout.strip(), []


def _lane_row_text(project: Path, base: str, tasks_rel: str, tid: str) -> str | None:
    """The lane's `tasks.md` when every row it changed is `tid`'s own — a lead-approved declaration that grew on the
    row (#873). None when it touched anything else: then the target's copy wins, as it always has."""
    def rows(ref: str) -> list[str]:
        text = git(project, "show", f"{ref}:{tasks_rel}", check=False).stdout
        return [re.sub(r"^(\s*- )\[[ xX]\]", r"\1[ ]", line) for line in text.splitlines() if line.strip()]

    before, after = rows(base), rows("MERGE_HEAD")
    changed = [r for r in after if r not in before] + [r for r in before if r not in after]
    if not changed or not all(re.match(rf"\s*- \[[ xX]\] {re.escape(tid)}\b", row) for row in changed):
        return None
    return git(project, "show", f"MERGE_HEAD:{tasks_rel}", check=False).stdout


def _lane_task_edits(project: Path, base: str, tasks_rel: str) -> list[str]:
    """Rows the lane added, removed or reworded in tasks.md since it branched: checkbox state ignored."""
    def rows(ref: str) -> list[str]:
        text = git(project, "show", f"{ref}:{tasks_rel}", check=False).stdout
        return [re.sub(r"^(\s*- )\[[ xX]\]", r"\1[ ]", line) for line in text.splitlines() if line.strip()]

    before, after = rows(base), rows("MERGE_HEAD")
    return [f"+ {r.strip()}" for r in after if r not in before] + [f"- {r.strip()}" for r in before if r not in after]


def lane_gated(project: Path, m: dict) -> bool:
    """A lane of this run ran only `[gates] lane`: its attempt, mirrored into the lead's log, names them."""
    return any(a.get("swarm_run") == m["run"] and a.get("lane_gates") for a in runlog.attempts(project, m["feature"]))


def verification_identity(project: Path, cfg: dict) -> str:
    """Bind a full verdict to the resolved checks and verifier without storing config or commands."""
    import platform

    from dkify import __version__, build_receipt, gates

    stack, checks = gates.configured(project, cfg)
    build = build_receipt()
    if build == {}:
        raise SwarmError("invalid dkify build stamp")
    digest = hashlib.sha256()
    for source in sorted(Path(__file__).parent.glob("*.py")):
        digest.update(source.name.encode())
        digest.update(hashlib.sha256(source.read_bytes()).digest())
    subject = {"build": build, "version": __version__, "code": digest.hexdigest(),
               "platform": [platform.system(), platform.machine(), platform.python_version()],
               "stack": stack, "gates": [gate.as_dict() for gate in checks], "config": cfg}
    return hashlib.sha256(json.dumps(subject, sort_keys=True, default=str).encode()).hexdigest()


def full_gates(project: Path, m: dict, cfg: dict) -> dict:
    """Every configured gate on the merged head (#666), on a clean tree only: uncommitted or untracked work that is not
    the swarm's is never judged with it (825). The verdict is the manifest's `full_gates`: `error` until the gates
    finish, or when they cannot run, `interrupted` on a signal, so nothing short of a pass is green."""
    from dkify import gates

    m["full_gates"] = verdict = {"verdict": "error", "reason": "the full gates did not finish", "failed": None,
                                 "exit": None, "gates": [], "head": git(project, "rev-parse", "HEAD").stdout.strip()}
    save_manifest(project, m)
    context = {"DK_RUN_ID": m["run"], "DK_PRE_SHA": m["base"], "DK_TASK_ID": "", "DK_FEATURE": m["feature"],
               "DK_WORKTREE": str(project)}
    try:
        if _dirty(project):
            raise SwarmError("not run: the tree holds uncommitted or untracked work that is not the swarm's "
                             "(commit or move it)")
        try:
            changed: list[str] | None = gates.working_changes(project, m["base"])
        except gates.GitError:
            changed = None
        verdict["identity"] = verification_identity(project, cfg)
        with gates.task_run(project, cfg, context):
            results = gates.run_all(project, gates.configured(project, cfg)[1], run_id=m["run"], changed=changed,
                                    context=context, cfg=cfg)
        failed = next((r for r in results if not r.passed), None)
        verdict.update(verdict=gates.verdict(results), failed=failed and failed.name, reason=failed and failed.reason,
                       exit=failed and failed.exit, gates=[r.record() for r in results])
        tags_run = gates.tag_gate(project, cfg)  # #939: a tag breach must not ride a merge onto the default branch
        verdict["gates"].append(tags_run)
        if not tags_run["passed"] and verdict["verdict"] == "pass":
            verdict.update(verdict="fail", failed="tags", reason=tags_run["reason"], exit=1)
        from dkify import config

        if verification_identity(project, config.load(project)[0]) != verdict["identity"]:
            raise SwarmError("verification configuration or build changed during the run")
        if _dirty(project) or git(project, "rev-parse", "HEAD").stdout.strip() != verdict["head"]:
            raise SwarmError("the tree or HEAD changed during verification")
    except proc.Signalled:
        verdict["verdict"] = "interrupted"
        raise
    except Exception as exc:  # a dirty tree, a config, git or runner fault is no pass
        verdict.update(verdict="error", reason=str(exc) if isinstance(exc, SwarmError) else f"{type(exc).__name__}: {exc}")
    gates.save_full(project, verdict)  # it also stands for a merge of the default branch (#708)
    emit.event("swarm.full_gates", f"full gates on the merged head: {verdict['verdict']}"
               + (f" — {verdict['reason'] or verdict['failed']}" if verdict["verdict"] != "pass" else ""),
               run=m["run"], **verdict)
    return verdict


def unverified(project: Path, feature: str) -> list[dict]:
    """Runs merged (and ticked) but not green on the full gates: `tasks`, `stage close`, prepare and the dashboard say so."""
    return [m for m in manifests(project) if m.get("status") == "unverified" and m.get("feature") == feature]


def not_verified(m: dict) -> tuple[str | None, int]:
    """(the NOT VERIFIED line or None, the exit code) for an `unverified` run."""
    if m.get("status") != "unverified":
        return None, 0
    got = m.get("full_gates") or {"verdict": "error", "reason": "no full-gates record"}
    return (f"NOT VERIFIED: the full gates on the merged head: {got.get('reason') or got.get('failed') or got['verdict']}; "
            f"fix it on {m['lead_branch']}, commit, then `dkify swarm merge --run {m['run']}` re-runs them (the next "
            "wave waits)", 128 - got["exit"] if got["verdict"] == "interrupted" and got.get("exit") else 1)


def old_stash(m: dict) -> str | None:
    """The restore note for a run an older dkify prepared with a stash it has not restored: named, never applied."""
    st = m.get("stash")
    return (f"an older dkify stashed your work for swarm {m['run']} as '{st['message']}' ({st['sha'][:12]}); nothing "
            f"restores it automatically: `git stash apply {st['sha'][:12]}` once the tree allows it"
            ) if st and not m.get("stash_restored") else None


def push(project: Path, m: dict) -> int:
    """Send the merged wave's head to the remote, once (FR-007).

    One push per wave is the point: a push per worker fills the queue with runs the next push cancels. The guard rails
    are the ones that keep the remote honest — the run's lead branch must be checked out, the tree must be clean (the
    remote receives the committed head the gates judged, never a half-finished edit), and the wave must have merged.
    """
    branch = git(project, "branch", "--show-current").stdout.strip()
    if branch != m["lead_branch"]:
        raise SwarmError(f"swarm {m['run']} pushes {m['lead_branch']}, but {branch or 'a detached HEAD'} is checked out; "
                         f"`git switch {m['lead_branch']}` first")
    if m.get("status") != "merged":
        raise SwarmError(f"swarm {m['run']} is {m.get('status') or 'unknown'}; merge the wave first "
                         "(`dkify swarm merge`), then push it once")
    if _dirty(project):
        raise SwarmError("the tree has uncommitted or untracked changes; a push sends the committed head the gates "
                         "judged: commit or stash them first")
    head = git(project, "rev-parse", "HEAD").stdout.strip()
    from dkify import config

    proof = m.get("full_gates") or {}
    if proof.get("verdict") != "pass" or proof.get("head") != head:
        raise SwarmError("no passing full gates for this head")
    if proof.get("identity") != verification_identity(project, config.load(project)[0]):
        raise SwarmError(f"verification configuration or build changed since the full gates. Run dkify swarm merge --run {m['run']}")
    git(project, "push", "--porcelain", "origin", f"{head}:refs/heads/{branch}")
    git(project, "branch", f"--set-upstream-to=origin/{branch}", branch, check=False)
    m["pushed"] = {"branch": branch, "sha": head, "at": _now()}
    save_manifest(project, m)
    emit.result({"run": m["run"], "branch": branch, "sha": head},
                f"swarm {m['run']}: pushed {branch} at {head[:12]} — one push for the wave")
    return 0


def _gh(project: Path, *argv: str, check: bool = True) -> tuple[int, str, str]:
    code, out, err, _timed_out = proc.run(["gh", *argv], cwd=project, timeout=120)
    text_out, text_err = out.decode(errors="replace"), err.decode(errors="replace")
    if check and code:
        said = (text_err or text_out).strip().splitlines()
        raise SwarmError(f"gh {' '.join(argv[:2])} failed: {said[-1] if said else 'no output'}")
    return code, text_out, text_err


def mark_ready(project: Path, branch: str) -> tuple[str, str]:
    """Mark the branch's PR ready: `already ready` counts as done, a missing `gh` as a skip (FR-008).

    One implementation, two callers: `swarm pr --ready` and `stage close --ready-pr`.
    """
    import shutil

    if not shutil.which("gh"):
        return "skipped", "gh is not on PATH; the PR stays as it is"
    code, out, err = _gh(project, "pr", "ready", branch, check=False)
    said = (out + err).strip()
    if code and "already ready" not in said.lower():
        raise SwarmError(f"gh pr ready failed: {said.splitlines()[-1] if said else 'no output'}")
    return ("already ready" if code else "ready"), said.splitlines()[0] if said else ""


def _wave_body(project: Path, m: dict, branch: str) -> str:
    """The wave's draft body: the stage's own line, then the repository's review template filled from records.

    One renderer for both PR doors (`land` and the wave), so a reviewer sees the same shape whichever opened it.
    """
    from dkify import features, prtemplate

    lead = (f"Draft until the stage closes (FR-008).\n\nSwarm run `{m['run']}`, wave `{m.get('wave')}`, tasks: "
            f"{', '.join(m.get('tasks') or [])}.\n\n")
    try:
        fdir = features.resolve(project, str(m.get("feature") or ""))
        done = git(project, "rev-parse", "HEAD", check=False)
        head = done.stdout.strip() if done.returncode == 0 else ""
        return lead + prtemplate.render(project, fdir, str(m.get("base") or ""), head, 1)
    except (features.FeatureError, prtemplate.TemplateMissing) as exc:
        raise SwarmError(f"the draft PR for {branch} cannot carry the repository's review template: {exc}") from exc


def pr(project: Path, m: dict, *, ready: bool = False) -> int:
    """The wave's PR: created draft, made ready at `stage close` (FR-008).

    Without `gh` the push already stands; this step reports itself skipped rather than failing a merge over a tool the
    wave does not need. A missing review template is a refusal, not a skip: a PR whose body no reviewer can check is
    worse than a wave that stops and says why.
    """
    import shutil

    branch = m["lead_branch"]
    if not shutil.which("gh"):
        emit.result({"run": m["run"], "branch": branch, "status": "skipped", "reason": "gh not available"},
                    f"swarm {m['run']}: the PR step is skipped — gh is not on PATH; the push stands")
        return 0
    if ready:
        status, detail = mark_ready(project, branch)
        if status == "skipped":
            emit.result({"run": m["run"], "branch": branch, "status": "skipped", "reason": detail},
                        f"swarm {m['run']}: the PR step is skipped — {detail}")
            return 0
        m["pr"] = {**m.get("pr", {}), "draft": False}
        save_manifest(project, m)
        emit.result({"run": m["run"], "branch": branch, "draft": False, "detail": detail},
                    f"swarm {m['run']}: the PR for {branch} is ready for review")
        return 0
    code, out, _ = _gh(project, "pr", "view", branch, "--json", "number,url,isDraft", check=False)
    if code == 0:
        try:
            found = json.loads(out)
        except ValueError:
            found = {}
        m["pr"] = {"number": found.get("number"), "url": found.get("url"), "draft": bool(found.get("isDraft"))}
        save_manifest(project, m)
        emit.result({"run": m["run"], "branch": branch, **m["pr"]},
                    f"swarm {m['run']}: {branch} already has PR #{found.get('number')} ({found.get('url')}); nothing to open")
        return 0
    title = f"{m.get('feature') or 'swarm'}: wave {m.get('wave') or '?'}"
    body = _wave_body(project, m, branch)
    code, out, err = _gh(project, "pr", "create", "--draft", "--head", branch, "--title", title, "--body", body,
                         check=False)
    if code:
        said = (err or out).strip().splitlines()
        raise SwarmError(f"gh pr create failed: {said[-1] if said else 'no output'}")
    url = out.strip()
    m["pr"] = {"url": url, "draft": True}
    save_manifest(project, m)
    emit.result({"run": m["run"], "branch": branch, "url": url, "draft": True},
                f"swarm {m['run']}: draft PR for {branch}: {url}")
    return 0


def worker_wave(view, wave: list[str]) -> tuple[list[str], list[str]]:
    """(#940) `[intent:verify]` rows are hand-acceptance: a person or an operator sign-off carries them, so no worker
    lane is created for one. The rows stay in `tasks.md`; they are named back to the lead instead."""
    hand = [t for t in wave if getattr(view.tasks[t].row, "intent", "") == "verify"]
    return [t for t in wave if t not in hand], hand


def run_status(*, retained: list, unmerged: list, needs: bool, verdict: dict | None) -> str:
    """What a merge run's manifest may say (#943): `merged` only when every lane it lists is merged. A lane left
    `merge_failed` — or a run that lists no lane at all — keeps the run not-merged, so a retry can report "nothing to
    do" without reporting a success it did not have."""
    if retained or unmerged:
        return "kept"
    if needs and (verdict or {}).get("verdict") != "pass":
        return "unverified"
    return "merged"


def merge(project: Path, m: dict) -> int:
    from dkify import config, tasks

    branch = git(project, "branch", "--show-current").stdout.strip()
    if branch != m["lead_branch"]:
        raise SwarmError(f"swarm {m['run']} merges into {m['lead_branch']}, but {branch or 'a detached HEAD'} "
                         f"is checked out; `git switch {m['lead_branch']}` first")
    if not m["tasks"]:  # #943: a run that lists no lane has nothing to merge, and never reports a success
        raise SwarmError(f"swarm {m['run']} lists no lanes: nothing to merge. `dkify swarm prepare` a wave, or "
                         f"`dkify swarm abort --run {m['run']}` closes this run")
    proof = m.get("full_gates") or {}
    refresh = (m.get("status") == "merged" and proof.get("head") == git(project, "rev-parse", "HEAD").stdout.strip()
               and proof.get("identity") != verification_identity(project, config.load(project)[0]))
    if m.get("status") == "unverified" or refresh:
        if _dirty(project):
            raise SwarmError("the tree has uncommitted or untracked changes; the full gates judge the committed head: "
                             "commit or stash them first")
        m["status"] = "unverified"  # full_gates persists this hold before executing any command
        verified = full_gates(project, m, config.load(project)[0])
        m["status"] = "merged" if verified["verdict"] == "pass" else "unverified"
        save_manifest(project, m)
        line, code = not_verified(m)
        emit.result({"run": m["run"], "status": m["status"], "lanes": [], "full_gates": verified},
                    line or f"swarm {m['run']}: the full gates pass on the merged head; next: `dkify swarm prepare --next`")
        return code
    if m.get("status") != "prepared":
        emit.result({"run": m["run"], "status": m.get("status"), "lanes": []},
                    f"swarm {m['run']} is already {m.get('status')}; `dkify swarm status --run {m['run']}`")
        return 0
    feature_dir = project / ".dk" / "specs" / m["feature"]
    tasks_md = feature_dir / "tasks.md"
    tasks_rel = _rel(project, tasks_md)
    if git(project, "status", "--porcelain", "--", tasks_rel).stdout.strip():
        raise SwarmError(f"{tasks_rel} has uncommitted changes; dkify ticks it after the merge — commit or revert them")
    state = lanes(project, m)
    pending = [t for t in m["tasks"] if not state[t]["finished"]]
    if pending:
        raise SwarmError(f"{', '.join(pending)} not finished: wait for the worker, or record its end with "
                         f"`dkify swarm report --run {m['run']} --task <T> --outcome abandoned`")
    cfg, _ = config.load(project)
    attrib, env = _attribution(project, cfg)
    rows: list[dict] = []
    ticks: list[str] = []
    # Validate the entire wave before importing any attempt or changing the lead.
    for tid, lane in state.items():
        if lane["verified"] != "done" or lane.get("status") == "merged" or lane.get("reported") not in (None, "done"):
            continue
        wt = Path(lane["worktree"])
        candidate = git(project, "rev-parse", "--verify", f"refs/heads/{lane['branch']}", check=False)
        attempt = lane["attempt"]
        if (candidate.returncode or candidate.stdout.strip() != lane.get("commit")
                or attempt.get("swarm_run") != m["run"] or _lane_dirty(wt, lane)
                or git(wt, "rev-parse", "HEAD").stdout.strip() != lane["commit"]
                or git(project, "merge-base", "--is-ancestor", m["base"], lane["commit"], check=False).returncode):
            raise SwarmError(f"{tid}: stale or missing verified candidate, retaining the lane")
        for gate in attempt.get("gates", []):
            if gate.get("log") and not (wt / gate["log"]).is_file():
                raise SwarmError(f"{tid}: missing gate evidence, retaining the lane")
    for tid in m["tasks"]:  # every lane's attempts reach the lead's log before anything merges
        if state[tid].get("worktree") and Path(state[tid]["worktree"]).is_dir():
            mirror(project, m, tid, Path(state[tid]["worktree"]))
    needs, verified, finished = True, None, False
    retained: list[dict] = []
    try:
        for tid in m["tasks"]:  # SERIAL, in wave order: reproducible
            lane = state[tid]
            wt, br = Path(lane.get("worktree") or ""), lane.get("branch") or f"dkify/wt/{m['run']}-{tid}"
            row = {"task": tid, "lane": lane.get("lane"), "outcome": lane["outcome"], "sha": None, "paths": []}
            rows.append(row)
            if lane.get("status") == "merged":  # a merge cut off after this lane (a SIGKILL): it is in, tick it
                row.update(outcome="merged", sha=lane.get("merge_commit"))
                ticks.append(tid)
                removed, why = remove_worktree(project, m, tid, wt)
                if not removed:
                    branch = lane.get("branch") or f"dkify/wt/{m['run']}-{tid}"
                    retained.append({"task": tid, "path": str(wt), "branch": branch, "error": why})
                    emit.warn(f"{tid}: worktree {wt} could not be removed: {why}", task=tid, path=str(wt))
                continue
            if lane["verified"] != "done" or lane.get("reported") not in (None, "done"):  # a later `blocked` wins (#782)
                row["outcome"] = lane["reported"] if lane.get("reported") not in (None, "done") else \
                    (lane["outcome"] or "unfinished") + ("" if lane["outcome"] != "done" else " (unverified)")
                board_append(project, m["run"], task=tid, status="kept", outcome=lane["outcome"],
                             summary="not merged: its attempt log does not say done, or its worker reported "
                             f"{lane.get('reported')}")
                continue
            ahead = _ahead(project, m["base"], lane["commit"])
            if ahead is None:
                raise SwarmError(f"{tid}: cannot inspect verified candidate")
            if not ahead:
                outcome, sha, found = "merged", None, []
            else:
                outcome, sha, found = merge_lane(project, m, tid, lane["commit"], tasks_rel, attrib, env)
            row.update(outcome=outcome, sha=sha, paths=found)
            if outcome != "merged":
                board_append(project, m["run"], task=tid, status=outcome, paths=found, branch=br)
                emit.event(f"swarm.{outcome}", f"merge {tid}: {outcome} {', '.join(found)} — branch {br} kept; "
                           "never resolved automatically", run=m["run"], task=tid, paths=found, branch=br)
                continue
            ticks.append(tid)
            runlog.record_attempt(project, feature=m["feature"], task=tid, attempt=(lane["attempt"] or {}).get("attempt"),
                                  run_id=m["run"], agent="dkify", lane=lane.get("lane"), outcome="merged",
                                  commit=lane.get("commit"), merge_commit=sha, gates=[], files=[], blockers=[],
                                  wave=m["wave"], swarm_run=m["run"])
            board_append(project, m["run"], task=tid, status="merged", merge_commit=sha)
            emit.event("swarm.merged", f"merge {tid}: " + (f"{sha[:12]}" if sha else "nothing to merge"),
                       run=m["run"], task=tid, commit=sha)
            removed, why = remove_worktree(project, m, tid, wt)
            if not removed:
                retained.append({"task": tid, "path": str(wt), "branch": br, "error": why})
                emit.warn(f"{tid}: worktree {wt} could not be removed: {why}", task=tid, path=str(wt))
            git(project, "branch", "-d", br, check=False)
        finished = True
    finally:
        tick_sha = None
        ticked = [t for t in ticks if tasks.tick(tasks_md, t)]
        if ticked:
            message = _message(f"Swarm: tick {', '.join(ticked)} (wave {m['wave']})", m["run"], attrib)
            git(project, "add", "--", tasks_rel)
            git(project, "commit", "-q", "-F", "-", "--", tasks_rel, input=message, env=env)
            tick_sha = git(project, "rev-parse", "HEAD").stdout.strip()
            emit.event("swarm.tick", f"ticked {', '.join(ticked)} in {tick_sha[:12]}", run=m["run"], tasks=ticked)
        final = lanes(project, m)  # #943: the run's status follows the lanes, not this invocation's row list
        unmerged = sorted(t for t, lane in final.items() if lane.get("status") != "merged")
        if finished and not unmerged:
            m["tick_commit"] = tick_sha or m.get("tick_commit")
            verified = full_gates(project, m, config.load(project)[0])
        m["status"] = run_status(retained=retained, unmerged=unmerged, needs=needs, verdict=verified)
        m["unmerged"] = unmerged
        m["retained_worktrees"] = retained
        m["tick_commit"] = tick_sha
        save_manifest(project, m)
        if note := old_stash(m):
            emit.warn(note)
    kept = [r for r in rows if r["outcome"] != "merged"]
    lines = [f"swarm {m['run']} — wave {m['wave']}: {len(rows) - len(kept)} merged, {len(kept)} not",
             f"{'TASK':<6} {'LANE':<8} {'OUTCOME':<22} SHA"]
    for r in rows:
        lines.append(f"{r['task']:<6} {r['lane'] or '':<8} {r['outcome']:<22} {(r['sha'] or '')[:12]}"
                     + (f"  {', '.join(r['paths'])}" if r["paths"] else ""))
    red, code = not_verified(m)
    lines.append("next: " + ("`dkify swarm prepare --next` for the next wave"
                             if not kept and not red and not m.get("unmerged") else
                             red if not kept else
                             "stop and report the kept lanes; the user re-runs them with /dk-implement or merges by "
                             f"hand, then `dkify swarm abort --run {m['run']}` cleans up"))
    if retained:
        lines.append(f"{len(retained)} worktree(s) could not be removed: "
                     + ", ".join(f"{r['task']} ({r['path']})" for r in retained))
        lines.append(f"free the path(s), then `dkify swarm abort --run {m['run']}` removes them")
    if m.get("unmerged"):
        lines.append(f"{len(m['unmerged'])} lane(s) not merged: {', '.join(m['unmerged'])} — `dkify swarm status --run "
                     f"{m['run']}` has each lane's state; re-run merge once it is fixed, or report the lanes and abort")
    emit.result({"run": m["run"], "wave": m["wave"], "lanes": rows, "tick_commit": tick_sha,
                 "stash_restored": m.get("stash_restored"), "full_gates": verified,
                 "unmerged": m.get("unmerged") or [], "retained_worktrees": retained}, "\n".join(lines))
    return code or (1 if kept or m.get("unmerged") else 0)


# ----------------------------------------------------------------------------- status, abort, report


def status(project: Path, m: dict | None) -> int:
    if m is None:
        emit.result({"run": None, "lanes": [], "next": "dkify swarm prepare"},
                    "no swarm runs yet; next: `dkify swarm prepare`")
        return 0
    state = lanes(project, m)
    out = []
    for tid in m["tasks"]:
        s = state[tid]
        out.append({k: s.get(k) for k in ("task", "lane", "agent", "worktree", "branch", "brief", "status", "outcome",
                                          "reported", "verified", "commit", "summary", "blocker", "log", "finished")}
                   | {"worktree_exists": bool(s.get("worktree")) and Path(s["worktree"]).is_dir()})
    if m.get("status") == "prepared":
        waiting = [o["task"] for o in out if not o["finished"]]
        nxt = (f"waiting on {', '.join(waiting)} (their workers report with `dkify swarm report`)" if waiting
               else f"dkify swarm merge --run {m['run']}")
    else:
        kept = [o["task"] for o in out if o["worktree_exists"]]
        nxt = (f"kept lanes {', '.join(kept)}: re-run with /dk-implement or merge by hand, then "
               f"`dkify swarm abort --run {m['run']}`" if kept else "dkify swarm prepare --next")
        if m.get("status") == "unverified":  # #666: never silently passing
            nxt = not_verified(m)[0] or nxt
    lines = [f"swarm {m['run']} — {m['feature']} wave {m['wave']} ({m.get('status')})",
             f"{'TASK':<6} {'LANE':<8} {'STATUS':<12} {'OUTCOME':<12} {'COMMIT':<12} NOTE"]
    for o in out:
        note = o.get("summary") or o.get("blocker") or o.get("log") or ""
        lines.append(f"{o['task']:<6} {o['lane'] or '':<8} {o['status'] or '':<12} {o['outcome'] or '…':<12} "
                     f"{(o['commit'] or '')[:12]:<12} {note}".rstrip())
    if note := old_stash(m):
        emit.warn(note)
    lines.append(f"next: {nxt}")
    emit.result({"run": m["run"], "feature": m["feature"], "wave": m["wave"], "status": m.get("status"),
                 "stash": m.get("stash"), "stash_restored": m.get("stash_restored"), "lanes": out, "next": nxt},
                "\n".join(lines))
    return 0


def abort(project: Path, m: dict, force: bool) -> int:
    state = lanes(project, m)
    rows = []
    failed = 0
    for tid in m["tasks"]:
        s = state[tid]
        # The manifest names the lane before its worktree exists; the board row comes after. A prepare cut
        # off between the two leaves a worktree only its conventional path finds (DKOSPLAT-102).
        wt = Path(s.get("worktree") or runlog.run_dir(project, m["run"]) / "worktrees" / tid)
        br = s.get("branch") or f"dkify/wt/{m['run']}-{tid}"
        removed, why = remove_worktree(project, m, tid, wt)
        if not removed:
            failed += 1
            rows.append({"task": tid, "branch": br, "removed": False, "error": why})
            emit.warn(f"  {tid}: worktree {wt} could not be removed: {why}",
                      run=m["run"], task=tid, path=str(wt))
            continue
        if s.get("status") == "merged":  # cleanup debt from a merge; the lane's status stays merged (#922)
            git(project, "branch", "-d", br, check=False)
            rows.append({"task": tid, "branch": br, "removed": True, "merged": True})
            emit.event("swarm.abort", f"  {tid}: retained worktree removed (lane stays merged)",
                       run=m["run"], task=tid)
            continue
        ahead = _ahead(project, m["base"], br)
        kept = bool(ahead) and not force
        if ahead is not None and not kept:
            git(project, "branch", "-D", br, check=False)
        rows.append({"task": tid, "branch": br, "kept_branch": kept, "commits": ahead or 0, "removed": True})
        board_append(project, m["run"], task=tid, status="aborted", branch_kept=kept)
        emit.event("swarm.abort", f"  {tid}: worktree removed" + (f"; branch {br} kept ({ahead} commit(s); "
                   "--force deletes it)" if kept else ""), run=m["run"], task=tid, kept_branch=kept)
    if m.get("status") == "prepared":
        m["status"] = "aborted"
    save_manifest(project, m)
    if note := old_stash(m):
        emit.warn(note)
    emit.result({"run": m["run"], "lanes": rows, "stash_restored": m.get("stash_restored")},
                f"swarm {m['run']} aborted: {len(rows) - failed} lane(s) cleaned up"
                + (f"; {failed} worktree(s) could not be removed" if failed else "")
                + (f"; kept {', '.join(r['branch'] for r in rows if r.get('kept_branch'))}"
                   if any(r.get("kept_branch") for r in rows) else ""))
    return 1 if failed else 0


def report(project: Path, args: argparse.Namespace) -> int:
    fields: dict = {}
    if args.from_json:
        try:
            fields = json.loads(args.from_json.strip().splitlines()[-1])
        except (ValueError, IndexError):
            raise SwarmError("--from-json needs the worker's final JSON line") from None
        if not isinstance(fields, dict):
            raise SwarmError("--from-json needs a JSON object")
    task = (args.task or fields.get("task") or "").upper()
    outcome = args.outcome or fields.get("outcome")
    if not task or outcome not in OUTCOMES:
        raise SwarmError(f"a report needs --task and --outcome ({'|'.join(OUTCOMES)})")
    m = pick_run(project, args.run or os.environ.get("DKIFY_SWARM_RUN"))
    if task not in m["tasks"]:
        raise SwarmError(f"{task} is not a lane of swarm {m['run']} ({', '.join(m['tasks'])})")
    null = lambda v: None if v in (None, "", "null") else v  # noqa: E731
    line = board_append(project, m["run"], task=task, status="reported", outcome=outcome, source="worker",
                        commit=null(args.commit or fields.get("commit")),
                        summary=null(args.summary or fields.get("summary")),
                        blocker=null(args.blocker or fields.get("blocker")))
    emit.event("swarm.report", f"{task}: {outcome}" + (f" — {line['summary']}" if line.get("summary") else ""),
               run=m["run"], task=task, outcome=outcome)
    emit.result({"run": m["run"], **line})
    return 0


# ----------------------------------------------------------------------------- CLI


def _handler(action: str):
    def run(args: argparse.Namespace) -> int:
        project = paths.require_project()
        try:
            if action == "report":
                return report(project, args)
            if action == "status":
                runs = manifests(project)
                return status(project, pick_run(project, args.run) if args.run else (runs[-1] if runs else None))
            with _lock(project):
                if action == "prepare":
                    return prepare(project, args)
                m = pick_run(project, args.run, getattr(args, "wave", None))
                if action == "merge":
                    return merge(project, m)
                if action == "push":
                    return push(project, m)
                if action == "pr":
                    return pr(project, m, ready=getattr(args, "pr_ready", False))
                return abort(project, m, args.force)
        except SwarmError as exc:
            emit.event("error", str(exc), log=False)
            return 2
    return run


def register(sub) -> None:
    p = sub.add_parser("swarm", help="coordinated swarm: prepare a wave's worktrees and briefs, record reports, merge")
    ssub = p.add_subparsers(dest="swarm_action", metavar="<action>", required=True)

    def common(q, run_help: str | None = "swarm run id (default: the latest run)") -> None:
        if run_help:
            q.add_argument("--run", help=run_help)
        q.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="emit NDJSON")

    q = ssub.add_parser("prepare", help="create one worktree per task of the next runnable wave from HEAD (one at a "
                                        "time), run worktree_setup, write each worker's brief; your tree is left alone")
    q.add_argument("--feature", help="feature name, number or slug (default: the current branch's feature)")
    which = q.add_mutually_exclusive_group()
    which.add_argument("--wave", type=int, help="number this wave N (the tasks are always the next runnable wave; "
                                                "waves are recomputed after each merge)")
    which.add_argument("--next", action="store_true", help="the next runnable wave (the default)")
    q.add_argument("--max-workers", type=int, metavar="K", help="at most K lanes (can only lower swarm.max_workers)")
    q.add_argument("--stage", action="store_true", help="only tasks of the current stage in stage-status.md")
    q.add_argument("--task", metavar="T012[,T013]",
                   help="exactly these runnable tasks (e.g. one lane at a time, in critical-path order)")
    common(q, None)
    q.set_defaults(fn=_handler("prepare"))

    q = ssub.add_parser("report", help="append a worker's result to the board (its final JSON line, or the flags)")
    common(q, "swarm run id (default: $DKIFY_SWARM_RUN, else the latest run)")
    q.add_argument("--task", help="task id, e.g. T012")
    q.add_argument("--outcome", choices=OUTCOMES, help="the worker's outcome")
    q.add_argument("--commit", help="the lane commit sha the worker reported")
    q.add_argument("--summary", help="one sentence")
    q.add_argument("--blocker", help="why it is blocked")
    q.add_argument("--from-json", metavar="LINE", help="the worker's final JSON line; flags override its fields")
    q.set_defaults(fn=_handler("report"))

    q = ssub.add_parser("pr", help="create the wave's draft PR, or --ready make it ready; without gh the step is skipped")
    common(q)
    q.add_argument("--ready", dest="pr_ready", action="store_true", help="mark the existing PR ready (`stage close` does)")
    q.set_defaults(fn=_handler("pr"))

    q = ssub.add_parser("push", help="push the merged wave's head once (one push per wave, not one per worker)")
    common(q)
    q.set_defaults(fn=_handler("push"))

    q = ssub.add_parser("merge", help="merge done lanes one at a time in wave order, tick them in one commit; a "
                                      "conflict, or uncommitted work in the way, keeps that lane's branch")
    common(q)
    q.add_argument("--wave", help="the latest run with this wave number (instead of --run)")
    q.set_defaults(fn=_handler("merge"))

    q = ssub.add_parser("status", help="the board: every lane, its outcome, logs, and what to do next")
    common(q)
    q.set_defaults(fn=_handler("status"))

    q = ssub.add_parser("abort", help="remove unmerged lanes' worktrees and branches")
    common(q)
    q.add_argument("--force", action="store_true", help="also delete lane branches that hold commits")
    q.set_defaults(fn=_handler("abort"))
