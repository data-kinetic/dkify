# Verification step 7 — the replay harness, dry (T028)

**Run**: 2026-10-09 17:30–17:31 CEST, Philipp's Mac (14 cores, macOS 15.8 arm64, git 2.51.0), dkify = this
branch at `3ea06289` (3.7.2 with the feature merged onto `origin/main` `5f46d03d`), run from the branch's own
`.venv`. Every directory is a fresh scratch directory under `/private/tmp/dk418/` (`<scratch>` below), with its own
`DKIFY_HOME`, `CLAUDE_CONFIG_DIR` and `TMPDIR`: nothing under `~/.dk`, `~/.claude` or `~/.npm` was read or written,
and no real `claude`, `node`, `npm` or Context Mode ran.

**What is real and what is fake.** Real: the CLI (`scripts/context_mode replay`), dkify#607's `dkify.budget` as
shipped on `main` since 3.7.0 (no overlay: X-D is cleared), the 1-minute load average and `time.sleep` (the load wait
below is the machine's own), the clock, `swarm._shell` (one session and process group per run), `git worktree`,
`dkify sync` and `[execution] worktree_setup` in each worktree, the per-run Context Mode wiring, the compaction
recorder hooks, `run_usage` capture and the `dk.run.v3` projection, and Context Mode's server-marker directory
`/tmp`. Fake: `claude` and `node`, and the pinned runtime in the scratch `DKIFY_HOME` — the **same** fakes the unit
tests use, imported from `tests/unit/test_context_mode_replay.py` (`FAKE_CLAUDE` writes an attempt through
`dkify.runlog`, a structure-only transcript, recorder events through the run's own hook commands, an exited server's
markers for the `on` arm, and always leaves a `sleep 60` child in its process group).

**The two-task list**: a scratch dkify 3.7 repository (`.dk/config.toml`, `[execution] worktree_setup`, feature
`001-x` with T001 `[model:premium]` and T002 unmarked), both tasks at the base commit, in a `dk.pilot.replay-tasks.v1`
file. T001's agent goes through one bailed and one completed forced compaction. **T002's `on` agent is killed with
`SIGKILL` one second after it starts** (it would otherwise hang for 600 s).

## 1. The dry run — four rows, the kill, nothing left

```
exit 0 after 63.8 s
--- stdout
not connected to DK-OS: the records stay in --out
001-x/T001 off: the 1-minute load 7.22 is over the gate CPU budget of 7; waiting
001-x/T001 off (order 0): started at load 6.39 on opus
001-x/T001 off: done, input 7465, 1 compaction(s), 0.398s
001-x/T001 off: cleaned up
001-x/T001 on (order 1): started at load 6.39 on opus
001-x/T001 on: done, input 7465, 1 compaction(s), 0.183s
001-x/T001 on: cleaned up
001-x/T002 on (order 0): started at load 6.39 on sonnet
001-x/T002 on: no-attempt, input None, None compaction(s), 1.087s
001-x/T002 on: cleaned up
001-x/T002 off: the 1-minute load 7.00 is over the gate CPU budget of 7; waiting
001-x/T002 off (order 1): started at load 6.54 on sonnet
001-x/T002 off: done, input 7465, 0 compaction(s), 0.068s
001-x/T002 off: cleaned up
replay: 4 row(s), 0 unrunnable case(s), stopped: cases-reached
  001-x/T001 off (order 0): done; input 7465, envelope input 7895, peak context 3105, compactions 1, bailed 1, wall 0.398s, load at start 6.39
  001-x/T001 on (order 1): done; input 7465, envelope input 7895, peak context 3105, compactions 1, bailed 1, wall 0.183s, load at start 6.39
  001-x/T002 on (order 0): no-attempt; input unknown, envelope input unknown, peak context unknown, compactions unknown, bailed 0, wall 1.087s, load at start 6.39
  001-x/T002 off (order 1): done; input 7465, envelope input 7895, peak context 3105, compactions 0, bailed 0, wall 0.068s, load at start 6.54
removed 4 worktree(s), 4 state dir(s), 4 process group(s); left over: none
wrote <scratch>/out/matrix.json and <scratch>/out/records.ndjson (3 record(s))
These metrics are reported independently. No overall score is calculated.
--- stderr

--- killed T002/on agent pid 72482 (group 72482) with SIGKILL at 17:30:21
```

`matrix.json` (rows trimmed to the fields the brief asks for; the full row also carries `tokens`,
`envelope_input_total`, `peak_context`, `list_cost_usd`):

```
--- matrix.json
{
 "schema": "dk.context-mode-replay.v1",
 "claude_version": "2.1.291",
 "stop_reason": "cases-reached",
 "compact_window": 100000,
 "compact_pct": 38,
 "unrunnable": [],
 "removed": {
  "worktrees": 4,
  "state_dirs": 4,
  "process_groups": 4
 },
 "leftovers": [],
 "note": "These metrics are reported independently. No overall score is calculated."
}
{"case_id": "001-x/T001", "arm": "off", "order": 0, "outcome": "done", "gates_passed": true, "input_total": 7465, "compactions": 1, "bailed_attempts": 1, "rereads_after": [1], "extensions": [], "load_at_start": 6.39, "wall_s": 0.398}
{"case_id": "001-x/T001", "arm": "on", "order": 1, "outcome": "done", "gates_passed": true, "input_total": 7465, "compactions": 1, "bailed_attempts": 1, "rereads_after": [1], "extensions": [{"name": "context-mode", "version": "1.0.169", "patch_sha": null}], "load_at_start": 6.39, "wall_s": 0.183}
{"case_id": "001-x/T002", "arm": "on", "order": 0, "outcome": "no-attempt", "gates_passed": false, "input_total": null, "compactions": null, "bailed_attempts": 0, "rereads_after": null, "extensions": null, "load_at_start": 6.39, "wall_s": 1.087}
{"case_id": "001-x/T002", "arm": "off", "order": 1, "outcome": "done", "gates_passed": true, "input_total": 7465, "compactions": 0, "bailed_attempts": 0, "rereads_after": [], "extensions": [], "load_at_start": 6.54, "wall_s": 0.068}
--- records.ndjson: 3 dk.run.v3 line(s), 3 valid
```

The harness's own leftover check is empty (`"leftovers": []`, `removed` 4/4/4). Then an **independent** check, not
the harness's code, after it exited:

```
--- independent leftover check (not the harness's)
git worktree list: ['<scratch>/repo']
replay root entries: []
agent process groups [72397, 72444, 72482, 73359]: alive []
agent pids and their children [72397, 72403, 72444, 72445, 72482, 72484, 73359, 73360]: alive []
fake servers [72452]: /tmp markers left []
processes naming the scratch dir: []
DKIFY_HOME beyond the fake runtime: []
```

- **Four rows**, arms alternating per case (T001 `off, on`; T002 `on, off`), each on its lane's model from the
  scratch config (T001 `premium` → opus, T002 `mid` → sonnet), both arms of a case on the same model.
- **The load wait is the machine's own**: twice the 1-minute load (7.22, then 7.00) was over the gate CPU budget of
  7 (`budget.size`: half of 14 cores), the harness said so once and waited; every run started below it
  (`load_at_start` 6.39 / 6.54).
- **The `kill -9`**: the killed run is a `no-attempt` row with every metric `null` (never 0), `gates_passed: false`.
  Its process group still held the fake's `sleep 60` child; the harness killed the group and proved it gone before
  the next run (`process groups … alive []`). The next case waited for that cleanup, then ran normally.
- **Cohort**: only the `on` row of T001 carries the `context-mode 1.0.169` extension (from the transcript's tool
  announcement); `off` rows carry `[]`. The killed `on` run has `extensions: null` (unknown, never "none").
- **Records**: three `dk.run.v3` lines, one per attempt, all valid against `schemas/dk.run.v3.json`; the killed run
  has no attempt, so no record.

## 2. The planted violation — skip worktree removal

The same dry run with `replay._remove_worktree` replaced by a no-op (`--plant-skip-worktree-removal`):

```
exit 1 after 0.9 s
--- stdout
not connected to DK-OS: the records stay in --out
001-x/T001 off (order 0): started at load 6.26 on opus
001-x/T001 off: done, input 7465, 1 compaction(s), 0.288s
001-x/T001 off: cleaned up; left over: worktree
replay: 1 row(s), 0 unrunnable case(s), stopped: leftover
  001-x/T001 off (order 0): done; input 7465, envelope input 7895, peak context 3105, compactions 1, bailed 1, wall 0.288s, load at start 6.26
removed 0 worktree(s), 1 state dir(s), 1 process group(s); left over: 001-x/T001 off worktree
wrote <scratch>/out/matrix.json and <scratch>/out/records.ndjson (1 record(s))
These metrics are reported independently. No overall score is calculated.
--- stderr
warning: 001-x/T001 off: could not remove the worktree (<scratch>/replay root/001-x-T001-off); remove it, then run the replay again
--- matrix.json
{
 "schema": "dk.context-mode-replay.v1",
 "claude_version": "2.1.291",
 "stop_reason": "leftover",
 "compact_window": 100000,
 "compact_pct": 38,
 "unrunnable": [],
 "removed": {
  "worktrees": 0,
  "state_dirs": 1,
  "process_groups": 1
 },
 "leftovers": [
  {
   "case_id": "001-x/T001",
   "arm": "off",
   "kind": "worktree"
  }
 ],
 "note": "These metrics are reported independently. No overall score is calculated."
}
{"case_id": "001-x/T001", "arm": "off", "order": 0, "outcome": "done", "gates_passed": true, "input_total": 7465, "compactions": 1, "bailed_attempts": 1, "rereads_after": [1], "extensions": [], "load_at_start": 6.26, "wall_s": 0.288}
--- records.ndjson: 1 dk.run.v3 line(s), 1 valid
```

```
--- independent leftover check (not the harness's)
git worktree list: ['<scratch>/repo', '<scratch>/replay root/001-x-T001-off']
replay root entries: ['001-x-T001-off']
agent process groups [73724]: alive []
agent pids and their children [73724, 73725]: alive []
fake servers []: /tmp markers left []
processes naming the scratch dir: []
DKIFY_HOME beyond the fake runtime: []
after removing the planted worktree by hand: 1 worktree(s)
```

The leftover check fails as it must: exit 1, `stop_reason: "leftover"`, the worktree named in `leftovers` and on
stderr, and **the next run never started** (one row, one agent in the log). Removing the worktree by hand leaves the
scratch repository clean. The unit tests plant the other two kinds (state directory, process group):
`test_a_planted_leftover_fails_the_check_and_stops_the_replay[worktree|state_dir|process_group]`.

## 3. Found on the way

The task gate's first run of T027 failed `test_a_planted_leftover_fails_the_check_and_stops_the_replay[process_group]`
with `PermissionError` from `os.killpg(pgid, 0)`: macOS answers EPERM for a group whose last member is a zombie
waiting to be reaped (Linux succeeds), and the test helper took that as an error rather than "not gone yet". The
harness's own `_group_alive` already reads EPERM as alive. Fixed in the test helper with a deterministic regression
test (`fb27e2f6`).

The killed run's progress line above reads `input None, None compaction(s)` while the summary says `unknown`
for the same values: the line printed Python's `None`. Fixed after this run (`ae9009de`): both lines share one
formatter, and the wall-limit test reads the line.

## Reproduce

`<dkify checkout>/.venv/bin/python drive.py <dkify checkout> <fresh dir> [--plant-skip-worktree-removal]`, with the
driver below (it lived outside the repository, in a scratch directory; it imports the fakes from the unit tests).

<details><summary>drive.py</summary>

```python
"""T028 dry run of `scripts/context_mode replay` (feature 004-context-mode-36, brief Verification 7).

usage: <dkify checkout>/.venv/bin/python drive.py <dkify checkout> <fresh scratch dir> [--plant-skip-worktree-removal]

Builds a scratch dkify 3.7 repository with a two-task list, the unit tests' own fake `claude` and `node` (imported
from tests/unit/test_context_mode_replay.py, so the dry run uses exactly the fakes the tests use) and a fake pinned
Context Mode runtime in a scratch DKIFY_HOME. Runs the REAL CLI (real dkify.budget from main, real load average and
sleep, real clock, real `swarm._shell`, real `git worktree`, real `dkify sync`, the real /tmp marker directory).
A watcher SIGKILLs T002's `on` agent once it is running. Afterwards it checks, independently of the harness, that
no worktree, state directory, /tmp marker or process of the replay is left. With the plant, `_remove_worktree` is
patched out and the leftover check must stop the replay.
"""

import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

WT, D = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
PLANT = sys.argv[3:] == ["--plant-skip-worktree-removal"]
D.mkdir(parents=True)
D = D.resolve()
os.environ["DKIFY_HOME"] = str(D / "dkhome")
sys.path[:0] = [str(WT / "scripts"), str(WT / "tests" / "unit")]
import test_context_mode_replay as T  # noqa: E402  (FAKE_CLAUDE, FAKE_NODE, TASKS_MD, CONFIG, helpers)
from context_mode import replay  # noqa: E402

bindir = D / "bin"
node = T._script(bindir / "node", T.FAKE_NODE)
T._script(bindir / "claude", T.FAKE_CLAUDE)
T._install_runtime(node)
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
           "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
os.environ.update(GIT_ENV)
repo = D / "repo"
(repo / ".dk" / "specs" / T.SPEC).mkdir(parents=True)
T._git(D, "init", "-q", "-b", "main", str(repo))
(repo / ".dk" / "config.toml").write_text(T.CONFIG)
(repo / ".dk" / "specs" / T.SPEC / "tasks.md").write_text(T.TASKS_MD)
T._git(repo, "add", "-A")
T._git(repo, "commit", "-q", "-m", "base")
base = T._git(repo, "rev-parse", "HEAD")
tasks = T._tasks_file(D / "replay-tasks.json", [("T001", base), ("T002", base)])
log, root, out = D / "claude-log.jsonl", D / "replay root", D / "out"
(D / "tmp").mkdir()
env = {"PATH": f"{bindir}{os.pathsep}/usr/bin{os.pathsep}/bin", "HOME": os.environ["HOME"], "TMPDIR": str(D / "tmp"),
       "DKIFY_HOME": str(D / "dkhome"), "CLAUDE_CONFIG_DIR": str(D / "claudecfg"),
       "FAKE_PROJECTS": str(D / "claudecfg" / "projects"), "FAKE_LOG": str(log), "FAKE_MARKERS": "/tmp",
       "FAKE_ENV_KEYS": json.dumps(T.ENV_KEYS),
       "FAKE_PLAN": json.dumps({"compact": ["T001"], "hang": [] if PLANT else ["T002/on"]}), **GIT_ENV}
cli = [sys.executable, "-c",
       "import sys; sys.path.insert(0, sys.argv[1]); from context_mode import __main__ as cli, replay\n"
       + ("replay._remove_worktree = lambda repo, wt: None  # the plant\n" if PLANT else "")
       + "sys.exit(cli.main(sys.argv[2:]))",
       str(WT / "scripts"), "replay", "--tasks", str(tasks), "--repo", str(repo), "--root", str(root), "--out", str(out),
       "--wall-s", "300"]
killed: dict = {}


def entries() -> list[dict]:
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def watch() -> None:  # SIGKILL T002's `on` agent once its fake has recorded itself (it then hangs for 600 s)
    while not killed and proc.poll() is None:
        for e in entries():
            if e["task"] == "T002" and e["arm"] == "on":
                time.sleep(1.0)  # mid-flight
                os.kill(e["pid"], signal.SIGKILL)
                killed.update(pid=e["pid"], pgid=e["pgid"], children=e["children"], at=time.strftime("%H:%M:%S"))
                return
        time.sleep(0.2)


print(f"$ {' '.join(cli[3:4])} replay --tasks <scratch>/replay-tasks.json --repo <scratch>/repo "
      f"--root '<scratch>/replay root' --out <scratch>/out --wall-s 300" + ("   # _remove_worktree planted out" if PLANT else ""))
began = time.time()
proc = subprocess.Popen(cli, cwd=D, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
watcher = threading.Thread(target=watch, daemon=True)
watcher.start()
stdout, stderr = proc.communicate(timeout=3600)
print(f"exit {proc.returncode} after {time.time() - began:.1f} s")
print("--- stdout"); print(stdout.replace(str(D), "<scratch>").rstrip())
print("--- stderr"); print(stderr.replace(str(D), "<scratch>").rstrip())
if killed:
    print(f"--- killed T002/on agent pid {killed['pid']} (group {killed['pgid']}) with SIGKILL at {killed['at']}")

matrix = json.loads((out / "matrix.json").read_text())
print("--- matrix.json")
print(json.dumps({k: matrix[k] for k in ("schema", "claude_version", "stop_reason", "compact_window", "compact_pct",
                                         "unrunnable", "removed", "leftovers", "note")}, indent=1))
for r in matrix["rows"]:
    print(json.dumps({k: r[k] for k in ("case_id", "arm", "order", "outcome", "gates_passed", "input_total",
                                        "compactions", "bailed_attempts", "rereads_after", "extensions",
                                        "load_at_start", "wall_s")}))
records = [json.loads(line) for line in (out / "records.ndjson").read_text().splitlines()]
from run_usage import schema_check  # noqa: E402
schema = schema_check.load_run_v3()
print(f"--- records.ndjson: {len(records)} dk.run.v3 line(s), "
      f"{sum(schema_check.first_problem(r, schema) is None for r in records)} valid")

print("--- independent leftover check (not the harness's)")
listed = [line[len("worktree "):] for line in T._git(repo, "worktree", "list", "--porcelain").splitlines()
          if line.startswith("worktree ")]
print(f"git worktree list: {[p.replace(str(D), '<scratch>') for p in listed]}")
print(f"replay root entries: {sorted(os.listdir(root)) if root.exists() else 'absent'}")
pgids = sorted({e['pgid'] for e in entries()})
alive_groups = [g for g in pgids if not T._group_gone(g, tries=40)]
pids = sorted({p for e in entries() for p in (e["pid"], *e["children"])})
alive_pids = [p for p in pids if not T._pid_gone(p, tries=40)]
print(f"agent process groups {pgids}: alive {alive_groups}")
print(f"agent pids and their children {pids}: alive {alive_pids}")
servers = sorted({e["server_pid"] for e in entries() if e.get("server_pid")})
markers = [f"/tmp/context-mode-mcp-ready-{s}" for s in servers if os.path.exists(f"/tmp/context-mode-mcp-ready-{s}")]
print(f"fake servers {servers}: /tmp markers left {markers}")
ps = subprocess.run(["ps", "-A", "-o", "pid=,pgid=,command="], capture_output=True, text=True).stdout
mine = [line.strip().replace(str(D), "<scratch>") for line in ps.splitlines() if str(D) in line and "drive.py" not in line]
print(f"processes naming the scratch dir: {mine}")
state = sorted(str(p.relative_to(D)) for p in (D / "dkhome").rglob("*") if "runtimes" not in p.parts)
print(f"DKIFY_HOME beyond the fake runtime: {state}")
if PLANT:  # remove the planted leftover by hand, as the harness's message says
    for p in listed[1:]:
        T._git(repo, "worktree", "remove", "--force", p)
    print(f"after removing the planted worktree by hand: {len(T._git(repo, 'worktree', 'list').splitlines())} worktree(s)")
```

</details>
