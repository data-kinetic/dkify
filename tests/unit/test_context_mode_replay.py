"""The replay's compaction recorder (002-context-mode-36 T025): parity vectors ported from 3.0's recorder tests.

The recorder is exercised the way Claude Code runs it: the fragment's command through `sh -c`, the hook
payload on stdin, from a cwd that is not this repo. The payloads and expected lines are 3.0's own.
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
