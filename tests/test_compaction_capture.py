"""Compaction capture (017 US-2): the recorder hook, its per-run settings fragment, and the
reader that turns both into `Run.compactions`. [ZVAL] [LOUD] [TYPED] [PRIVY] [NOLOG] [NODUP]

The recorder is exercised the way Claude Code runs it: the fragment's command string through
`sh -c`, the hook payload on stdin, from a cwd that is not this repo. The reader's session
logs are built by `tests/claude_log_fixtures.py`, the same builder DKOSPLAT-87's tests use,
and read through the real `ClaudeIntegration.tool_calls`. Contract:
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

from dkify.runtime.compaction import (
    HOOK_SCRIPT,
    CompactionCapture,
    Dropped,
    count_rereads,
    read_compactions,
    recorder_command,
    settings_fragment,
)
from tests.claude_log_fixtures import CONTENT, SESSION, _bash, _claude_log, _read, compact_boundary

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


# -- B8: the reader -------------------------------------------------------------------------

STARTED = "2026-10-05T10:00:00+00:00"
ENDED = "2026-10-05T10:30:00+00:00"
CWD = "/work/wt/T001"


def _events_file(run_dir: Path, *lines) -> Path:
    """An events file as the recorder writes it; a `str` line is written raw (malformed)."""
    path = run_dir / "compaction-events.jsonl"
    path.write_text("".join((line if isinstance(line, str) else json.dumps(line)) + "\n"
                            for line in lines))
    return path


def _ev(name, at, **fields):
    return {"hook_event_name": name, **fields, "session_id": SESSION, "at": at}


def _record(session=SESSION):
    return {"run_id": "r1", "agent": "claude", "session_token": session,
            "started_at": STARTED, "ended_at": ENDED}


def _claude():
    from dkify.agents import INTEGRATIONS

    return INTEGRATIONS["claude"]()


def _at(minute):
    return f"2026-10-05T10:{minute:02d}:00.000Z"


def test_completed_compactions_not_attempts(run_dir):
    """Acceptance 5: two boundaries after the start, three PreCompacts (the first bailed).
    A boundary from before the run (a `--resume`d session) is not this run's."""
    log = _claude_log([], extra=[compact_boundary("2026-10-05T09:40:00.000Z", "auto", 1, 1),
                                 compact_boundary(_at(12), "auto", 150_000, 21_000),
                                 compact_boundary(_at(24), "manual", 90_000, 18_000)])
    events = _events_file(
        run_dir,
        _ev("PreCompact", "2026-10-05T10:05:00+00:00", trigger="auto", transcript_path=str(log)),
        _ev("PreCompact", "2026-10-05T10:11:00+00:00", trigger="auto", transcript_path=str(log)),
        _ev("PostCompact", "2026-10-05T10:12:00+00:00", trigger="auto", transcript_path=str(log)),
        _ev("SessionStart", "2026-10-05T10:12:01+00:00", source="compact",
            transcript_path=str(log)),
        _ev("PreCompact", "2026-10-05T10:23:00+00:00", trigger="manual", transcript_path=str(log)),
        _ev("SessionStart", "2026-10-05T10:24:01+00:00", source="compact",
            transcript_path=str(log)))

    capture = read_compactions(events, [], STARTED)

    assert capture == CompactionCapture(
        [{"at": "2026-10-05T10:12:00+00:00", "trigger": "auto", "tokens_before": 150_000,
          "tokens_after": 21_000, "rereads_after": None},
         {"at": "2026-10-05T10:24:00+00:00", "trigger": "manual", "tokens_before": 90_000,
          "tokens_after": 18_000, "rereads_after": None}],
        {"attempts": 3, "completed": 2, "source": "transcript"}, ())
    assert CONTENT not in json.dumps(capture)   # the summary text is never read [PRIVY]


def test_hooks_only_pairs_each_completion_with_the_trigger_before_it(run_dir):
    """The transcript a hook named is gone and no other was passed: the events stand in."""
    gone = str(run_dir / "gone" / f"{SESSION}.jsonl")
    events = _events_file(
        run_dir,
        _ev("PreCompact", "2026-10-05T10:05:00+00:00", trigger="auto", transcript_path=gone),
        _ev("PreCompact", "2026-10-05T10:06:00+00:00", trigger="manual", transcript_path=gone),
        _ev("PostCompact", "2026-10-05T10:07:00+00:00", trigger="manual"),
        _ev("SessionStart", "2026-10-05T10:07:01+00:00", source="compact"),
        _ev("SessionStart", "2026-10-05T10:08:00+00:00", source="resume"),  # not a compaction
        _ev("PreCompact", "2026-10-05T10:20:00+00:00", trigger="auto"),
        _ev("SessionStart", "2026-10-05T10:21:00+00:00", source="compact"))

    capture = read_compactions(events, [], STARTED)

    assert capture.compactions == [
        {"at": "2026-10-05T10:07:01+00:00", "trigger": "manual", "tokens_before": None,
         "tokens_after": None, "rereads_after": None},
        {"at": "2026-10-05T10:21:00+00:00", "trigger": "auto", "tokens_before": None,
         "tokens_after": None, "rereads_after": None}]
    assert capture.summary == {"attempts": 3, "completed": 2, "source": "hooks"}
    assert capture.dropped == ()


def test_a_bailed_attempt_alone_is_observed_none_not_unknown(run_dir):
    events = _events_file(run_dir, _ev("PreCompact", "2026-10-05T10:05:00+00:00", trigger="auto"))

    capture = read_compactions(events, [], STARTED)

    assert (capture.compactions, capture.summary) == (
        [], {"attempts": 1, "completed": 0, "source": "hooks"})


@pytest.mark.parametrize("events_content", [None, "", "\n"])
def test_nothing_observable_is_null_never_empty(run_dir, events_content):
    """FR-011: no hook event and no readable transcript. `[]` would read as "none"."""
    events = run_dir / "compaction-events.jsonl"
    if events_content is not None:
        events.write_text(events_content)

    capture = read_compactions(events, [run_dir / "missing.jsonl"], STARTED)

    assert capture == CompactionCapture(None, None, ())


def test_a_readable_transcript_with_no_boundary_is_empty_not_null():
    log = _claude_log([_read(f"{CWD}/a.py")])

    capture = read_compactions(None, [log], STARTED)

    assert (capture.compactions, capture.summary) == (
        [], {"attempts": 0, "completed": 0, "source": "transcript"})


def test_an_unreadable_named_transcript_falls_back_to_the_session_logs(run_dir):
    log = _claude_log([], extra=[compact_boundary(_at(12), "auto", 10, 5)])
    events = _events_file(run_dir, _ev("PreCompact", "2026-10-05T10:11:00+00:00", trigger="auto",
                                       transcript_path=str(run_dir / "gone.jsonl")))

    capture = read_compactions(events, [log], STARTED)

    assert capture.summary == {"attempts": 1, "completed": 1, "source": "transcript"}


def test_a_subagent_boundary_is_not_the_runs_compaction():
    sidechain = {**compact_boundary(_at(12), "auto", 10, 5), "isSidechain": True}
    log = _claude_log([], extra=[sidechain])

    assert read_compactions(None, [log], STARTED).compactions == []


def test_malformed_lines_are_dropped_by_number_and_never_crash(run_dir):
    """FR-014: every value validated; a bad line is reported by number, never by content."""
    events = _events_file(
        run_dir,
        f'{{"hook_event_name": "PreCompact", "trigger": "{CONTENT}',             # 1 bad JSON
        _ev("PreCompact", "2026-10-05T10:05:00+00:00", trigger=CONTENT),          # 2 trigger
        _ev("PreCompact", "2026-10-05T10:05:00", trigger="auto"),                 # 3 naive
        _ev("PreCompact", "2026-10-05T10:05:00+00:00", trigger="auto",
            transcript_path=7),                                                   # 4 not a str
        _ev(CONTENT, "2026-10-05T10:05:00+00:00", trigger="auto"),                # 5 event name
        '["not", "an", "object"]',                                                # 6
        _ev("SessionStart", "2026-10-05T10:06:00+00:00", source="compact"),       # 7 unpaired
        _ev("SessionStart", "2026-10-05T10:06:00+00:00", source=True),            # 8 source
        _ev("PreCompact", "2026-10-05T10:09:00+00:00", trigger="manual"),         # 9 valid
        _ev("SessionStart", "2026-10-05T10:10:00+00:00", source="compact"))       # 10 valid
    log = _claude_log([], extra=[
        compact_boundary(_at(12), "auto", "150000", 1),
        compact_boundary(_at(13), "auto", -1, 1),
        compact_boundary(_at(14), "auto", True, 1),
        compact_boundary("2026-10-05T10:15:00", "auto", 1, 1),
        compact_boundary(_at(16), CONTENT, 1, 1),
        compact_boundary(_at(17), "manual", None, 4_000),    # unknown pre-count: valid, null
    ])
    with log.open("a") as fh:
        fh.write('{"type": "system", "subtype": "compact_boundary", "timest')   # truncated

    hooks = read_compactions(events, [], STARTED)
    transcript = read_compactions(events, [log], STARTED)

    assert hooks.dropped == tuple(Dropped("events", n) for n in (1, 2, 3, 4, 5, 6, 8, 7))
    assert hooks.compactions == [{"at": "2026-10-05T10:10:00+00:00", "trigger": "manual",
                                  "tokens_before": None, "tokens_after": None,
                                  "rereads_after": None}]
    assert hooks.summary == {"attempts": 1, "completed": 1, "source": "hooks"}
    first = 2   # the queue entry and the prompt come first; no calls
    assert [d for d in transcript.dropped if d.file == "transcript"] == [
        Dropped("transcript", n) for n in (first + 1, first + 2, first + 3, first + 4,
                                           first + 5, first + 7)]
    assert transcript.compactions == [{"at": "2026-10-05T10:17:00+00:00", "trigger": "manual",
                                       "tokens_before": None, "tokens_after": 4_000,
                                       "rereads_after": None}]
    assert CONTENT not in json.dumps([hooks, transcript])


# -- B8: re-reads after a boundary (amendment X-2) -------------------------------------------


def _before_after(before, after, *, boundary=12):
    """Calls stamped either side of one boundary at 10:`boundary`."""
    return ([{**call, "at": _at(5)} for call in before]
            + [{**call, "at": _at(boundary + 3)} for call in after])


def test_rereads_after_counts_distinct_files_read_on_both_sides():
    """Acceptance 8a: a.py (Read) and b.py (`cat`) before; a.py twice at other ranges,
    b.py through `sed -n` and c.py after. `src/` is a Grep, never a read. -> 2."""
    grep = {"name": "Grep", "input": {"pattern": CONTENT, "path": "src/"}}
    calls = _before_after(
        [_read(f"{CWD}/a.py"), _bash("cat b.py"), grep],
        [_read(f"{CWD}/a.py", offset=40, limit=20), _read(f"{CWD}/a.py"),
         _bash("sed -n '1,9p' b.py"), _read(f"{CWD}/c.py")])
    _claude_log(calls, extra=[compact_boundary(_at(12), "auto", 150_000, 21_000)])
    capture = read_compactions(None, _claude().session_logs(SESSION), STARTED)

    counts = count_rereads(_claude(), _record(), Path(CWD),
                           [entry["at"] for entry in capture.compactions])

    assert counts == [2]
    assert all(type(n) is int for n in counts)   # only integers leave [PRIVY]


def test_rereads_after_two_boundaries_each_count_their_own_window():
    """Each boundary: files read in [start, B] that are read again in [B, end]."""
    calls = [{**_read(f"{CWD}/a.py"), "at": _at(5)},
             {**_read(f"{CWD}/b.py"), "at": _at(14)}, {**_read(f"{CWD}/a.py"), "at": _at(15)},
             {**_read(f"{CWD}/a.py"), "at": _at(25)}, {**_bash("head b.py"), "at": _at(26)}]
    _claude_log(calls, extra=[compact_boundary(_at(10), "auto", 1, 1),
                              compact_boundary(_at(20), "auto", 1, 1)])

    assert count_rereads(_claude(), _record(), Path(CWD), [_at(10), _at(20)]) == [1, 2]


def test_rereads_after_is_zero_when_nothing_was_read_before():
    """Acceptance 8b: a readable log that shows no re-read is 0, not null."""
    _claude_log(_before_after([], [_read(f"{CWD}/a.py")]),
                extra=[compact_boundary(_at(12), "auto", 1, 1)])

    assert count_rereads(_claude(), _record(), Path(CWD), [_at(12)]) == [0]


def test_rereads_after_is_null_when_the_tool_call_reader_is_unmeasured():
    """Acceptance 8b: no session token -> `Unmeasured` -> null for every entry, never 0."""
    _claude_log(_before_after([_read(f"{CWD}/a.py")], [_read(f"{CWD}/a.py")]))

    assert count_rereads(_claude(), _record(session=None), Path(CWD),
                         [_at(12), _at(20)]) == [None, None]


def test_rereads_after_is_null_when_the_agent_cannot_say():
    from dkify.agents.runtime import UnsupportedInvocation

    class NoLog:
        def tool_calls(self, record, project_root):
            raise UnsupportedInvocation("no tool-call record")

    assert count_rereads(NoLog(), _record(), Path(CWD), [_at(12)]) == [None]


def test_a_hooks_only_entry_is_null_without_a_call(run_dir):
    """Acceptance 8b: entries recovered from hook events alone carry no boundary time the
    session log can be split at, so the reader is never consulted."""
    class Refuses:
        def tool_calls(self, record, project_root):
            raise AssertionError("tool_calls consulted for a hooks-only entry")

    events = _events_file(run_dir,
                          _ev("PreCompact", "2026-10-05T10:05:00+00:00", trigger="auto"),
                          _ev("SessionStart", "2026-10-05T10:06:00+00:00", source="compact"))
    capture = read_compactions(events, [], STARTED)

    assert capture.summary["source"] == "hooks"
    assert [entry["rereads_after"] for entry in capture.compactions] == [None]
    assert count_rereads(Refuses(), _record(), Path(CWD), [None]) == [None]


def test_the_reader_has_no_tool_use_parser_of_its_own():
    """X-2 / [NODUP]: re-reads come from DKOSPLAT-87's `tool_calls` and `files_read`. A
    second parser of `assistant`/`tool_use` lines here could disagree with `score_run`."""
    import dkify.runtime.compaction as module

    tree = ast.parse(Path(module.__file__).read_text())
    strings = {node.value for node in ast.walk(tree)
               if isinstance(node, ast.Constant) and isinstance(node.value, str)}
    names = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}

    assert not {"tool_use", "assistant", "file_path"} & strings
    assert "_tool_paths" not in names


# -- B10: the run close (`_await_agent`) ------------------------------------------------------


class _Tx:
    """A transcript that keeps its events in memory."""

    def __init__(self):
        self.events = []

    def event(self, type_, **data):
        self.events.append((type_, data))


def _close(run_dir, *, session=SESSION, integration=None):
    """`_capture_compactions` on a run whose window is [STARTED, ENDED]."""
    from types import SimpleNamespace

    from dkify.ledger import Run
    from dkify.runtime.invoke import _capture_compactions

    run = Run(run_id="r1", command="dk-implement", agent="claude",
              started_at=datetime.fromisoformat(STARTED), ended_at=datetime.fromisoformat(ENDED),
              session_token=session)
    tx = _Tx()
    _capture_compactions(SimpleNamespace(result_path=run_dir / "result.json"), run, tx,
                         integration or _claude(), Path(CWD))
    return run, tx


def test_close_records_transcript_compactions_with_rereads_and_their_summary(run_dir):
    """FR-010, FR-012: the session log found by the run's session token is the source; each
    entry's `rereads_after` is the `count_rereads` integer over the record's window."""
    calls = _before_after([_read(f"{CWD}/a.py"), _bash("cat b.py")],
                          [_read(f"{CWD}/a.py"), _read(f"{CWD}/c.py")])
    _claude_log(calls, extra=[compact_boundary(_at(12), "auto", 150_000, 21_000)])
    _events_file(run_dir, _ev("PreCompact", "2026-10-05T10:11:00+00:00", trigger="auto"))

    run, tx = _close(run_dir)

    assert run.compactions == [{"at": "2026-10-05T10:12:00+00:00", "trigger": "auto",
                                "tokens_before": 150_000, "tokens_after": 21_000,
                                "rereads_after": 1}]
    assert run.result["compaction"] == {"attempts": 1, "completed": 1, "source": "transcript"}
    assert run.extensions == []
    assert tx.events == []
    assert CONTENT not in json.dumps(run.to_dict())   # only integers leave [PRIVY]


def test_close_from_hooks_alone_leaves_rereads_null(run_dir):
    """No session log (`session_logs` raises `Unmeasured`): the hook events stand in."""
    _events_file(run_dir,
                 _ev("PreCompact", "2026-10-05T10:05:00+00:00", trigger="manual"),
                 _ev("SessionStart", "2026-10-05T10:06:00+00:00", source="compact"))

    run, tx = _close(run_dir, session=None)

    assert run.compactions == [{"at": "2026-10-05T10:06:00+00:00", "trigger": "manual",
                                "tokens_before": None, "tokens_after": None,
                                "rereads_after": None}]
    assert run.result["compaction"] == {"attempts": 1, "completed": 1, "source": "hooks"}
    assert tx.events == []


def test_close_blind_is_null_with_an_unavailable_event(run_dir):
    """FR-011: no hook event, no readable transcript -> null, never [], and said so."""
    run, tx = _close(run_dir)

    assert run.compactions is None
    assert "compaction" not in run.result
    assert run.extensions == []
    assert [name for name, _ in tx.events] == ["compaction_capture_unavailable"]


def test_close_reports_each_dropped_line_by_number_only(run_dir):
    """FR-013, FR-014: one `compaction_event_dropped` per malformed line, no content."""
    _events_file(run_dir,
                 f'{{"hook_event_name": "PreCompact", "trigger": "{CONTENT}',
                 _ev("PreCompact", "2026-10-05T10:05:00+00:00", trigger=CONTENT),
                 _ev("PreCompact", "2026-10-05T10:09:00+00:00", trigger="auto"))

    run, tx = _close(run_dir, session=None)

    assert tx.events == [("compaction_event_dropped", {"file": "events", "line": 1}),
                         ("compaction_event_dropped", {"file": "events", "line": 2})]
    assert (run.compactions, run.result["compaction"]) == (
        [], {"attempts": 1, "completed": 0, "source": "hooks"})
    assert CONTENT not in json.dumps(tx.events)


def test_close_never_crashes_on_a_reader_error(run_dir, monkeypatch):
    """A bug in the reader is blindness, not a failed close: null + the unavailable event,
    naming the error's type and never its message. [NOLOG]"""
    import dkify.runtime.compaction as module

    def boom(*args, **kwargs):
        raise RuntimeError(CONTENT)

    monkeypatch.setattr(module, "read_compactions", boom)

    run, tx = _close(run_dir)

    assert run.compactions is None and "compaction" not in run.result
    assert tx.events == [("compaction_capture_unavailable",
                          {"reason": "reader_error", "error": "RuntimeError"})]


def test_close_never_crashes_when_the_reread_count_fails(run_dir, monkeypatch):
    import dkify.runtime.compaction as module

    _claude_log([], extra=[compact_boundary(_at(12), "auto", 1, 1)])
    monkeypatch.setattr(module, "count_rereads",
                        lambda *a, **k: (_ for _ in ()).throw(ValueError("x")))

    run, tx = _close(run_dir)

    assert run.compactions is None
    assert [name for name, _ in tx.events] == ["compaction_capture_unavailable"]


def test_close_of_an_agent_without_session_logs_stays_unknown_and_silent(run_dir):
    """Another agent has no recorder and no session log: null (unknown), no event."""
    class Codex:
        pass

    _events_file(run_dir, _ev("PreCompact", "2026-10-05T10:05:00+00:00", trigger="auto"))

    run, tx = _close(run_dir, integration=Codex())

    assert run.compactions is None and run.extensions == [] and tx.events == []


# -- B10 end to end: a headless run's recorder hooks reach the stored record ------------------


@pytest.fixture
def project(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from dkify.cli import app

    root = tmp_path / "my project"
    root.mkdir()
    subprocess.run(["git", "init", str(root)], capture_output=True)
    monkeypatch.chdir(root)
    result = CliRunner().invoke(app, ["init", "rt", "--ai", "claude", "--no-git"])
    assert result.exit_code == 0, result.output
    return root


def _stub_claude(project: Path, monkeypatch, payloads: list[dict]) -> None:
    """A `claude` that fires each payload through the recorder `--settings` registered for
    its event, as Claude Code does, then writes a done result beside the settings file (the
    run dir) and prints an envelope."""
    import stat

    from dkify.agents import INTEGRATIONS

    stub = project / "stub-claude"
    stub.write_text(f'''#!{sys.executable}
import json, os, subprocess, sys
argv = sys.argv[1:]
settings = argv[argv.index("--settings") + 1]
hooks = json.load(open(settings))["hooks"]
for payload in {payloads!r}:
    command = hooks[payload["hook_event_name"]][0]["hooks"][0]["command"]
    subprocess.run(["/bin/sh", "-c", command], input=json.dumps(payload).encode())
path = os.path.join(os.path.dirname(settings), "result.json")   # the run dir has a space
json.dump({{"ok": True, "outcome": "done", "summary": "stub"}}, open(path, "w"))
print(json.dumps({{"type": "result", "subtype": "success", "is_error": False,
                  "num_turns": 1, "result": "ok", "session_id": "{SESSION}",
                  "total_cost_usd": 0.0,
                  "usage": {{"input_tokens": 1, "output_tokens": 1}}}}))
''')
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(INTEGRATIONS["claude"], "cli_binary", property(lambda self: str(stub)))


def _transcript_events(project: Path, run_id: str) -> list[dict]:
    from dkify.ledger import Ledger

    path = Ledger(project).transcript_path(run_id)
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_a_headless_run_stores_the_compactions_its_hooks_recorded(project, monkeypatch):
    """Acceptance: the per-run recorders fire, the close reads them, the ledger keeps them.
    No session log exists, so the source is `hooks` and `rereads_after` is null."""
    from dkify.ledger import Ledger
    from dkify.runtime.invoke import run_headless

    _stub_claude(project, monkeypatch, [
        {"hook_event_name": "PreCompact", "trigger": "manual",
         "custom_instructions": CONTENT, "session_id": SESSION},
        {"hook_event_name": "SessionStart", "source": "compact", "session_id": SESSION}])

    done = run_headless("claude", "dk-plan", project_root=project)

    assert done.run.outcome == "done", done.run.error
    stored = Ledger(project).load(done.run.run_id)
    assert [(c["trigger"], c["tokens_before"], c["rereads_after"])
            for c in stored["compactions"]] == [("manual", None, None)]
    assert stored["result"]["compaction"] == {"attempts": 1, "completed": 1, "source": "hooks"}
    assert stored["extensions"] == []
    names = [e["type"] for e in _transcript_events(project, done.run.run_id)]
    assert "compaction_capture_unavailable" not in names
    assert CONTENT not in json.dumps(stored)


def test_a_headless_run_with_nothing_observable_is_null_and_says_so(project, monkeypatch):
    from dkify.ledger import Ledger
    from dkify.runtime.invoke import run_headless

    _stub_claude(project, monkeypatch, [])

    done = run_headless("claude", "dk-plan", project_root=project)

    assert done.run.outcome == "done", done.run.error
    stored = Ledger(project).load(done.run.run_id)
    assert stored["compactions"] is None
    assert "compaction" not in stored["result"]
    assert stored["extensions"] == []
    names = [e["type"] for e in _transcript_events(project, done.run.run_id)]
    assert names.index("compaction_capture_unavailable") < names.index("run_end")
