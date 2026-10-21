"""transcript: locate an attempt's transcript file and sum its usage once per message (FR-004–FR-007, FR-009). [NOLOG]

Every case reads the structure-only fixtures under tests/fixtures/transcripts/<case>/projects
(pointed at through CLAUDE_CONFIG_DIR); nothing here reads the real ~/.claude.
"""

from __future__ import annotations

import builtins
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from dkify import usage as transcript  # transcript accounting lives in the packaged usage module (#615)

REPO = Path(__file__).resolve().parents[2]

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


# ---------- compactions and re-reads (FR-008) ----------

COMPACTION_CASES = [c for c in CASES if EXPECTED[c]["compactions"]]


def _case_lines(case: str):
    path, context = _locate(case)
    return transcript.read_lines(path), context == "session"


def _instants(entries: list[dict]) -> list[dict]:
    return [{**e, "at": transcript.parse_ts(e["at"])} for e in entries]


def _per_read_count(calls, boundary) -> int:
    """The planted violation: one per read call after the boundary on a file read before it."""
    before = transcript.files_read(c for t, c in calls if t <= boundary)
    return sum(
        1 for t, c in calls if t > boundary
        for f in transcript.files_read([c]) if f in before
    )


@pytest.mark.parametrize("case", CASES)
def test_measure_compactions_reproduces_the_expected_compactions(case):
    lines, main = _case_lines(case)
    got = transcript.measure_compactions(lines, _window(case), main=main)
    assert _instants(got) == _instants(EXPECTED[case]["compactions"])
    for entry in got:
        assert transcript.parse_ts(entry["at"]).utcoffset() == timedelta(0)
    if not EXPECTED[case]["compactions"]:
        assert got == []


@pytest.mark.parametrize("case", COMPACTION_CASES)
def test_rereads_count_distinct_files_not_reads(case):
    """The fixture discriminates per distinct path from per read: a is read twice after the boundary."""
    lines, main = _case_lines(case)
    calls = transcript.tool_calls(lines, _window(case), main=main)
    (entry,) = EXPECTED[case]["compactions"]
    boundary = transcript.parse_ts(entry["at"])
    per_read = _per_read_count(calls, boundary)
    assert per_read != entry["rereads_after"]
    assert per_read > entry["rereads_after"]
    assert transcript.rereads(calls, [boundary]) == [entry["rereads_after"]]


@pytest.mark.parametrize("case", COMPACTION_CASES)
def test_rereads_counts_each_boundary_and_a_boundary_with_no_later_reads_is_zero(case):
    lines, main = _case_lines(case)
    calls = transcript.tool_calls(lines, _window(case), main=main)
    late = max(t for t, _ in calls) + timedelta(seconds=1)
    early = min(t for t, _ in calls) - timedelta(seconds=1)
    assert transcript.rereads(calls, [late, early]) == [0, 0]


def _boundary(**over) -> dict:
    line = {
        "type": "system", "subtype": "compact_boundary", "timestamp": "2026-10-06T10:00:30Z",
        "compactMetadata": {"trigger": "auto", "preTokens": 100, "postTokens": 10},
    }
    line.update(over)
    return line


WIN = (datetime(2026, 10, 6, 10, 0, 0, tzinfo=timezone.utc), datetime(2026, 10, 6, 10, 5, 0, tzinfo=timezone.utc))


def test_a_subagent_boundary_counts_in_a_subagent_file_and_drops_from_a_main_file():
    lines = [_boundary(isSidechain=True)]
    assert len(transcript.compactions(lines, WIN, main=False)) == 1
    assert transcript.compactions(lines, WIN, main=True) == []
    assert transcript.measure_compactions(lines, WIN, main=False)[0]["rereads_after"] == 0
    assert transcript.measure_compactions(lines, WIN, main=True) == []


def test_the_subagent_fixture_boundary_survives_scope_is_the_file():
    lines, main = _case_lines("2.1.290-subagent-compaction")
    assert main is False
    assert len(transcript.compactions(lines, _window("2.1.290-subagent-compaction"), main=False)) == 1
    assert transcript.compactions(lines, _window("2.1.290-subagent-compaction"), main=True) == []


@pytest.mark.parametrize("bad", [
    _boundary(timestamp="2026-10-06T10:00:30"),
    _boundary(timestamp=None),
    _boundary(timestamp=12),
    _boundary(timestamp="garbage"),
    _boundary(compactMetadata={"trigger": "sometimes", "preTokens": 100, "postTokens": 10}),
    _boundary(compactMetadata={"preTokens": 100, "postTokens": 10}),
    _boundary(compactMetadata={"trigger": "auto", "preTokens": True, "postTokens": 10}),
    _boundary(compactMetadata={"trigger": "auto", "preTokens": 100, "postTokens": False}),
    _boundary(compactMetadata={"trigger": "auto", "preTokens": -1, "postTokens": 10}),
    _boundary(compactMetadata={"trigger": "auto", "preTokens": 100}),
    _boundary(compactMetadata={"trigger": "auto", "preTokens": "100", "postTokens": 10}),
    _boundary(compactMetadata="x"),
    {k: v for k, v in _boundary().items() if k != "compactMetadata"},
    _boundary(timestamp="2026-10-06T09:00:00Z"),
])
def test_an_invalid_or_out_of_window_boundary_is_dropped_not_raised(bad):
    assert transcript.compactions([bad], WIN, main=True) == []
    assert transcript.measure_compactions([bad], WIN, main=False) == []


def test_boundaries_come_back_in_time_order_with_a_valid_one_kept_among_invalid():
    late = _boundary(timestamp="2026-10-06T10:04:00+00:00")
    early = _boundary(timestamp="2026-10-06T10:01:00Z", compactMetadata={"trigger": "manual", "preTokens": 5, "postTokens": 1})
    got = transcript.compactions([late, _boundary(timestamp="nope"), early], WIN, main=True)
    assert [e["trigger"] for e in got] == ["manual", "auto"]


def _read_line(ts: str, tool_id: str, name: str, inp: dict, **extra) -> dict:
    return {"type": "assistant", "timestamp": ts, "cwd": "/repo",
            "message": {"id": "m" + tool_id, "content": [{"type": "tool_use", "id": tool_id, "name": name, "input": inp}]},
            **extra}


def test_tool_calls_reads_the_read_tool_the_shell_and_other_tools_once_per_id():
    lines = [
        _read_line("2026-10-06T10:00:01Z", "t1", "Read", {"file_path": "/repo/a.py", "offset": 5, "limit": 3}),
        _read_line("2026-10-06T10:00:02Z", "t1", "Read", {"file_path": "/repo/a.py"}),  # same id: once
        _read_line("2026-10-06T10:00:03Z", "t2", "NotebookRead", {"notebook_path": "/repo/n.ipynb"}),
        _read_line("2026-10-06T10:00:04Z", "t3", "Bash", {"command": "cat b.py"}),
        _read_line("2026-10-06T10:00:05Z", "t4", "Bash", {"command": "npm test"}),
        _read_line("2026-10-06T10:00:06Z", "t5", "Edit", {"file_path": "/repo/z.py"}),
        _read_line("2026-10-06T10:00:07Z", "t6", "Read", {"file_path": "/repo/s.py"}, isSidechain=True),
        _read_line("2026-10-06T09:00:00Z", "t7", "Read", {"file_path": "/repo/old.py"}),  # before the window
    ]
    calls = [c for _, c in transcript.tool_calls(lines, WIN, main=True)]
    assert [c.name for c in calls] == ["Read", "NotebookRead", "Bash", "Bash", "Edit"]
    assert calls[0].read == "/repo/a.py" and calls[0].span == (5, 7)
    assert calls[1].read == "/repo/n.ipynb"
    assert calls[2].shell and calls[2].shell_reads == (("/repo/b.py", None),) and calls[2].classified
    assert calls[3].shell and not calls[3].shell_reads and not calls[3].classified
    assert calls[4].read is None and not calls[4].shell
    sub = [c.read for _, c in transcript.tool_calls(lines, WIN, main=False) if c.read]
    assert "/repo/s.py" in sub


def test_rereads_counts_a_shell_read_and_a_read_tool_call_as_the_same_file():
    ts = lambda s: datetime(2026, 10, 6, 10, 0, s, tzinfo=timezone.utc)  # noqa: E731
    calls = [
        (ts(1), transcript.ToolCall("Read", read="/repo/a.py")),
        (ts(2), transcript.ToolCall("Bash", shell=True, shell_partial=("/repo/b.py",))),
        (ts(4), transcript.ToolCall("Bash", shell=True, shell_reads=(("/repo/a.py", None),))),
        (ts(5), transcript.ToolCall("Read", read="/repo/a.py")),
        (ts(6), transcript.ToolCall("Bash", shell=True, shell_partial=("/repo/b.py",))),
    ]
    assert transcript.rereads(calls, [ts(3)]) == [2]
    assert transcript.rereads([], [ts(3)]) == [0]


@pytest.mark.parametrize("case", CASES)
def test_the_canary_never_reaches_a_compaction_record(case):
    lines, main = _case_lines(case)
    assert CANARY not in repr(transcript.measure_compactions(lines, _window(case), main=main))
    assert CANARY not in repr(transcript.compactions(lines, _window(case), main=main))


# --- cohort (FR-012, contract rule 8) ---------------------------------------------------------

COHORT_CASES = {
    "2.1.289-context-mode": "loaded",
    "2.1.289-context-mode-failed": "failed",
    "2.1.290-plain": "absent",
    "2.1.288-worker": "absent",
}
CM_EXT = {"name": "context-mode", "version": "1.0.169", "patch_sha": None}


def _request(arm: str = "on") -> dict:
    return {"schema": "dk.context-mode-request.v1", "arm": arm, "version": "1.0.169", "patch_sha": None}


def _main(case: str) -> list[dict]:
    sid = EXPECTED[case]["session_id"]
    return transcript.read_lines(transcript.session_files(_root(case), sid)[0][0])


def _delta(added=(), failed=None) -> dict:
    attachment = {"type": "deferred_tools_delta", "addedNames": list(added)}
    if failed is not None:
        attachment["failedMcpServers"] = failed
    return {"type": "attachment", "attachment": attachment}


@pytest.mark.parametrize("case", sorted(COHORT_CASES))
def test_load_state_of_fixture_cases(case):
    assert transcript.load_state(_main(case)) == COHORT_CASES[case]


def test_load_state_last_mention_wins_and_failure_beats_added_in_one_delta():
    tool = transcript.CONTEXT_MODE_PREFIX + "ctx_search"
    failed = [{"name": "plugin:context-mode:context-mode"}]
    assert transcript.load_state([_delta([tool]), _delta([], failed)]) == "failed"
    assert transcript.load_state([_delta([], failed), _delta([tool])]) == "loaded"
    assert transcript.load_state([_delta([tool], failed)]) == "failed"
    assert transcript.load_state([_delta([tool], [transcript.CONTEXT_MODE_SERVER])]) == "failed"
    assert transcript.load_state([_delta([tool], [{"name": "fixture-server-1"}, 3, None])]) == "loaded"
    assert transcript.load_state([_delta(["Read"])]) == "absent"
    assert transcript.load_state([{"type": "assistant"}]) == "absent"


@pytest.mark.parametrize("case", sorted(COHORT_CASES))
@pytest.mark.parametrize("arm", [None, "on", "off"])
def test_cohort_every_branch_on_fixtures(case, arm):
    sid = EXPECTED[case]["session_id"]
    request = None if arm is None else _request(arm)
    extensions, context_mode, warning = transcript.cohort(sid, _root(case), request)
    state = COHORT_CASES[case]
    if state == "loaded" and request is None:
        assert (extensions, context_mode, warning) == (
            [{"name": "context-mode", "version": "unknown", "patch_sha": None}], None, None)
    elif state == "loaded":
        assert (extensions, context_mode, warning) == ([CM_EXT], {"requested": arm == "on", "loaded": True}, None)
    elif request is None:
        assert (extensions, context_mode, warning) == ([], None, None)
    elif arm == "on":
        assert extensions == [] and context_mode == {"requested": True, "loaded": False}
        assert warning == f"Context Mode was requested for session {sid} but did not load"
    else:
        assert (extensions, context_mode, warning) == ([], {"requested": False, "loaded": False}, None)
    assert CANARY not in json.dumps([extensions, context_mode, warning])


@pytest.mark.parametrize("sid", [None, ""])
def test_cohort_without_session_id(sid):
    assert transcript.cohort(sid, FIXTURES, _request()) == ([], None, None)


def test_cohort_unreadable_main_file(tmp_path):
    sid = "sess-1"
    (tmp_path / "-repo" / f"{sid}.jsonl").mkdir(parents=True)  # a directory: not a file, so not found
    warning = "cohort unknown: the session's main transcript cannot be read"
    assert transcript.cohort(sid, tmp_path, None) == (None, None, warning)
    assert transcript.cohort(sid, tmp_path, _request("on")) == (None, {"requested": True, "loaded": False}, warning)
    assert transcript.cohort(sid, tmp_path, _request("off")) == (None, {"requested": False, "loaded": False}, warning)
    assert transcript.cohort("missing", tmp_path, None)[0] is None


def test_cohort_opener_oserror():
    case = "2.1.289-context-mode"

    def boom(*args, **kwargs):
        raise PermissionError("denied")

    sid = EXPECTED[case]["session_id"]
    extensions, context_mode, warning = transcript.cohort(sid, _root(case), _request(), opener=boom)
    assert extensions is None and context_mode == {"requested": True, "loaded": False} and warning


def test_cohort_never_globs_a_bad_session_id(tmp_path):
    (tmp_path / "-repo").mkdir()
    (tmp_path / "-repo" / "x.jsonl").write_text("{}\n")
    for sid in ("../x", "a/b", "has space", "*"):
        assert transcript.cohort(sid, tmp_path, None)[0] is None


def test_cohort_reads_only_the_main_file():
    case = "2.1.288-worker"
    opened: list[str] = []

    def recording(path, *args, **kwargs):
        opened.append(str(path))
        return open(path, *args, **kwargs)

    sid = EXPECTED[case]["session_id"]
    assert transcript.cohort(sid, _root(case), None, opener=recording) == ([], None, None)
    assert opened and all("subagents" not in p and "-decoy" not in p for p in opened)


def test_read_request(tmp_path):
    sid = "00000000-0000-4000-8000-0000000000a3"
    folder = tmp_path / ".dk" / "runs" / "context-mode" / sid
    assert transcript.read_request(tmp_path, sid) is None
    folder.mkdir(parents=True)
    (folder / "request.json").write_text(json.dumps({**_request(), "session_id": sid}))
    assert transcript.read_request(tmp_path, sid)["arm"] == "on"
    (folder / "request.json").write_text(json.dumps({"schema": "other"}))
    assert transcript.read_request(tmp_path, sid) is None
    (folder / "request.json").write_text("[1]")
    assert transcript.read_request(tmp_path, sid) is None
    (folder / "request.json").write_text("{torn")
    assert transcript.read_request(tmp_path, sid) is None
    for bad in ("../x", "a b", ""):
        assert transcript.read_request(tmp_path, bad) is None


# --- T035: <synthetic> lines and Context Mode's shell tools (FR-004, FR-005) ---------------------

def test_a_synthetic_assistant_line_changes_nothing():
    real = [_line("m1", "2026-10-06T05:01:00Z"), _line("m2", "2026-10-06T05:02:00Z", model="m-b")]
    synthetic = _line("s1", "2026-10-06T05:03:00Z", model="<synthetic>", version="2.1.291",
                      input_tokens=0, cache_read_input_tokens=0, cache_creation_input_tokens=0,
                      output_tokens=0, output_tokens_details=_DROP)
    with_it = transcript.usage(real[:1] + [synthetic] + real[1:] + [synthetic], WINDOW, main=True)
    assert with_it == transcript.usage(real, WINDOW, main=True)
    assert with_it["messages"] == 2 and "<synthetic>" not in with_it["models"]
    assert with_it["tokens"]["thinking"] == 10 and with_it["claude_version"] == "2.1.290"


CM = transcript.CONTEXT_MODE_PREFIX


def _cm(mid: str, ts: str, tool: str, **tool_input) -> dict:
    line = _line(mid, ts)
    line["message"]["content"] = [{"type": "tool_use", "id": f"tu_{mid}", "name": CM + tool,
                                   "input": tool_input}]
    return line


@pytest.mark.parametrize("line", [
    _cm("c1", "2026-10-06T05:04:00Z", "ctx_execute", language="shell", code="cd /w && dkify task verify T1"),
    _cm("c1", "2026-10-06T05:04:00Z", "ctx_batch_execute",
        commands=[{"label": "v", "command": "dkify task verify T1"}], queries=["x"]),
    _cm("c1", "2026-10-06T05:04:00Z", "ctx_batch_execute", commands=["ls", "dkify task abandon T1 --reason x"]),
    _cm("c1", "2026-10-06T05:04:00Z", "ctx_batch_execute", commands=[3, None, {"command": "dkify task verify T1"}]),
])
def test_a_verify_call_through_context_modes_shell_tools_is_found(tmp_path, line):
    main, subagents = _tree(tmp_path, [_bash("m1", "2026-10-06T05:02:00Z", "ls"), line],
                            [_bash("a1", "2026-10-06T05:03:00Z", "ls")])
    assert transcript.find_verify_file(main + subagents, "T1", WINDOW) == (main[0], "session")


@pytest.mark.parametrize("line", [
    _cm("c1", "2026-10-06T05:04:00Z", "ctx_execute", language="javascript", code="// task verify T1"),
    _cm("c1", "2026-10-06T05:04:00Z", "ctx_execute_file", path="f", language="shell", code="task verify T1"),
    _cm("c1", "2026-10-06T05:04:00Z", "ctx_batch_execute", commands="task verify T1"),
])
def test_context_mode_calls_that_are_not_shell_verify_calls_are_not_found(tmp_path, line):
    main, _ = _tree(tmp_path, [line], [])
    assert transcript.find_verify_file(main, "T1", WINDOW) is None
