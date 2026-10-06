"""transcript: locate an attempt's transcript file and sum its usage once per message (FR-004–FR-007, FR-009). [NOLOG]

Every case reads the structure-only fixtures under tests/fixtures/transcripts/<case>/projects
(pointed at through CLAUDE_CONFIG_DIR); nothing here reads the real ~/.claude.
"""

from __future__ import annotations

import builtins
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from run_usage import transcript  # noqa: E402

FIXTURES = REPO / "tests/fixtures/transcripts"
EXPECTED = json.loads((FIXTURES / "expected.json").read_text())
CASES = sorted(EXPECTED)
SUBAGENT_CASES = [c for c in CASES if EXPECTED[c]["context"] == "subagent"]
MAIN_CASES = [c for c in CASES if EXPECTED[c]["context"] == "session"]
# The task whose verify call each case holds (README "Cases" / "Planted parts").
TASKS = {
    "2.1.288-worker": "T002",
    "2.1.289-context-mode": "T900",
    "2.1.289-context-mode-failed": "T900",
    "2.1.290-plain": "T900",
    "2.1.290-subagent-compaction": "T900",
}
CANARY = "CANARY-7f3a9e"
BUCKETS = ("prompt", "completion", "thinking", "cache_read", "cache_write")


def _root(case: str) -> Path:
    return transcript.projects_root({"CLAUDE_CONFIG_DIR": str(FIXTURES / case)})


def _attempt(case: str) -> dict:
    """A dkify attempt line for the case: `ts` in dkify's `+0000` form plus `duration_ms`."""
    w = EXPECTED[case]["window"]
    start, end = transcript.parse_ts(w["started_at"]), transcript.parse_ts(w["ended_at"])
    return {
        "schema": "dk.task-attempt.v1",
        "ts": end.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "task": TASKS[case],
        "duration_ms": int((end - start).total_seconds() * 1000),
        "agent": "claude",
        "agent_session_id": EXPECTED[case]["session_id"],
    }


def _window(case: str):
    return transcript.attempt_window(_attempt(case))


def _locate(case: str, opener=open):
    main, subagents = transcript.session_files(_root(case), EXPECTED[case]["session_id"])
    return transcript.find_verify_file(main + subagents, TASKS[case], _window(case), opener)


def _measure(case: str, opener=open):
    path, context = _locate(case, opener)
    lines = transcript.read_lines(path, opener)
    return path, context, transcript.usage(lines, _window(case), main=context == "session")


def _per_line(lines: list[dict], window, *, main: bool) -> dict:
    """The planted violation: every usage line summed, the same message counted once per line."""
    sums = dict.fromkeys(BUCKETS, 0)
    lines_counted = 0
    for line in lines:
        message = line.get("message")
        if line.get("type") != "assistant" or not isinstance(message, dict):
            continue
        if not isinstance(message.get("usage"), dict) or not message.get("id"):
            continue
        if main and line.get("isSidechain") is True:
            continue
        ts = transcript.parse_ts(line.get("timestamp"))
        if ts is None or not window[0] <= ts <= window[1]:
            continue
        u = message["usage"]
        thinking = (u.get("output_tokens_details") or {}).get("thinking_tokens", 0)
        sums["prompt"] += u["input_tokens"]
        sums["cache_read"] += u["cache_read_input_tokens"]
        sums["cache_write"] += u["cache_creation_input_tokens"]
        sums["thinking"] += thinking
        sums["completion"] += u["output_tokens"] - thinking
        lines_counted += 1
    return {"messages": lines_counted, "tokens": sums}


def test_every_fixture_case_names_its_task():
    assert set(TASKS) == set(EXPECTED)
    assert SUBAGENT_CASES and MAIN_CASES


# ---------- where transcripts live ----------

def test_projects_root_honours_claude_config_dir(monkeypatch, tmp_path):
    assert transcript.projects_root({"CLAUDE_CONFIG_DIR": "/cfg"}) == Path("/cfg/projects")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert transcript.projects_root({}) == tmp_path / ".claude" / "projects"
    assert transcript.projects_root({"CLAUDE_CONFIG_DIR": ""}) == tmp_path / ".claude" / "projects"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(FIXTURES / "2.1.290-plain"))
    assert transcript.projects_root() == FIXTURES / "2.1.290-plain" / "projects"
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    assert transcript.projects_root() == tmp_path / ".claude" / "projects"


@pytest.mark.parametrize("case", CASES)
def test_session_files_lists_the_sessions_files_and_nothing_else(case):
    main, subagents = transcript.session_files(_root(case), EXPECTED[case]["session_id"])
    listed = [str(p.relative_to(FIXTURES / case)) for p in main + subagents]
    assert listed == [f for f in EXPECTED[case]["files"] if f.endswith(".jsonl")]
    assert all(p.parent.name == "subagents" for p in subagents)


def test_session_files_opens_nothing(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("session_files opened a file")

    monkeypatch.setattr(builtins, "open", refuse)
    monkeypatch.setattr(Path, "open", refuse)
    main, subagents = transcript.session_files(_root("2.1.288-worker"), EXPECTED["2.1.288-worker"]["session_id"])
    assert len(main) == 1 and len(subagents) == 1


@pytest.mark.parametrize("bad", ["../x", "a b", "", "*", "a/b", "x.jsonl", "..", "a\nb", None])
def test_a_malformed_session_id_is_never_globbed(bad, monkeypatch):
    def refuse(self, pattern):
        raise AssertionError(f"globbed with {pattern!r}")

    monkeypatch.setattr(Path, "glob", refuse)
    assert transcript.session_files(_root("2.1.288-worker"), bad) == ([], [])


def test_an_unknown_session_finds_nothing():
    assert transcript.session_files(_root("2.1.290-plain"), "00000000-0000-4000-8000-0000000000ff") == ([], [])
    assert transcript.session_files(FIXTURES / "no-such-case" / "projects", EXPECTED["2.1.290-plain"]["session_id"]) == ([], [])


# ---------- the expected answers ----------

@pytest.mark.parametrize("case", CASES)
def test_the_attempt_window_is_the_cases_window(case):
    start, end = _window(case)
    w = EXPECTED[case]["window"]
    assert start == transcript.parse_ts(w["started_at"])
    assert end == transcript.parse_ts(w["ended_at"])


@pytest.mark.parametrize("case", CASES)
def test_the_verify_call_names_the_file_and_its_context(case):
    path, context = _locate(case)
    assert str(path.relative_to(FIXTURES / case)) == EXPECTED[case]["verify_file"]
    assert context == EXPECTED[case]["context"]


@pytest.mark.parametrize("case", CASES)
def test_usage_reproduces_the_hand_computed_answers(case):
    e = EXPECTED[case]
    _, _, got = _measure(case)
    assert got["messages"] == e["messages"]
    assert got["tokens"] == e["tokens"]
    assert list(got["tokens"]) == list(BUCKETS)
    assert got["model_id"] == e["model_id"]
    assert got["claude_version"] == e["claude_version"]
    assert got["model_id"] in got["models"] and got["models"] == sorted(set(got["models"]))


def test_a_message_without_thinking_tokens_nulls_the_thinking_bucket_only():
    _, _, got = _measure("2.1.290-subagent-compaction")
    assert got["tokens"]["thinking"] is None
    assert all(isinstance(got["tokens"][b], int) for b in BUCKETS if b != "thinking")


# ---------- planted violations ----------

@pytest.mark.parametrize("case", CASES)
def test_planted_per_line_sum_overcounts_and_fails(case):
    """Summing per line (not once per message id) gives the fixture's per-line number, never the answer."""
    e = EXPECTED[case]
    path, context = _locate(case)
    naive = _per_line(transcript.read_lines(path), _window(case), main=context == "session")
    assert naive["tokens"]["cache_read"] == e["per_line_cache_read"]
    assert naive["tokens"]["cache_read"] != e["tokens"]["cache_read"]
    assert naive["messages"] != e["messages"]
    assert naive["tokens"] != e["tokens"]


@pytest.mark.parametrize("case", SUBAGENT_CASES)
def test_planted_global_sidechain_skip_zeroes_a_subagent_attempt(case):
    """3.0's global sidechain skip would measure nothing in a subagent file: scope is the file."""
    path, context = _locate(case)
    assert context == "subagent"
    lines = transcript.read_lines(path)
    assert lines and all(line.get("isSidechain") is True for line in lines if "isSidechain" in line)
    skipped = transcript.usage(lines, _window(case), main=True)
    assert skipped["messages"] == 0
    assert skipped["tokens"] == dict.fromkeys(BUCKETS)
    kept = transcript.usage(lines, _window(case), main=False)
    assert kept["messages"] == EXPECTED[case]["messages"]


@pytest.mark.parametrize("case", MAIN_CASES)
def test_a_main_file_skips_its_sidechain_lines(case):
    """Each main-file case holds one planted inline sidechain message; counting it is wrong."""
    path, _ = _locate(case)
    lines = transcript.read_lines(path)
    unskipped = transcript.usage(lines, _window(case), main=False)
    assert unskipped["messages"] == EXPECTED[case]["messages"] + 1
    assert unskipped["tokens"] != EXPECTED[case]["tokens"]


# ---------- buckets: unknown is null, never 0 ----------

def _line(mid: str, ts: str = "2026-10-06T05:05:00Z", *, model: str = "m-a", version: str = "2.1.290",
          sidechain: bool = False, **usage) -> dict:
    base = {"input_tokens": 1, "cache_read_input_tokens": 10, "cache_creation_input_tokens": 100,
            "output_tokens": 50, "output_tokens_details": {"thinking_tokens": 5}}
    base.update(usage)
    base = {k: v for k, v in base.items() if v is not _DROP}
    return {"type": "assistant", "timestamp": ts, "isSidechain": sidechain, "version": version,
            "message": {"id": mid, "model": model, "role": "assistant", "usage": base,
                        "content": [{"type": "text"}]}}


_DROP = object()
WINDOW = (datetime(2026, 10, 6, 5, 0, tzinfo=timezone.utc), datetime(2026, 10, 6, 5, 10, tzinfo=timezone.utc))


def test_two_whole_messages_sum_into_five_disjoint_buckets():
    got = transcript.usage([_line("m1"), _line("m2", output_tokens=70)], WINDOW, main=True)
    assert got["messages"] == 2
    assert got["tokens"] == {"prompt": 2, "completion": 45 + 65, "thinking": 10, "cache_read": 20, "cache_write": 200}


def test_a_message_missing_one_bucket_nulls_that_bucket_only():
    got = transcript.usage([_line("m1"), _line("m2", cache_creation_input_tokens=_DROP)], WINDOW, main=True)
    assert got["tokens"]["cache_write"] is None
    assert got["tokens"] == {"prompt": 2, "completion": 90, "thinking": 10, "cache_read": 20, "cache_write": None}


@pytest.mark.parametrize("bad", [True, False, -1, 1.0, "3", None, [1]])
def test_a_value_that_is_not_a_count_is_null_never_coerced(bad):
    got = transcript.usage([_line("m1"), _line("m2", input_tokens=bad)], WINDOW, main=True)
    assert got["tokens"]["prompt"] is None
    assert got["tokens"]["cache_read"] == 20


def test_thinking_above_output_keeps_the_whole_output_as_completion():
    got = transcript.usage([_line("m1"), _line("m2", output_tokens=40, output_tokens_details={"thinking_tokens": 41})],
                           WINDOW, main=True)
    assert got["tokens"]["completion"] == 45 + 40
    assert got["tokens"]["thinking"] is None


@pytest.mark.parametrize("details", [_DROP, {}, {"thinking_tokens": None}, {"thinking_tokens": True},
                                     {"thinking_tokens": -1}, "x"])
def test_unknown_thinking_keeps_the_whole_output_as_completion(details):
    got = transcript.usage([_line("m1", output_tokens_details=details)], WINDOW, main=True)
    assert got["tokens"]["completion"] == 50
    assert got["tokens"]["thinking"] is None


def test_an_unknown_output_nulls_completion_and_thinking():
    got = transcript.usage([_line("m1", output_tokens=_DROP)], WINDOW, main=True)
    assert got["tokens"]["completion"] is None and got["tokens"]["thinking"] is None
    assert got["tokens"]["prompt"] == 1


def test_one_usage_per_message_id_the_last_line_written():
    lines = [_line("m1", output_tokens=8, output_tokens_details=_DROP),
             _line("m2", "2026-10-06T05:06:00Z"),
             _line("m1", "2026-10-06T05:05:01Z", output_tokens=140, output_tokens_details={"thinking_tokens": 30})]
    got = transcript.usage(lines, WINDOW, main=True)
    assert got["messages"] == 2
    assert got["tokens"]["completion"] == 110 + 45
    assert got["tokens"]["thinking"] == 35


def test_the_window_is_inclusive_and_bounds_every_line():
    lines = [_line("start", "2026-10-06T05:00:00Z"), _line("end", "2026-10-06T07:10:00+02:00"),
             _line("before", "2026-10-06T04:59:59.999Z"), _line("after", "2026-10-06T05:10:00.001Z"),
             _line("no-ts", None), _line("bad-ts", "soon")]
    got = transcript.usage(lines, WINDOW, main=True)
    assert got["messages"] == 2
    assert got["tokens"]["prompt"] == 2


def test_lines_that_carry_no_api_message_are_not_counted():
    no_id = _line("x")
    no_id["message"].pop("id")
    no_usage = _line("y")
    no_usage["message"]["usage"] = "n/a"
    user = _line("z")
    user["type"] = "user"
    lines = [no_id, no_usage, user, {"type": "assistant", "timestamp": "2026-10-06T05:05:00Z", "message": "x"}]
    assert transcript.usage(lines, WINDOW, main=False)["messages"] == 0


def test_main_skips_sidechain_lines_and_a_subagent_file_counts_them():
    lines = [_line("m1"), _line("m2", sidechain=True)]
    assert transcript.usage(lines, WINDOW, main=True)["messages"] == 1
    assert transcript.usage(lines, WINDOW, main=False)["messages"] == 2


def test_zero_counted_messages_is_unknown_not_zero():
    got = transcript.usage([_line("m1", "2026-10-06T06:00:00Z")], WINDOW, main=True)
    assert got == {"messages": 0, "tokens": dict.fromkeys(BUCKETS), "model_id": None, "models": [],
                   "claude_version": None}


def test_model_id_has_the_most_output_and_version_is_the_last_counted_lines():
    lines = [_line("m1", model="m-b", output_tokens=300, version="2.1.289"),
             _line("m2", "2026-10-06T05:06:00Z", model="m-a", output_tokens=200),
             _line("m3", "2026-10-06T05:07:00Z", model="m-a", output_tokens=200, version="2.1.291"),
             _line("m4", "2026-10-06T05:08:00Z", model="m-c", version="2.1.299", sidechain=True)]
    got = transcript.usage(lines, WINDOW, main=True)
    assert got["model_id"] == "m-a"
    assert got["models"] == ["m-a", "m-b"]
    assert got["claude_version"] == "2.1.291"
    tie = transcript.usage([_line("m1", model="m-z"), _line("m2", model="m-y")], WINDOW, main=True)
    assert tie["model_id"] == "m-y"


# ---------- locating the verify call ----------

def _bash(mid: str, ts: str, command: str, *, name: str = "Bash", sidechain: bool = False) -> dict:
    line = _line(mid, ts, sidechain=sidechain)
    line["message"]["content"] = [{"type": "tool_use", "id": f"tu_{mid}", "name": name,
                                   "input": {"command": command}}]
    return line


def _write(path: Path, lines: list) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join((json.dumps(x) if not isinstance(x, str) else x) + "\n" for x in lines))
    return path


def _tree(tmp_path: Path, main_lines: list, agent_lines: list) -> tuple[list[Path], list[Path]]:
    root = tmp_path / "cfg" / "projects"
    _write(root / "-repo" / "s1.jsonl", main_lines)
    _write(root / "-repo" / "s1" / "subagents" / "agent-a1.jsonl", agent_lines)
    _write(root / "-repo" / "s1" / "subagents" / "agent-a1.meta.json", [{"agentType": "dk-worker"}])
    return transcript.session_files(transcript.projects_root({"CLAUDE_CONFIG_DIR": str(tmp_path / "cfg")}), "s1")


def test_the_latest_call_in_the_window_wins_across_files(tmp_path):
    main, subagents = _tree(
        tmp_path,
        [_bash("m1", "2026-10-06T05:02:00Z", "cd /w && dk task verify T1"),
         _bash("m2", "2026-10-06T05:08:00Z", "dk task verify T1", sidechain=True)],
        [_bash("a1", "2026-10-06T05:04:00Z", "dkify task abandon T1 --reason x")],
    )
    assert len(subagents) == 1
    path, context = transcript.find_verify_file(main + subagents, "T1", WINDOW)
    assert (path, context) == (subagents[0], "subagent")
    path, context = transcript.find_verify_file(main, "T1", WINDOW)
    assert (path, context) == (main[0], "session")


def test_only_the_tasks_own_verify_or_abandon_shell_call_counts(tmp_path):
    main, subagents = _tree(
        tmp_path,
        [_bash("m1", "2026-10-06T05:02:00Z", "dk task begin T1"),
         _bash("m2", "2026-10-06T05:03:00Z", "dk task verify T10"),
         _bash("m3", "2026-10-06T05:04:00Z", "dk task verify T1", name="mcp__x__ctx_execute"),
         _bash("m4", "2026-10-06T06:04:00Z", "dk task verify T1")],
        [],
    )
    files = main + subagents
    assert transcript.find_verify_file(files, "T1", WINDOW) is None
    assert transcript.find_verify_file(files, "t10", WINDOW) == (main[0], "session")
    assert transcript.find_verify_file(files, "T1", (WINDOW[0], WINDOW[1] + timedelta(hours=1))) == (main[0], "session")
    assert transcript.find_verify_file(files, "", WINDOW) is None


@pytest.mark.parametrize("case", CASES)
def test_the_task_id_is_matched_case_insensitively_and_whole(case):
    main, subagents = transcript.session_files(_root(case), EXPECTED[case]["session_id"])
    files = main + subagents
    assert transcript.find_verify_file(files, TASKS[case].lower(), _window(case)) == _locate(case)
    assert transcript.find_verify_file(files, TASKS[case][:-1], _window(case)) is None


def test_an_unreadable_file_cannot_hold_the_call(tmp_path):
    main, subagents = _tree(tmp_path, [], [_bash("a1", "2026-10-06T05:04:00Z", "dk task verify T1")])
    files = [tmp_path / "gone.jsonl", *main, *subagents]
    assert transcript.find_verify_file(files, "T1", WINDOW) == (subagents[0], "subagent")


# ---------- reading lines ----------

def test_read_lines_skips_torn_and_non_object_lines(tmp_path):
    path = tmp_path / "t.jsonl"
    path.write_bytes(b'{"type": "user"}\n\n{"type": "assist\n[1, 2]\n"x"\nnot json\n{"type": "a\xff"}\n'
                     b'{"type": "assistant"}')
    assert transcript.read_lines(path) == [{"type": "user"}, {"type": "a�"}, {"type": "assistant"}]
    with pytest.raises(OSError):
        transcript.read_lines(tmp_path / "missing.jsonl")


# ---------- the decoy session and the canary ----------

def test_the_decoy_session_is_never_opened():
    case = "2.1.288-worker"
    decoy = {(FIXTURES / case / rel).resolve() for rel in EXPECTED[case]["decoy"]["must_never_be_opened"]}
    assert all(p.exists() for p in decoy)
    opened: list[Path] = []

    def recording(path, *args, **kwargs):
        opened.append(Path(path).resolve())
        return open(path, *args, **kwargs)

    path, context, got = _measure(case, recording)
    assert got["messages"] == EXPECTED[case]["messages"]
    assert path.resolve() in opened
    assert opened and not decoy & set(opened)
    assert all(EXPECTED[case]["session_id"] in str(p) for p in opened)


@pytest.mark.parametrize("case", CASES)
def test_the_canary_never_reaches_a_result(case):
    path, context = _locate(case)
    raw = path.read_text()
    assert CANARY in raw  # the fixture does carry it
    lines = transcript.read_lines(path)
    for main in (True, False):
        assert CANARY not in repr(transcript.usage(lines, _window(case), main=main))
    assert CANARY not in repr(_locate(case))
    assert CANARY not in repr(transcript.session_files(_root(case), EXPECTED[case]["session_id"]))


# ---------- timestamps and the window ----------

def test_parse_ts_reads_every_offset_form_as_one_instant():
    want = datetime(2026, 10, 6, 5, 12, 44, tzinfo=timezone.utc)
    for value in ("2026-10-06T05:12:44+0000", "2026-10-06T05:12:44Z", "2026-10-06T05:12:44+00:00",
                  "2026-10-06T05:12:44", "2026-10-06T07:12:44+0200", "2026-10-06T00:12:44-05:00"):
        got = transcript.parse_ts(value)
        assert got == want, value
        assert got.tzinfo is not None
    assert transcript.parse_ts("2026-10-06T05:12:44").utcoffset() == timedelta(0)
    assert transcript.parse_ts("2026-10-06T17:04:20.575Z") == datetime(2026, 10, 6, 17, 4, 20, 575000, tzinfo=timezone.utc)
    assert transcript.parse_ts("2026-10-06T17:04:20.1234567Z").microsecond == 123456


@pytest.mark.parametrize("garbage", ["", "yesterday", "2026-10-06", "2026-13-01T00:00:00Z",
                                     "2026-10-06T05:12:44+2500", "2026-10-06T05:12:44 +0000",
                                     "2026-10-06T25:00:00Z", None, 1759727564, ["2026-10-06T05:12:44Z"]])
def test_parse_ts_refuses_anything_else(garbage):
    assert transcript.parse_ts(garbage) is None


def test_attempt_window_from_a_dkify_attempt_line():
    attempt = {"schema": "dk.task-attempt.v1", "ts": "2026-10-06T05:12:44+0000", "task": "T052",
               "run_id": "20261006T050044-5ebba2", "duration_ms": 717_000, "outcome": "done"}
    start, end = transcript.attempt_window(attempt)
    assert end == datetime(2026, 10, 6, 5, 12, 44, tzinfo=timezone.utc)
    assert start == datetime(2026, 10, 6, 5, 0, 47, tzinfo=timezone.utc)
    assert transcript.attempt_window({**attempt, "duration_ms": 0}) == (end, end)
    assert transcript.attempt_window({**attempt, "ts": "2026-10-06T07:12:44+0200"}) == (start, end)


@pytest.mark.parametrize("change", [{"ts": None}, {"ts": "later"}, {"duration_ms": None}, {"duration_ms": -1},
                                    {"duration_ms": True}, {"duration_ms": 1.5}, {"duration_ms": "717000"}])
def test_attempt_window_is_none_without_a_usable_ts_and_duration(change):
    attempt = {"ts": "2026-10-06T05:12:44+0000", "duration_ms": 717_000, **change}
    assert transcript.attempt_window(attempt) is None
    assert transcript.attempt_window({k: v for k, v in attempt.items() if v is not None}) is None


def test_unmeasured_reasons_are_the_closed_list():
    assert transcript.UNMEASURED == ("no-session-id", "transcript-missing", "verify-call-not-found", "window-empty")
    assert transcript.SESSION_ID.fullmatch(EXPECTED["2.1.288-worker"]["session_id"])
