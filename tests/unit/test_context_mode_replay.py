"""The replay (004-context-mode-36): its compaction recorder (T025) and the serial harness (T026).

The recorder is exercised the way Claude Code runs it: the fragment's command through `sh -c`, the hook
payload on stdin, from a cwd that is not this repo. The payloads and expected lines are 3.0's own.

The harness runs against a scratch dkify 3.6 repository in tmp_path with a fake `claude` (and a fake `node`
for the runtime check) on PATH, a fake `dkify.budget`, an injected load function and sleep, and DKIFY_HOME and
CLAUDE_CONFIG_DIR in tmp_path. Nothing starts the real claude, node, npm or Context Mode, opens a socket or
touches ~/.claude, ~/.npm or ~/.dk; every process a test starts is proved gone when it ends.
"""

import ast
import json
import shlex
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from context_mode import replay, wiring  # noqa: E402
from context_mode.replay import HOOK_SCRIPT, read_events, recorder_command, settings_fragment  # noqa: E402

import dkify  # noqa: E402

LINE = ".".join(dkify.__version__.split(".")[:2])  # the running dkify's major.minor, as the launcher exports it

SESSION = "0b1c2d3e-4f50-6172-8394-a5b6c7d8e9f0"
CONTENT = "SECRET-CUSTOM-INSTRUCTIONS-do-not-persist"
TRANSCRIPT = f"/Users/dev/My Projects/work tree/.claude/projects/-wt/{SESSION}.jsonl"
FIXTURE = REPO / "tests" / "fixtures" / "context-mode" / "hooks-structure.json"
NODE = "/opt/my node/bin/node"
HOOK_CMD = '"$HOME/.dk/bin/dkify"'


def _run_hook(events_path: Path, stdin: bytes, cwd: Path) -> subprocess.CompletedProcess:
    command = settings_fragment(events_path)["hooks"]["PreCompact"][0]["hooks"][0]["command"]
    return subprocess.run(["/bin/sh", "-c", command], input=stdin, cwd=cwd,
                          capture_output=True, timeout=30)


def _lines(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()]


@pytest.fixture
def run_dir(tmp_path: Path) -> Path:
    """A run dir whose path has spaces, as a checkout under `My Projects` does."""
    path = tmp_path / "My Projects" / "work tree" / ".dk" / "runs" / "run 1"
    path.mkdir(parents=True)
    return path


# -- the fragment ---------------------------------------------------------------------------


def test_fragment_hooks_pre_post_compact_and_session_start_compact(run_dir):
    hooks = settings_fragment(run_dir / "compaction-events.jsonl")["hooks"]

    assert set(hooks) == {"PreCompact", "PostCompact", "SessionStart"}
    assert [entry["matcher"] for entry in hooks["PreCompact"]] == [""]
    assert [entry["matcher"] for entry in hooks["PostCompact"]] == [""]
    # SessionStart also fires on startup/resume/clear; only `compact` is a completion.
    assert [entry["matcher"] for entry in hooks["SessionStart"]] == ["compact"]
    commands = {h["command"] for entries in hooks.values() for e in entries for h in e["hooks"]}
    assert commands == {recorder_command(run_dir / "compaction-events.jsonl")}
    assert all(h["type"] == "command" for entries in hooks.values()
               for e in entries for h in e["hooks"])


def test_fragment_is_json_and_fresh_per_call(run_dir):
    events = run_dir / "compaction-events.jsonl"
    first, second = settings_fragment(events), settings_fragment(str(events))

    assert json.loads(json.dumps(first)) == first == second
    first["hooks"]["PreCompact"].append({"matcher": "x", "hooks": []})
    assert len(settings_fragment(events)["hooks"]["PreCompact"]) == 1


def test_command_quotes_the_interpreter_script_and_path(run_dir):
    events = run_dir / "compaction-events.jsonl"
    argv = shlex.split(recorder_command(events))

    assert argv == [sys.executable, "-I", "-c", HOOK_SCRIPT, str(events)]


# -- the recorder ---------------------------------------------------------------------------


@pytest.mark.parametrize("payload, kept", [
    ({"hook_event_name": "PreCompact", "trigger": "auto"}, {"trigger": "auto"}),
    ({"hook_event_name": "PostCompact", "trigger": "manual"}, {"trigger": "manual"}),
    ({"hook_event_name": "SessionStart", "source": "compact"}, {"source": "compact"}),
])
def test_recorder_keeps_only_the_contract_fields(run_dir, tmp_path, payload, kept):
    events = run_dir / "compaction-events.jsonl"
    full = {**payload, "session_id": SESSION, "transcript_path": TRANSCRIPT,
            "custom_instructions": CONTENT, "cwd": f"/{CONTENT}", "summary": CONTENT}

    done = _run_hook(events, json.dumps(full).encode(), cwd=tmp_path)

    assert (done.returncode, done.stdout, done.stderr) == (0, b"", b"")
    [line] = _lines(events)
    at = line.pop("at")
    assert line == {"hook_event_name": payload["hook_event_name"], **kept,
                    "session_id": SESSION, "transcript_path": TRANSCRIPT}
    assert datetime.fromisoformat(at).utcoffset() is not None
    assert CONTENT not in events.read_text()  # [PRIVY] dropped at the source


def test_recorder_appends_one_line_per_event(run_dir, tmp_path):
    events = run_dir / "compaction-events.jsonl"
    for name, key, value in (("PreCompact", "trigger", "auto"),
                             ("PostCompact", "trigger", "auto"),
                             ("SessionStart", "source", "compact")):
        _run_hook(events, json.dumps({"hook_event_name": name, key: value}).encode(), tmp_path)

    assert [line["hook_event_name"] for line in _lines(events)] == [
        "PreCompact", "PostCompact", "SessionStart"]


def test_recorder_writes_values_as_received_for_the_reader_to_validate(run_dir, tmp_path):
    events = run_dir / "compaction-events.jsonl"
    payload = {"hook_event_name": "PreCompact", "trigger": True, "transcript_path": 7}

    _run_hook(events, json.dumps(payload).encode(), tmp_path)

    [line] = _lines(events)
    assert (line["trigger"], line["transcript_path"]) == (True, 7)


@pytest.mark.parametrize("stdin", [
    b"", b"not json", b'{"hook_event_name": "PreCompact", "trig', b"\xff\xfe\x00garbage",
    b'["not", "an", "object"]', b"null", b"42",
])
def test_recorder_exits_zero_silently_on_garbage_stdin(run_dir, tmp_path, stdin):
    events = run_dir / "compaction-events.jsonl"

    done = _run_hook(events, stdin, cwd=tmp_path)

    assert (done.returncode, done.stdout, done.stderr) == (0, b"", b"")
    assert not events.exists()


def test_recorder_exits_zero_when_the_events_file_cannot_be_written(tmp_path):
    events = tmp_path / "gone" / "compaction-events.jsonl"  # parent does not exist

    done = _run_hook(events, b'{"hook_event_name": "PreCompact", "trigger": "auto"}', tmp_path)

    assert (done.returncode, done.stdout, done.stderr) == (0, b"", b"")
    assert not events.exists()


def test_recorder_never_imports_from_the_target_repo_cwd(run_dir, tmp_path):
    """A `json.py` in the target checkout must not shadow the stdlib: `-I`."""
    repo = tmp_path / "target repo"
    repo.mkdir()
    (repo / "json.py").write_text("raise SystemExit(7)\n")
    events = run_dir / "compaction-events.jsonl"

    done = _run_hook(events, b'{"hook_event_name": "PreCompact", "trigger": "auto"}', repo)

    assert done.returncode == 0
    assert [line["trigger"] for line in _lines(events)] == ["auto"]


def test_recorder_is_stdlib_only():
    """FR-009: the hook may run under an interpreter where dkify is not importable."""
    imported = set()
    for node in ast.walk(ast.parse(HOOK_SCRIPT)):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module.split(".")[0])

    assert imported <= set(sys.stdlib_module_names)
    assert "dkify" not in imported


# -- read_events -----------------------------------------------------------------------------


def _write(path: Path, *lines) -> Path:
    path.write_text("".join((x if isinstance(x, str) else json.dumps(x)) + "\n" for x in lines))
    return path


def test_read_events_counts_attempts_completed_and_bailed(tmp_path):
    path = _write(
        tmp_path / "e.jsonl",
        {"hook_event_name": "PreCompact", "trigger": "auto"},
        {"hook_event_name": "PostCompact", "trigger": "auto"},
        {"hook_event_name": "SessionStart", "source": "compact"},
        {"hook_event_name": "SessionStart", "source": "startup"},
        {"hook_event_name": "PreCompact", "trigger": "auto"},
    )
    assert read_events(path) == {"attempts": 2, "completed": 1, "bailed": 1}


def test_read_events_drops_malformed_and_torn_lines(tmp_path):
    path = _write(
        tmp_path / "e.jsonl",
        {"hook_event_name": "PreCompact"}, "not json", '{"hook_event_name": "PreCompact", "tri',
        "[1, 2]", "null", "42", {"hook_event_name": "SessionStart", "source": "compact"},
    )
    assert read_events(path) == {"attempts": 1, "completed": 1, "bailed": 0}


def test_read_events_never_negative_and_tolerates_a_missing_file(tmp_path):
    path = _write(tmp_path / "e.jsonl", {"hook_event_name": "SessionStart", "source": "compact"})
    assert read_events(path) == {"attempts": 0, "completed": 1, "bailed": 0}
    assert read_events(tmp_path / "none.jsonl") == {"attempts": 0, "completed": 0, "bailed": 0}


def test_read_events_reads_what_the_recorder_wrote(run_dir, tmp_path):
    events = replay.events_path(run_dir)
    for name, key, value in (("PreCompact", "trigger", "auto"), ("SessionStart", "source", "compact"),
                             ("PreCompact", "trigger", "auto")):
        _run_hook(events, json.dumps({"hook_event_name": name, key: value}).encode(), tmp_path)
    assert read_events(events) == {"attempts": 2, "completed": 1, "bailed": 1}


# -- merging into the per-run settings -------------------------------------------------------


def _hooks_structure() -> dict:
    hooks: dict[str, list] = {}
    for r in json.loads(FIXTURE.read_text())["hooks"]:
        group = {"hooks": [{"type": "command", "command": f'node "${{CLAUDE_PLUGIN_ROOT}}/hooks/{r["script"]}.mjs"'}]}
        if r["matcher"]:
            group["matcher"] = r["matcher"]
        hooks.setdefault(r["event"], []).append(group)
    return {"hooks": hooks}


def _commands(hooks: dict) -> list[tuple[str, str]]:
    return [(event, h["command"]) for event, groups in hooks.items() for g in groups for h in g["hooks"]]


@pytest.mark.parametrize("arm", ["off", "on"])
def test_fragment_merges_into_wiring_settings_without_losing_context_mode_hooks(tmp_path, arm):
    runtime = tmp_path / "dk home" / "runtimes" / "context-mode-1.0.169-127"
    state = wiring.state_dir(tmp_path / "my project", "abc-123")
    fragment = settings_fragment(replay.events_path(tmp_path / "run 1"))["hooks"]

    bare = wiring.settings(arm, state=state, node=NODE, runtime=runtime, hooks_json=_hooks_structure(),
                           hook_command=HOOK_CMD)
    merged = wiring.settings(arm, state=state, node=NODE, runtime=runtime, hooks_json=_hooks_structure(),
                             hook_command=HOOK_CMD, extra_hooks=fragment)

    before = _commands(bare.get("hooks", {}))
    after = _commands(merged["hooks"])
    for item in before:
        assert item in after
    recorded = [c for c in after if c not in before]
    assert sorted(recorded) == sorted(_commands(fragment))
    assert {e for e, _ in recorded} == {"PreCompact", "PostCompact", "SessionStart"}
    assert merged.get("permissions") == bare.get("permissions")
    assert arm == "off" or len(before) > 0


# =============================================================================== the harness (T026)

import argparse  # noqa: E402
import contextlib  # noqa: E402
import io  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import signal  # noqa: E402
import time  # noqa: E402
import types  # noqa: E402
import uuid  # noqa: E402

from context_mode import __main__ as cli  # noqa: E402
from context_mode import runtime as rt  # noqa: E402
from dkify import emit, swarm  # noqa: E402
from dkify import usage as schema_check  # noqa: E402

CANARY = "CANARY-7f3a9e"
SPEC = "001-x"
ABI = "999"
FACTS = {"node_version": "v99.0.0", "abi": ABI, "platform": "test-x"}
BUDGET = 4
VERSION = "2.1.291"
ENV_KEYS = ("CLAUDE_CONFIG_DIR", "NODE_USE_ENV_PROXY", "HTTPS_PROXY", "CONTEXT_MODE_MCP_SENTINEL_DIR",
            "CONTEXT_MODE_DIR", "CTX_FETCH_STRICT", "DKIFY_VERSION", "DKIFY_SWARM_RUN", "DKIFY_WAVE",
            "CLAUDE_CODE_AUTO_COMPACT_WINDOW", "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE", "CLAUDE_CODE_DISABLE_AUTO_MEMORY")

FAKE_NODE = f"""#!{sys.executable}
import json, sys
if "-p" in sys.argv[1:2]:
    print(json.dumps({FACTS!r}))
    sys.exit(0)
sys.exit(9)
"""

# The fake `claude`: reads its argv like the real one, writes what a /dk-implement run leaves behind (an attempt
# line through dkify.runlog, a structure-only transcript, recorder events through the per-run settings' own
# hook commands, a server marker for the `on` arm) and prints a JSON envelope. It always leaves a background
# child in its process group, which the harness must kill. FAKE_PLAN: {"compact": [task], "fail": ["T/arm"],
# "hang": ["T/arm"]}.
FAKE_CLAUDE = "#!" + sys.executable + "\n" + r'''
import json, os, re, subprocess, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

CANARY = "CANARY-7f3a9e"
start = time.time()
argv = sys.argv[1:]


def flag(name):
    return argv[argv.index(name) + 1] if name in argv else None


prompt = argv[argv.index("-p") + 1]
_, spec, task = prompt.split()
sid = flag("--session-id")
mcp = json.loads(Path(flag("--mcp-config")).read_text())
settings = json.loads(Path(flag("--settings")).read_text())
arm = "on" if mcp["mcpServers"] else "off"
plan = json.loads(os.environ.get("FAKE_PLAN") or "{}")
log = Path(os.environ["FAKE_LOG"])
earlier = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
alive = []
for entry in earlier:
    for pid in [entry["pid"], *entry["children"]]:
        if pid == os.getpid():
            continue
        try:
            os.kill(pid, 0)
            alive.append(pid)
        except ProcessLookupError:
            pass
        except PermissionError:
            alive.append(pid)
child = subprocess.Popen(["sleep", "60"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
keys = json.loads(os.environ["FAKE_ENV_KEYS"])
record = {"argv": argv, "cwd": os.getcwd(), "arm": arm, "task": task, "sid": sid, "pid": os.getpid(),
          "pgid": os.getpgid(0), "start": start, "end": None, "alive_at_start": alive, "children": [child.pid],
          "setup_ran": Path(".dk/runs/setup-ran").is_file(),
          "stdin_devnull": os.path.samestat(os.fstat(0), os.stat(os.devnull)),
          "env": {k: os.environ.get(k) for k in keys}, "server_pid": None}


def write_log():
    with log.open("a") as fh:
        fh.write(json.dumps(record) + "\n")


if task + "/" + arm in plan.get("hang", []):
    write_log()
    time.sleep(600)


def hook(event, payload):
    for group in settings["hooks"].get(event, []):
        for h in group["hooks"]:
            if "compaction-events.jsonl" in h["command"]:
                subprocess.run(["/bin/sh", "-c", h["command"]], input=json.dumps(payload).encode(), timeout=30)


compact = task in plan.get("compact", [])
if compact:  # one bailed attempt, then one that completed
    for payload in ({"hook_event_name": "PreCompact", "trigger": "auto"},
                    {"hook_event_name": "PreCompact", "trigger": "auto"},
                    {"hook_event_name": "SessionStart", "source": "compact"}):
        hook(payload["hook_event_name"], {**payload, "session_id": sid, "transcript_path": "/x/" + CANARY})

if arm == "on":  # a server that has exited, with its two markers
    server = subprocess.Popen(["true"])
    server.wait()
    sentinel = Path(mcp["mcpServers"]["plugin_context-mode_context-mode"]["env"]["CONTEXT_MODE_MCP_SENTINEL_DIR"])
    sentinel.mkdir(parents=True, exist_ok=True)
    name = "context-mode-mcp-ready-%d" % server.pid
    (sentinel / name).write_text(str(server.pid))
    (Path(os.environ["FAKE_MARKERS"]) / name).write_text(str(server.pid))
    record["server_pid"] = server.pid

now = datetime.now(timezone.utc)


def at(second):
    return (now - timedelta(seconds=10 - second)).isoformat().replace("+00:00", "Z")


def assistant(mid, second, tool, usage):
    return {"type": "assistant", "timestamp": at(second), "sessionId": sid, "cwd": os.getcwd(), "version": "2.1.291",
            "message": {"id": mid, "model": "claude-opus-4-5", "role": "assistant", "content": [tool], "usage": usage}}


secret = os.path.join(os.getcwd(), CANARY, "a.py")
read = {"type": "tool_use", "id": "r1", "name": "Read", "input": {"file_path": secret}}
lines = [{"type": "user", "timestamp": at(0), "sessionId": sid, "cwd": os.getcwd(),
          "message": {"role": "user", "content": prompt + " " + CANARY}}]
if arm == "on":
    lines.append({"type": "attachment", "timestamp": at(0), "attachment": {
        "type": "deferred_tools_delta", "addedNames": ["mcp__plugin_context-mode_context-mode__ctx_execute"]}})
lines.append(assistant("m1", 1, read, {"input_tokens": 100, "cache_read_input_tokens": 1000,
                                       "cache_creation_input_tokens": 200, "output_tokens": 1}))
lines.append(assistant("m1", 1, read, {"input_tokens": 100, "cache_read_input_tokens": 1000,
                                       "cache_creation_input_tokens": 200, "output_tokens": 50}))
if compact:
    lines.append({"type": "system", "subtype": "compact_boundary", "timestamp": at(2),
                  "compactMetadata": {"trigger": "auto", "preTokens": 90000, "postTokens": 5000}})
lines.append(assistant("m2", 3, {"type": "tool_use", "id": "r2", "name": "Read", "input": {"file_path": secret}},
                       {"input_tokens": 10, "cache_read_input_tokens": 3000, "cache_creation_input_tokens": 50,
                        "output_tokens": 20}))
lines.append(assistant("m3", 4, {"type": "tool_use", "id": "b1", "name": "Bash",
                                 "input": {"command": "dkify task verify " + task + "  # " + CANARY}},
                       {"input_tokens": 5, "cache_read_input_tokens": 3100, "cache_creation_input_tokens": 0,
                        "output_tokens": 10}))
folder = Path(os.environ["FAKE_PROJECTS"]) / re.sub(r"[^A-Za-z0-9]", "-", os.getcwd())
folder.mkdir(parents=True, exist_ok=True)
(folder / (sid + ".jsonl")).write_text("".join(json.dumps(line) + "\n" for line in lines))

from dkify import runlog  # noqa: E402

outcome = "gate_failed" if task + "/" + arm in plan.get("fail", []) else "done"
gate = {"name": "test", "command": "uv run pytest -q", "exit": 0 if outcome == "done" else 1,
        "passed": outcome == "done", "ms": 1200, "log": None}
runlog.record_attempt(Path.cwd(), feature=spec, task=task, outcome=outcome, attempt=1, run_id=runlog.new_run_id(),
                      agent="claude", agent_session_id=sid, lane="premium", model=flag("--model"), gates=[gate],
                      files=["src/a.py"], commit=None, duration_ms=60000)
print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "session_id": sid,
                  "total_cost_usd": 1.25, "modelUsage": {
                      "claude-opus-4-5": {"inputTokens": 115, "outputTokens": 80, "cacheReadInputTokens": 7100,
                                          "cacheCreationInputTokens": 650, "costUSD": 1.2},
                      "claude-haiku-4-5": {"inputTokens": 30, "outputTokens": 3, "cacheReadInputTokens": 0,
                                           "cacheCreationInputTokens": 0, "costUSD": 0.05}}}))
print("diagnostics on stderr " + CANARY, file=sys.stderr)
record["end"] = time.time()
write_log()
'''

TASKS_MD = f"""# Tasks: {SPEC}

## Phase 1 — work

- [ ] T001 [US1] [kind:code] [model:premium] Do the first thing — `src/a.py`
- [ ] T002 [US1] [kind:code] Do the second thing — `src/b.py`
"""
CONFIG = """agents = ["claude"]

[execution]
worktree_setup = "mkdir -p .dk/runs && printf ok > .dk/runs/setup-ran"
"""


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True, timeout=60).stdout.strip()


def _script(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)
    return path


def _install_runtime(node: Path) -> None:
    """A fake pinned runtime in DKIFY_HOME, so `runtime.check()` passes against the fake node."""
    runtime_dir = rt.runtime_dir(ABI)
    pkg = rt.package_dir(runtime_dir)
    (pkg / "hooks").mkdir(parents=True)
    (pkg / "hooks" / "hooks.json").write_text(json.dumps(_hooks_structure()))
    (pkg / "server.bundle.mjs").write_text("// fake\n")
    (runtime_dir / rt.MARKER).write_text(json.dumps({
        "schema": rt.MARKER_SCHEMA, "version": rt.VERSION, "lock_sha256": rt.lock_sha256(),
        "node_path": str(node), **FACTS, "proxy_probe": "ok"}))


def _tasks_file(path: Path, entries: list[tuple[str, str]], schema: str = replay.TASKS_SCHEMA) -> Path:
    path.write_text(json.dumps({
        "schema": schema, "generated_at": "2026-10-06T00:00:00Z", "ref": "main", "ref_sha": entries[0][1],
        "rule": "test", "substitutions": [],
        "tasks": [{"spec": SPEC, "task_id": tid, "commit": base, "base_sha": base, "source_run_id": f"src-{tid}",
                   "ts": "2026-10-05T00:00:00Z"} for tid, base in entries]}))
    return path


def _log(world) -> list[dict]:
    path = world["log"]
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def _group_gone(pgid: int, tries: int = 100) -> bool:
    for _ in range(tries):
        try:
            os.killpg(pgid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:  # macOS: a member not reaped yet, as replay._group_alive reads it
            pass
        time.sleep(0.05)
    return False


def _pid_gone(pid: int, tries: int = 100) -> bool:
    for _ in range(tries):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    return False


def test_a_group_left_as_an_unreaped_zombie_is_waited_for_not_an_error():
    """macOS answers killpg(pgid, 0) with EPERM while a killed group's last member waits to be reaped (Linux
    succeeds); a planted leftover's reparented child sits there until launchd reaps it, so EPERM means not yet."""
    import threading

    child = subprocess.Popen(["sleep", "60"], start_new_session=True)
    os.killpg(child.pid, signal.SIGKILL)
    time.sleep(0.2)  # dead and unreaped: the group holds only a zombie
    reaper = threading.Timer(0.3, child.wait)
    reaper.start()
    try:
        assert _group_gone(child.pid)
    finally:
        reaper.join()


def _kill_everything(entries: list[dict]) -> None:
    for entry in entries:
        for pid in (entry["pid"], *entry["children"]):
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGKILL)
        with contextlib.suppress(OSError):
            os.killpg(entry["pgid"], signal.SIGKILL)


def _build_world(tmp: Path, mp: pytest.MonkeyPatch) -> dict:
    bindir = tmp / "bin"
    node = _script(bindir / "node", FAKE_NODE)
    _script(bindir / "claude", FAKE_CLAUDE)
    markers = tmp / "markers"
    markers.mkdir()
    env = {
        "PATH": f"{bindir}{os.pathsep}/usr/bin{os.pathsep}/bin",
        "DKIFY_HOME": str(tmp / "dkhome"),
        "CLAUDE_CONFIG_DIR": str(tmp / "claudecfg"),
        "FAKE_PROJECTS": str(tmp / "claudecfg" / "projects"),
        "FAKE_LOG": str(tmp / "claude-log.jsonl"),
        "FAKE_MARKERS": str(markers),
        "FAKE_ENV_KEYS": json.dumps(ENV_KEYS),
        "FAKE_PLAN": "{}",
        # pollution the harness must keep out of Claude's environment
        "HTTPS_PROXY": "http://proxy.invalid:1", "NODE_USE_ENV_PROXY": "1",
        "CONTEXT_MODE_MCP_SENTINEL_DIR": str(tmp / "not-ours"),
        "DKIFY_SWARM_RUN": "swarm-must-not-leak", "DKIFY_WAVE": "7",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
    }
    for key, value in env.items():
        mp.setenv(key, value)
    mp.delenv("DKIFY_NO_EVENTS", raising=False)
    seen_cfg: list[dict] = []
    budget = types.ModuleType("dkify.budget")
    budget.size = lambda cfg: seen_cfg.append(cfg) or BUDGET
    mp.setitem(sys.modules, "dkify.budget", budget)
    mp.setattr(emit, "JSON", False)
    mp.setattr(emit, "_project", None)
    _install_runtime(node)

    repo = tmp / "repo"
    (repo / ".dk" / "specs" / SPEC).mkdir(parents=True)
    _git(tmp, "init", "-q", "-b", "main", str(repo))
    (repo / ".dk" / "config.toml").write_text(CONFIG)
    (repo / ".dk" / "specs" / SPEC / "tasks.md").write_text(TASKS_MD)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")
    (repo / ".claude").mkdir()
    (repo / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"ask": ["Bash(git push:*)"]}}))
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "ask rules")
    later = _git(repo, "rev-parse", "HEAD")
    tasks = _tasks_file(tmp / "replay-tasks.json", [("T001", base), ("T002", base)])
    return {"tmp": tmp, "repo": repo, "base": base, "later": later, "tasks": tasks, "markers": markers,
            "root": tmp / f"replay root {CANARY}", "out": tmp / "out", "log": tmp / "claude-log.jsonl",
            "budget_cfg": seen_cfg}


@pytest.fixture
def world(tmp_path, monkeypatch):
    built = _build_world(tmp_path, monkeypatch)
    yield built
    entries = _log(built)
    _kill_everything(entries)  # a safety net: a passing test has nothing left to kill
    assert all(_group_gone(e["pgid"]) for e in entries)
    assert all(_pid_gone(pid) for e in entries for pid in e["children"])


def _replay(world, **kw) -> int:
    kw.setdefault("load", lambda: 1.0)
    kw.setdefault("sleep", lambda s: pytest.fail("no load wait was expected"))
    kw.setdefault("marker_dir", world["markers"])
    return replay.run(tasks=kw.pop("tasks", world["tasks"]), repo=world["repo"], root=world["root"],
                      out=world["out"], **kw)


def _never_status(repo):
    pytest.fail("`ops status` must not run for a checkout that is not connected")


def _matrix(world) -> dict:
    return json.loads((world["out"] / "matrix.json").read_text())


def _records(world) -> list[dict]:
    return [json.loads(line) for line in (world["out"] / "records.ndjson").read_text().splitlines()]


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _root_empty(world) -> bool:
    return not world["root"].exists() or not any(world["root"].iterdir())


def _worktrees(world) -> list[str]:
    out = _git(world["repo"], "worktree", "list", "--porcelain")
    return [line[len("worktree "):] for line in out.splitlines() if line.startswith("worktree ")]


# ---- one full replay, run once and read by the tests below ---------------------------------------------------


@pytest.fixture(scope="module")
def happy(tmp_path_factory):
    """Two cases, both arms, compaction in the first, a load wait before the first run; every result is read
    before the environment is restored, so nothing leaks into the other tests."""
    tmp = tmp_path_factory.mktemp("happy")
    loads = iter([9.0, 8.0, 3.0])
    sleeps: list[float] = []
    ticks = iter(range(0, 10_000, 450))  # an injected clock: every run lasts exactly 450 s on it
    stdout, stderr = io.StringIO(), io.StringIO()
    with pytest.MonkeyPatch.context() as mp:
        world = _build_world(tmp, mp)
        mp.setenv("FAKE_PLAN", json.dumps({"compact": ["T001"]}))
        try:
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = _replay(world, load=lambda: next(loads, 1.0), sleep=sleeps.append, status=_never_status,
                               clock=lambda: float(next(ticks)))
            entries = _log(world)
            result = {
                "code": code, "matrix": _matrix(world), "matrix_text": (world["out"] / "matrix.json").read_text(),
                "records": _records(world), "records_text": (world["out"] / "records.ndjson").read_text(),
                "log": entries, "sleeps": sleeps, "stdout": stdout.getvalue(), "stderr": stderr.getvalue(),
                "groups_gone": [_group_gone(e["pgid"]) for e in entries],
                "children_gone": [_pid_gone(pid) for e in entries for pid in e["children"]],
                "root_empty": _root_empty(world), "worktrees": _worktrees(world),
                "repo_runs": (world["repo"] / ".dk" / "runs").exists(), "markers": sorted(os.listdir(world["markers"])),
                "budget_cfg": world["budget_cfg"], "world": world,
                "state_root": os.path.realpath(world["root"]), "repo_real": os.path.realpath(world["repo"]),
            }
        finally:
            _kill_everything(_log(world))
    return result


def test_happy_run_exits_zero_with_every_case_reached(happy):
    assert happy["code"] == 0, happy["stderr"]
    assert "not connected to DK-OS: the records stay in --out" in happy["stdout"]  # local-only, no status asked
    assert happy["matrix"]["stop_reason"] == "cases-reached"
    assert happy["matrix"]["unrunnable"] == [] and happy["matrix"]["leftovers"] == []


def test_matrix_key_set_and_note_are_pinned(happy):
    matrix = happy["matrix"]
    assert list(matrix) == list(replay.MATRIX_KEYS) == [
        "schema", "claude_version", "stop_reason", "compact_window", "compact_pct", "rows", "unrunnable",
        "removed", "leftovers", "note"]
    assert [list(row) for row in matrix["rows"]] == [list(replay.ROW_KEYS)] * 4
    assert list(replay.ROW_KEYS) == [
        "case_id", "arm", "order", "outcome", "gates_passed", "tokens", "input_total", "envelope_input_total",
        "peak_context", "compactions", "bailed_attempts", "rereads_after", "wall_s", "list_cost_usd",
        "extensions", "load_at_start"]
    assert matrix["schema"] == "dk.context-mode-replay.v1"
    assert (matrix["compact_window"], matrix["compact_pct"]) == (100000, 38)
    assert matrix["claude_version"] == VERSION
    assert matrix["note"] == replay.NOTE == "These metrics are reported independently. No overall score is calculated."
    assert matrix["stop_reason"] in replay.STOP_REASONS
    assert all(set(row["tokens"]) == set(replay.TOKEN_KEYS) for row in matrix["rows"])


def test_no_combined_score_anywhere(happy):
    text = (happy["matrix_text"] + happy["stdout"]).lower()
    assert "score" not in text.replace("no overall score is calculated", "")


def test_summary_ends_with_the_note_verbatim(happy):
    assert happy["stdout"].rstrip("\n").splitlines()[-1] == replay.NOTE


def test_cases_run_serially_with_alternating_arm_order(happy):
    rows = [(r["case_id"], r["arm"], r["order"]) for r in happy["matrix"]["rows"]]
    assert rows == [(f"{SPEC}/T001", "off", 0), (f"{SPEC}/T001", "on", 1),
                    (f"{SPEC}/T002", "on", 0), (f"{SPEC}/T002", "off", 1)]
    log = happy["log"]
    assert [(e["task"], e["arm"]) for e in log] == [("T001", "off"), ("T001", "on"), ("T002", "on"), ("T002", "off")]
    for before, after in zip(log, log[1:]):
        assert after["start"] >= before["end"]  # never two agents at once
    assert all(e["alive_at_start"] == [] for e in log)  # the previous run's group was gone before the next began
    assert all(happy["groups_gone"]) and all(happy["children_gone"])


def test_argv_and_environment_per_arm(happy):
    for entry in happy["log"]:
        argv, arm, task = entry["argv"], entry["arm"], entry["task"]
        state = Path(argv[argv.index("--mcp-config") + 1]).parent
        expected = ["-p", f"/dk-implement {SPEC} {task}", "--output-format", "json",
                    "--setting-sources", "project,local", "--mcp-config", str(state / "mcp.json"),
                    "--strict-mcp-config", "--settings", str(state / "settings.json")]
        if arm == "on":
            expected += ["--disallowedTools", "mcp__plugin_context-mode_context-mode__ctx_upgrade"]
        expected += ["--model", "opus" if task == "T001" else "sonnet", "--session-id", entry["sid"],
                     "--dangerously-skip-permissions"]
        assert argv == expected
        assert str(uuid.UUID(entry["sid"])) == entry["sid"]
        assert os.path.realpath(state).startswith(happy["state_root"] + os.sep)
        assert ".state" in state.parts[len(Path(happy["state_root"]).parts)]  # per-run state, beside the worktree
        assert os.path.realpath(entry["cwd"]) == os.path.join(happy["state_root"], f"{SPEC}-{task}-{arm}")
        env = entry["env"]
        for gone in ("CLAUDE_CONFIG_DIR", "NODE_USE_ENV_PROXY", "HTTPS_PROXY", "CONTEXT_MODE_MCP_SENTINEL_DIR",
                     "DKIFY_SWARM_RUN", "DKIFY_WAVE"):
            assert env[gone] is None, gone
        assert env["CLAUDE_CODE_AUTO_COMPACT_WINDOW"] == "100000"
        assert env["CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"] == "38"
        assert env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"
        assert env["CONTEXT_MODE_DIR"] == str(state / "cm") and env["CTX_FETCH_STRICT"] == "1"
        assert entry["stdin_devnull"] and entry["setup_ran"]


def test_rows_measure_the_transcript_envelope_and_recorder(happy):
    rows = {(r["case_id"].split("/")[1], r["arm"]): r for r in happy["matrix"]["rows"]}
    tokens = {"prompt": 115, "completion": 80, "thinking": None, "cache_read": 7100, "cache_write": 250}
    for (task, arm), row in rows.items():
        assert row["outcome"] == "done" and row["gates_passed"] is True
        assert row["tokens"] == tokens
        assert row["input_total"] == 115 + 7100 + 250
        assert row["envelope_input_total"] == 115 + 7100 + 650 + 30
        assert row["peak_context"] == 5 + 3100 + 0
        assert row["list_cost_usd"] == 1.25
        assert row["wall_s"] == 450.0  # from the injected clock, not from real time
        assert row["extensions"] == ([{"name": "context-mode", "version": "1.0.169", "patch_sha": None}]
                                     if arm == "on" else [])
        if task == "T001":
            assert (row["compactions"], row["rereads_after"], row["bailed_attempts"]) == (1, [1], 1)
        else:
            assert (row["compactions"], row["rereads_after"], row["bailed_attempts"]) == (0, [], 0)


def test_load_wait_uses_the_budget_says_so_once_and_never_sleeps_for_real(happy):
    assert happy["sleeps"] == [replay.POLL_S, replay.POLL_S]
    assert happy["stdout"].count("over the gate CPU budget of 4; waiting") == 1
    assert [r["load_at_start"] for r in happy["matrix"]["rows"]] == [3.0, 1.0, 1.0, 1.0]
    assert all(r["load_at_start"] <= BUDGET for r in happy["matrix"]["rows"])
    assert happy["budget_cfg"] and all(c.get("lanes") for c in happy["budget_cfg"])  # dkify.config.load(repo)


def test_records_are_valid_run_v3_and_stay_out_of_the_live_checkout(happy):
    schema = schema_check.load_run_v3()
    records = happy["records"]
    assert len(records) == 4
    for record, entry in zip(records, happy["log"]):
        assert schema_check.first_problem(record, schema) is None
        assert (record["task_id"], record["agent_session_id"], record["command"]) == (
            entry["task"], entry["sid"], "dk-implement")
        assert record["extensions"] == ([{"name": "context-mode", "version": "1.0.169", "patch_sha": None}]
                                        if entry["arm"] == "on" else [])
    assert happy["repo_runs"] is False  # nothing under the checkout's .dk/runs/, no events.jsonl either


def test_canary_and_paths_never_reach_the_matrix_or_the_records(happy):
    tmp = str(happy["world"]["tmp"])
    for text in (happy["matrix_text"], happy["records_text"]):
        assert CANARY not in text
        assert tmp not in text and os.path.realpath(tmp) not in text
    for value in [*_strings(happy["matrix"]), *(s for r in happy["records"] for s in _strings(r))]:
        assert not value.startswith("/"), value
        assert not re.match(r"^[A-Za-z]:\\", value)


def test_everything_the_replay_created_is_removed_and_reported(happy):
    assert happy["matrix"]["removed"] == {"worktrees": 4, "state_dirs": 4, "process_groups": 4}
    assert happy["root_empty"]
    assert [os.path.realpath(w) for w in happy["worktrees"]] == [happy["repo_real"]]
    assert happy["markers"] == []  # the dead servers' /tmp markers went with them
    assert all(happy["groups_gone"]) and all(happy["children_gone"])


# ---- refusals before the first agent (exit 2) -------------------------------------------------------------------


def _cli(world, *extra: str) -> int:
    return cli.main(["replay", "--tasks", str(world["tasks"]), "--repo", str(world["repo"]),
                     "--root", str(world["root"]), "--out", str(world["out"]), *extra])


def test_refuses_without_the_gate_cpu_budget_and_names_it(world, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "dkify.budget", None)  # not importable, as on a line without dkify#607

    assert _cli(world) == 2

    err = capsys.readouterr().err
    assert replay.NO_BUDGET in err and "dkify#607" in err
    assert not world["log"].exists() and not world["out"].exists() and not world["root"].exists()


def test_refuses_a_task_list_that_is_not_dk_os_replay_tasks(world, capsys):
    other = _tasks_file(world["tmp"] / "other.json", [("T001", world["base"])], schema="dk.pilot.lanes.v1")

    assert _replay(world, tasks=other) == 2

    assert replay.TASKS_SCHEMA in capsys.readouterr().err
    assert not world["log"].exists()


@pytest.mark.parametrize("entry, why", [
    ({"spec": "../x", "task_id": "T001"}, "spec"),
    ({"spec": SPEC, "task_id": "T1; rm -rf"}, "task_id"),
    ({"spec": SPEC, "task_id": "T001", "base_sha": "HEAD~1"}, "base_sha"),
])
def test_refuses_task_entries_that_could_name_a_path(world, entry, why):
    data = json.loads(world["tasks"].read_text())
    data["tasks"][0].update(entry)
    world["tasks"].write_text(json.dumps(data))
    with pytest.raises(replay.ReplayError, match=why):
        replay.load_tasks(world["tasks"])


def test_refuses_a_used_out_directory(world, capsys):
    world["out"].mkdir()
    (world["out"] / "matrix.json").write_text("{}")
    assert _replay(world) == 2
    assert "fresh directory" in capsys.readouterr().err


def _status(lines: list[dict], calls: list):
    def status(repo):
        calls.append(repo)
        return "".join(json.dumps(line) + "\n" for line in lines)
    return status


WS, API = "4f6c0f0e-9b0e-4a53-9a43-0c1f6b2b6a11", "https://api.replay.invalid"


@pytest.mark.parametrize("lines, expect", [
    ([{"event": "result", "workspace_id": "live-lane", "api_base": API}], (WS, API)),
    ([{"event": "result", "workspace_id": WS, "api_base": "https://api.live.invalid"}], (WS, API)),
    ([{"event": "result", "workspace_id": WS}], (WS, API)),
    ([{"event": "result", "connected": True}], (WS, API)),
    ([{"event": "result", "workspace_id": WS, "api_base": API}], (None, None)),
    ([{"event": "result", "workspace_id": WS, "api_base": API}], (WS, None)),
])
@pytest.mark.parametrize("how", ["ops-dir", "ops-enabled"])
def test_refuses_when_connected_without_the_expected_binding(world, capsys, lines, expect, how):
    if how == "ops-dir":
        (world["repo"] / ".dk" / "runs" / "ops").mkdir(parents=True)
    else:
        with (world["repo"] / ".dk" / "config.toml").open("a") as fh:
            fh.write("\n[ops]\nenabled = true\n")
    calls: list = []

    code = _replay(world, status=_status(lines, calls), expect_workspace=expect[0], expect_api_base=expect[1])

    assert code == 2
    assert "connected" in capsys.readouterr().err
    assert not world["log"].exists() and not world["root"].exists()


def test_a_failing_status_command_refuses(world, capsys):
    (world["repo"] / ".dk" / "runs" / "ops").mkdir(parents=True)

    def broken(repo):
        raise replay.ReplayError("`dkify --json ops status` exited 1")

    assert _replay(world, status=broken, expect_workspace=WS, expect_api_base=API) == 2
    assert not world["log"].exists()


def test_connected_with_the_expected_binding_runs_and_stops_at_max_runs(world, capsys):
    (world["repo"] / ".dk" / "runs" / "ops").mkdir(parents=True)
    calls: list = []
    status = _status([{"event": "connected"}, {"event": "result", "workspace_id": WS, "api_base": API}], calls)

    code = _replay(world, status=status, expect_workspace=WS, expect_api_base=API, max_runs=1)

    assert code == 0, capsys.readouterr().err
    assert len(calls) == 1
    matrix = _matrix(world)
    assert matrix["stop_reason"] == "max-runs"
    assert [(r["case_id"], r["arm"]) for r in matrix["rows"]] == [(f"{SPEC}/T001", "off")]
    assert len(_log(world)) == 1 and _root_empty(world)


# ---- unrunnable cases -----------------------------------------------------------------------------------------


def test_not_a_36_project_and_a_missing_task_are_unrunnable_and_spend_no_run(world):
    empty = _git(world["repo"], "hash-object", "-w", "-t", "tree", "/dev/null")
    old = _git(world["repo"], "commit-tree", empty, "-m", "a 3.0 tree")
    tasks = _tasks_file(world["tmp"] / "t.json", [("T001", old), ("T009", world["base"])])

    assert _replay(world, tasks=tasks) == 1  # nothing comparable ran

    matrix = _matrix(world)
    assert matrix["unrunnable"] == [{"case_id": f"{SPEC}/T001", "reason": "not-a-3.6-project"},
                                    {"case_id": f"{SPEC}/T009", "reason": "task-not-found"}]
    assert matrix["rows"] == [] and not world["log"].exists()
    assert matrix["removed"] == {"worktrees": 2, "state_dirs": 2, "process_groups": 0}
    assert matrix["stop_reason"] == "cases-reached" and matrix["leftovers"] == []
    assert _root_empty(world) and len(_worktrees(world)) == 1


def test_an_off_arm_that_is_not_done_makes_the_case_unrunnable_and_skips_its_on_arm(world, monkeypatch, capsys):
    """Through the CLI in --json mode, with the defaults (the real 1-minute load against a budget it is under)."""
    monkeypatch.setenv("FAKE_PLAN", json.dumps({"fail": ["T001/off"]}))
    monkeypatch.setattr(sys.modules["dkify.budget"], "size", lambda cfg: 10_000)
    tasks = _tasks_file(world["tmp"] / "t.json", [("T001", world["base"])])

    assert cli.main(["--json", "replay", "--tasks", str(tasks), "--repo", str(world["repo"]),
                     "--root", str(world["root"]), "--out", str(world["out"])]) == 0

    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    result = lines[-1]
    assert result["event"] == "result" and list(result)[-1] == "note" and result["note"] == replay.NOTE
    assert [line["event"] for line in lines[:-1]] == [
        "replay.run", "replay.row", "replay.cleanup", "replay.unrunnable"]
    matrix = _matrix(world)
    # The result line is a dk.log.v1 event: `event` and `ts` are the envelope, the matrix is the payload.
    assert result["ts"]
    assert {k: v for k, v in result.items() if k not in {"event", "ts"}} == matrix
    assert [(r["arm"], r["outcome"], r["gates_passed"]) for r in matrix["rows"]] == [("off", "gate_failed", False)]
    assert matrix["unrunnable"] == [{"case_id": f"{SPEC}/T001", "reason": "gate_failed"}]
    assert [e["arm"] for e in _log(world)] == ["off"]  # no `on` run, no substitute


def test_permission_ask_rules_refuse_the_case_before_any_run(world, capsys):
    tasks = _tasks_file(world["tmp"] / "t.json", [("T001", world["later"])])

    assert _replay(world, tasks=tasks) == 1

    assert _matrix(world)["unrunnable"] == [{"case_id": f"{SPEC}/T001", "reason": "ask-rules"}]
    assert not world["log"].exists() and _root_empty(world)
    assert "Bash(git push:*)" in capsys.readouterr().err


def test_a_runtime_that_is_not_ready_makes_every_case_unrunnable(world):
    def not_ready():
        raise replay.ReplayError("no runtime for node ABI 999")

    assert _replay(world, cm_runtime=not_ready) == 1

    matrix = _matrix(world)
    assert matrix["unrunnable"] == [{"case_id": f"{SPEC}/T001", "reason": "runtime-not-ready"},
                                    {"case_id": f"{SPEC}/T002", "reason": "runtime-not-ready"}]
    assert matrix["rows"] == [] and not world["log"].exists() and not any(world["root"].iterdir())


# ---- the wall limit, interrupts and leftovers -----------------------------------------------------------------


def test_a_run_past_its_wall_limit_loses_its_whole_group_and_the_next_case_waits_for_cleanup(world, monkeypatch,
                                                                                                  capsys):
    monkeypatch.setenv("FAKE_PLAN", json.dumps({"hang": ["T001/off"]}))

    assert _replay(world, wall_s=2.5) == 0

    said = capsys.readouterr().out
    assert f"{SPEC}/T001 off: timeout, input unknown, unknown compaction(s)" in said and "None" not in said

    matrix = _matrix(world)
    hung = matrix["rows"][0]
    assert (hung["case_id"], hung["arm"], hung["outcome"], hung["gates_passed"]) == (
        f"{SPEC}/T001", "off", "timeout", False)
    assert hung["wall_s"] >= 2.5 and hung["tokens"] == dict.fromkeys(replay.TOKEN_KEYS)
    assert matrix["unrunnable"] == [{"case_id": f"{SPEC}/T001", "reason": "timeout"}]
    log = _log(world)
    assert [(e["task"], e["arm"]) for e in log] == [("T001", "off"), ("T002", "on"), ("T002", "off")]
    first = log[0]
    assert _group_gone(first["pgid"]) and all(_pid_gone(pid) for pid in first["children"])
    assert log[1]["alive_at_start"] == [] and log[2]["alive_at_start"] == []  # killed before the next case
    assert matrix["leftovers"] == [] and matrix["removed"]["process_groups"] == 3
    assert _root_empty(world)


def test_an_interrupt_cleans_up_the_current_case_and_says_interrupted(world, monkeypatch):
    monkeypatch.setenv("FAKE_PLAN", json.dumps({"hang": ["T001/off"]}))
    started: list[subprocess.Popen] = []

    def interrupting(command, cwd, env, timeout, log):
        if "/dk-implement" not in command:
            return swarm._shell(command, cwd, env, timeout, log)
        proc = subprocess.Popen(command, shell=True, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT,
                                start_new_session=True)
        started.append(proc)
        for _ in range(400):
            if world["log"].exists():
                break
            time.sleep(0.05)
        raise KeyboardInterrupt

    assert _replay(world, shell=interrupting) == 1

    matrix = _matrix(world)
    assert matrix["stop_reason"] == "interrupted" and matrix["leftovers"] == []
    assert matrix["rows"] == [] and _records(world) == []
    assert matrix["removed"] == {"worktrees": 1, "state_dirs": 1, "process_groups": 1}
    [proc] = started
    assert _group_gone(proc.pid) and all(_pid_gone(pid) for pid in _log(world)[0]["children"])
    proc.wait(timeout=10)
    assert _root_empty(world) and len(_worktrees(world)) == 1


def _skip(*_args, **_kwargs):
    return None


@pytest.mark.parametrize("planted", ["worktree", "state_dir", "process_group"])
def test_a_planted_leftover_fails_the_check_and_stops_the_replay(world, monkeypatch, capsys, planted):
    if planted == "worktree":
        monkeypatch.setattr(replay, "_remove_worktree", _skip)
    elif planted == "state_dir":
        monkeypatch.setattr(replay, "_remove_state", _skip)
    else:
        monkeypatch.setattr(replay, "_stop_group", lambda pgid, grace=0: False)

    code = _replay(world)

    assert code == 1
    matrix = _matrix(world)
    assert matrix["stop_reason"] == "leftover"
    assert matrix["leftovers"] == [{"case_id": f"{SPEC}/T001", "arm": "off", "kind": planted}]
    assert len(_log(world)) == 1  # the next run never started
    assert f"could not remove the {planted.replace('_', ' ')}" in capsys.readouterr().err
    assert all(CANARY not in s for s in _strings(matrix))
    wt, home = replay.run_paths(world["root"], f"{SPEC}/T001", "off")
    if planted == "worktree":
        assert wt.exists()
        _git(world["repo"], "worktree", "remove", "--force", str(wt))
    elif planted == "state_dir":
        assert home.exists()
        shutil.rmtree(home)
    else:
        pgid = _log(world)[0]["pgid"]
        os.killpg(pgid, signal.SIGKILL)
        assert _group_gone(pgid)
    assert _root_empty(world)


# ---- pure parts ----------------------------------------------------------------------------------------------


def test_unit_argv_puts_no_variadic_flag_before_the_prompt():
    state = Path("/s")
    on = replay.unit_argv("claude", SPEC, "T001", state, "opus", "sid-1", "on")
    off = replay.unit_argv("claude", SPEC, "T001", state, "opus", "sid-1", "off")

    assert on == ["claude", "-p", "/dk-implement 001-x T001", "--output-format", "json", "--setting-sources",
                  "project,local", "--mcp-config", "/s/mcp.json", "--strict-mcp-config", "--settings",
                  "/s/settings.json", "--disallowedTools", "mcp__plugin_context-mode_context-mode__ctx_upgrade",
                  "--model", "opus", "--session-id", "sid-1", "--dangerously-skip-permissions"]
    assert off == [a for a in on if a not in ("--disallowedTools", wiring.UPGRADE_TOOL)]
    for argv in (on, off):
        for variadic in ("--mcp-config", "--disallowedTools"):
            if variadic in argv:
                assert argv[argv.index(variadic) + 2].startswith("--")


def test_unit_env_strips_config_proxy_and_swarm_and_forces_compaction():
    base = {"PATH": "/bin", "CLAUDE_CONFIG_DIR": "/c", "HTTPS_PROXY": "http://p:1", "NODE_USE_ENV_PROXY": "1",
            "CONTEXT_MODE_MCP_SENTINEL_DIR": "/s", "DKIFY_SWARM_RUN": "r", "DKIFY_WAVE": "1"}

    env = replay.unit_env(base, Path("/state"))

    assert env == {"PATH": "/bin", "CONTEXT_MODE_DIR": "/state/cm", "CTX_FETCH_STRICT": "1", "DKIFY_VERSION": LINE,
                   "CLAUDE_CODE_AUTO_COMPACT_WINDOW": "100000", "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "38",
                   "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}


@pytest.mark.parametrize("envelope, total", [
    ({"modelUsage": {"a": {"inputTokens": 1, "cacheReadInputTokens": 2, "cacheCreationInputTokens": 3},
                     "b": {"inputTokens": 4, "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0}}}, 10),
    ({"modelUsage": {"a": {"inputTokens": 1, "cacheReadInputTokens": 2}}}, None),
    ({"modelUsage": {"a": {"inputTokens": True, "cacheReadInputTokens": 2, "cacheCreationInputTokens": 3}}}, None),
    ({"modelUsage": {}}, None),
    ({"total_cost_usd": 1.0}, None),
    (None, None),
])
def test_envelope_input_total_is_null_when_absent(envelope, total):
    assert replay.envelope_input_total(envelope) == total


def test_every_replay_flag_has_help():
    parser = cli._parser()
    sub = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    replay_parser = sub.choices["replay"]
    flags = [a for a in replay_parser._actions if a.option_strings and a.dest != "help"]
    assert {f.option_strings[0] for f in flags} == {
        "--tasks", "--repo", "--root", "--out", "--max-runs", "--wall-s", "--expect-workspace", "--expect-api-base",
        "--json"}
    assert all(f.help for f in flags)
    assert replay_parser.parse_args(["--tasks", "t", "--repo", "r", "--root", "x", "--out", "o"]).wall_s == 3600.0
