"""Compaction capture (017 US-2): the recorder hook and its per-run settings fragment. [ZVAL] [LOUD] [TYPED] [PRIVY] [NOLOG]

The recorder is exercised the way Claude Code runs it: the fragment's command string through
`sh -c`, the hook payload on stdin, from a cwd that is not this repo. Contract:
`.dk/specs/017-run-v3-context-mode/contracts/compaction-events.md` (FR-008, FR-009, FR-014).
"""

from __future__ import annotations

import ast
import json
import shlex
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from dkify.runtime.compaction import HOOK_SCRIPT, recorder_command, settings_fragment
from tests.claude_log_fixtures import CONTENT, SESSION

TRANSCRIPT = f"/Users/dev/My Projects/work tree/.claude/projects/-wt/{SESSION}.jsonl"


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



# -- B9: the per-run settings file, and nowhere else ------------------------------------------


def test_the_recorders_reach_no_settings_file_an_interactive_session_loads(
        scaffold_factory, monkeypatch):
    """FR-008: a headless Claude run gets the recorders through `<run>/claude-settings.json`.
    `CLAUDE_SETTINGS`, `scaffold_extras` and the project's own settings files never carry
    them, because every interactive session in a scaffolded project loads those."""
    from dkify.agents import INTEGRATIONS
    from dkify.agents.claude import CLAUDE_SETTINGS, _build_claude_settings
    from dkify.runtime.invoke import build

    project = scaffold_factory()
    claude_dir = project / ".claude"
    before = {p: p.read_bytes() for p in claude_dir.glob("settings*.json")}
    assert before, "the scaffold writes .claude/settings.json"

    spec, argv, _run = build("claude", "dk-plan", project_root=project)
    for path, content in argv.prewrite.items():   # what `_execute_headless` does
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(content)

    run_dir = spec.result_path.absolute().parent
    assert list(argv.prewrite) == [str(run_dir / "claude-settings.json")]
    assert {p: p.read_bytes() for p in claude_dir.glob("settings*.json")} == before
    assert json.loads((run_dir / "claude-settings.json").read_text()) == settings_fragment(
        run_dir / "compaction-events.jsonl")
    # JSON escapes the script's newlines, so look for what a recorder entry must contain.
    for settings in (CLAUDE_SETTINGS, _build_claude_settings(project)):
        text = json.dumps(settings)
        assert "PreCompact" not in text and "compaction-events" not in text
    written = INTEGRATIONS["claude"]().scaffold_extras(project)
    for rel in written:
        if (project / rel).is_file():
            text = (project / rel).read_text()
            assert "PreCompact" not in text and "compaction-events" not in text, rel
    assert "--settings" in argv.argv and set(argv.env) == {"CLAUDE_CODE_DISABLE_AUTO_MEMORY"}
