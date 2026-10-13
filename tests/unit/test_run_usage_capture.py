"""capture: one task.usage per attempt through dkify.emit (FR-009–FR-012, SC-001). [NOLOG] [PRIVY]

Every case reads the structure-only fixtures under tests/fixtures/transcripts/<case>/projects
(CLAUDE_CONFIG_DIR points at the case); nothing here reads the real ~/.claude or ~/.dk.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "src"))

from dkify import emit, runlog  # noqa: E402
from run_usage import capture  # noqa: E402

FIXTURES = REPO / "tests/fixtures/transcripts"
EXPECTED = json.loads((FIXTURES / "expected.json").read_text())
CASES = sorted(EXPECTED)
PINNED = json.loads((REPO / "tests/fixtures/task-usage.v1.json").read_text())
TASKS = {
    "2.1.288-worker": "T002",
    "2.1.289-context-mode": "T900",
    "2.1.289-context-mode-failed": "T900",
    "2.1.290-plain": "T900",
    "2.1.290-subagent-compaction": "T900",
}
CANARY = "CANARY-7f3a9e"


def _utc(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


@pytest.fixture(autouse=True)
def _emit_state(monkeypatch):
    monkeypatch.delenv("DKIFY_NO_EVENTS", raising=False)
    yield
    emit.configure(json_mode=False, project=None)


@pytest.fixture
def project(tmp_path):
    proj = tmp_path / "proj"
    (proj / ".dk").mkdir(parents=True)
    (proj / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    emit.configure(json_mode=False, project=proj)
    return proj


def _env(case: str | Path) -> dict:
    path = FIXTURES / case if isinstance(case, str) else case
    return {"CLAUDE_CONFIG_DIR": str(path)}


def _attempt(project: Path, case: str, *, run_id: str | None = None, **over) -> dict:
    exp = EXPECTED[case]
    start, end = _utc(exp["window"]["started_at"]), _utc(exp["window"]["ended_at"])
    fields = {
        "feature": "004-context-mode-36", "task": TASKS[case], "outcome": "done",
        "run_id": run_id or f"run-{case}", "attempt": 1, "agent": "claude",
        "agent_session_id": exp["session_id"],
        "duration_ms": int((end - start).total_seconds() * 1000),
        "ts": end.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000"),
    }
    fields.update(over)
    return runlog.record_attempt(project, **fields)


def _events(project: Path) -> list[dict]:
    return [r for r in runlog.read_jsonl(project / ".dk/runs/events.jsonl") if r.get("event") == "task.usage"]


def _one(project: Path, run_id: str) -> dict:
    rows = [r for r in _events(project) if r["run_id"] == run_id]
    assert rows
    return rows[-1]


@pytest.mark.parametrize("case", CASES)
def test_case_reproduces_expected(project, case):
    _attempt(project, case)
    assert capture.capture(project, env=_env(case)) == 0
    rec = _one(project, f"run-{case}")
    exp = EXPECTED[case]
    assert rec["unmeasured"] is None
    assert rec["tokens"] == exp["tokens"]
    assert rec["messages"] == exp["messages"]
    assert rec["context"] == exp["context"]
    assert rec["claude_version"] == exp["claude_version"]
    assert rec["model_id"] == exp["model_id"]
    assert [{k: c[k] for k in ("trigger", "tokens_before", "tokens_after", "rereads_after")}
            for c in rec["compactions"]] == [{k: c[k] for k in ("trigger", "tokens_before", "tokens_after",
                                                                 "rereads_after")} for c in exp["compactions"]]
    assert [_utc(c["at"]) for c in rec["compactions"]] == [_utc(c["at"]) for c in exp["compactions"]]
    assert (rec["extensions"] != []) == (exp["cohort"] == "loaded")
    assert rec["window"] == {"started_at": _utc(exp["window"]["started_at"]).isoformat(),
                             "ended_at": _utc(exp["window"]["ended_at"]).isoformat()}
    assert rec["usage_source"] == "transcript" and rec["schema"] == "dk.task-usage.v1"


def test_key_set_matches_pinned_fixture(project):
    _attempt(project, "2.1.290-plain")
    capture.capture(project, env=_env("2.1.290-plain"))
    rec = _one(project, "run-2.1.290-plain")
    assert set(rec) == set(PINNED)
    assert set(rec["tokens"]) == set(PINNED["tokens"])
    assert set(rec["window"]) == set(PINNED["window"])
    assert set(rec["compactions"][0]) == set(PINNED["compactions"][0])
    assert str(PINNED["agent_session_id"]).startswith("00000000-")


def test_idempotent_and_recompute(project):
    _attempt(project, "2.1.290-plain")
    env = _env("2.1.290-plain")
    capture.capture(project, env=env)
    capture.capture(project, env=env)
    assert [r["revision"] for r in _events(project)] == [1]
    capture.capture(project, env=env, recompute=True)
    rows = _events(project)
    assert [r["revision"] for r in rows] == [1, 2]
    assert rows[0]["tokens"] == rows[1]["tokens"]


def test_closing_line_without_usage_zero(project, capsys):
    for case in CASES:
        _attempt(project, case)
    # one config dir per case: run capture once per case, scoped by session
    for case in CASES:
        capture.capture(project, session=EXPECTED[case]["session_id"], env=_env(case))
    capsys.readouterr()
    code = capture.capture(project, env=_env("2.1.290-plain"))
    out = capsys.readouterr().out.strip().splitlines()[-1]
    assert code == 0
    assert out == "measured 0, unmeasured 0, without usage 0"


def test_unmeasured_reasons_are_null_never_zero(project, tmp_path):
    _attempt(project, "2.1.290-plain", run_id="r-nosid", agent_session_id=None)
    _attempt(project, "2.1.290-plain", run_id="r-missing", agent_session_id="no-such-session")
    _attempt(project, "2.1.290-plain", run_id="r-noverify", ts="2020-01-01T00:00:00+0000")
    # a verify call inside the window whose assistant line carries no usage
    cfg = tmp_path / "cfg"
    d = cfg / "projects" / "-repo"
    d.mkdir(parents=True)
    line = {"type": "assistant", "timestamp": "2026-10-06T03:16:30.100Z", "isSidechain": False,
            "message": {"id": "m1", "model": "x", "content": [
                {"type": "tool_use", "id": "t", "name": "Bash", "input": {"command": "dk task verify T900"}}]}}
    (d / "sid-empty.jsonl").write_text(json.dumps(line) + "\n")
    _attempt(project, "2.1.290-plain", run_id="r-empty", agent_session_id="sid-empty")
    # r-noverify needs real files: copy the plain case alongside
    shutil.copytree(FIXTURES / "2.1.290-plain" / "projects", cfg / "projects", dirs_exist_ok=True)
    assert capture.capture(project, env=_env(cfg)) == 0
    expect = {"r-nosid": "no-session-id", "r-missing": "transcript-missing",
              "r-noverify": "verify-call-not-found", "r-empty": "window-empty"}
    for run_id, reason in expect.items():
        rec = _one(project, run_id)
        assert rec["unmeasured"] == reason
        assert rec["tokens"] == dict.fromkeys(PINNED["tokens"])
        for key in ("compactions", "model_id", "messages", "models", "context", "claude_version"):
            assert rec[key] is None, (run_id, key)
    assert _one(project, "r-nosid")["extensions"] == []
    assert _one(project, "r-nosid")["context_mode"] is None


def test_requested_but_not_loaded(project, capsys):
    case = "2.1.290-plain"
    sid = EXPECTED[case]["session_id"]
    req = project / ".dk/runs/context-mode" / sid
    req.mkdir(parents=True)
    (req / "request.json").write_text(json.dumps(
        {"schema": "dk.context-mode-request.v1", "arm": "on", "version": "1.0.169", "patch_sha": None}))
    _attempt(project, case)
    assert capture.capture(project, env=_env(case)) == 1
    rec = _one(project, f"run-{case}")
    assert rec["context_mode"] == {"requested": True, "loaded": False}
    assert rec["extensions"] == []
    assert sid in capsys.readouterr().err


def test_session_matching_nothing_exits_1(project):
    _attempt(project, "2.1.290-plain")
    assert capture.capture(project, session="nope", env=_env("2.1.290-plain")) == 1
    assert _events(project) == []


def test_scope_filters(project):
    _attempt(project, "2.1.290-plain", feature="other")
    assert capture.capture(project, feature="004-context-mode-36", env=_env("2.1.290-plain")) == 0
    assert _events(project) == []
    assert capture.capture(project, since="2026-10-07", env=_env("2.1.290-plain")) == 0
    assert _events(project) == []
    assert capture.capture(project, since="2026-10-06", env=_env("2.1.290-plain")) == 0
    assert len(_events(project)) == 1
    assert capture.capture(project, since="garbage", env=_env("2.1.290-plain")) == 2


def test_no_events_env_refuses(project, monkeypatch, capsys):
    _attempt(project, "2.1.290-plain")
    monkeypatch.setenv("DKIFY_NO_EVENTS", "1")
    assert capture.capture(project, env={**_env("2.1.290-plain"), "DKIFY_NO_EVENTS": "1"}) == 2
    assert "DKIFY_NO_EVENTS" in capsys.readouterr().err
    assert not (project / ".dk/runs/events.jsonl").exists()


def test_canary_never_in_events(project):
    for case in CASES:
        _attempt(project, case)
    for case in CASES:
        capture.capture(project, session=EXPECTED[case]["session_id"], env=_env(case))
    text = (project / ".dk/runs/events.jsonl").read_text()
    assert len(_events(project)) == len(CASES)
    assert CANARY not in text
    assert "/repo" not in text


def test_show_latest_revision(project, capsys):
    _attempt(project, "2.1.290-plain")
    capture.capture(project, env=_env("2.1.290-plain"))
    capture.capture(project, env=_env("2.1.290-plain"), recompute=True)
    capsys.readouterr()
    assert capture.show(project) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert len(out) == 1 and "r2" in out[0]
    assert capture.show(project, run="missing") == 1
    emit.configure(json_mode=True, project=project)
    capture.show(project, run="run-2.1.290-plain")
    last = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert last["records"][0]["revision"] == 2


def test_cli_subprocess_ndjson(tmp_path):
    proj = tmp_path / "proj"
    (proj / ".dk").mkdir(parents=True)
    (proj / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    case = "2.1.290-plain"
    _attempt(proj, case)
    env = {**os.environ, "DKIFY_HOME": str(tmp_path / "home"), "CLAUDE_CONFIG_DIR": str(FIXTURES / case),
           "PYTHONPATH": str(REPO / "src")}
    env.pop("DKIFY_NO_EVENTS", None)
    out = subprocess.run([sys.executable, str(REPO / "scripts/run_usage"), "capture", "--json"],
                         cwd=proj, env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    lines = [json.loads(x) for x in out.stdout.strip().splitlines()]
    assert lines[0]["event"] == "task.usage"
    assert lines[-1]["event"] == "result" and lines[-1]["without_usage"] == 0 and lines[-1]["measured"] == 1
    outside = subprocess.run([sys.executable, str(REPO / "scripts/run_usage"), "show"], cwd=tmp_path,
                             env=env, capture_output=True, text=True)
    assert outside.returncode == 2
