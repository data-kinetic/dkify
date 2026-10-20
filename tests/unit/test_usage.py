"""#615 (FR-025): packaged dkify captures `task.usage` when `task verify` records an attempt, best effort,
and `dkify usage export` runs from the installed package with no `scripts/` checkout. [NOLOG] [PRIVY]

Transcripts are the structure-only fixtures under tests/fixtures/transcripts/<case>/projects
(CLAUDE_CONFIG_DIR points at them); nothing here reads the real ~/.claude or ~/.dk.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from dkify import emit, runlog, taskrun, usage

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "tests/fixtures/transcripts"
CASE = "2.1.290-plain"  # its verify call is `task verify T900`
EXPECTED = json.loads((FIXTURES / "expected.json").read_text())[CASE]
FEATURE = "001-demo"


def _utc(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


@pytest.fixture
def project(tmp_path, monkeypatch):
    for key in ("DKIFY_AGENT", "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CONFIG_DIR",
                "DKIFY_NO_EVENTS", "DKIFY_WAVE", "DKIFY_SWARM_RUN"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", EXPECTED["session_id"])
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(FIXTURES / CASE))
    proj = tmp_path / "proj"
    (proj / ".dk").mkdir(parents=True)
    (proj / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    emit.configure(json_mode=False, project=proj)
    yield proj
    emit.configure(json_mode=False, project=None)


def _record(project: Path) -> dict:
    """What `task verify` records for T900, timed to the fixture's attempt window."""
    start, end = _utc(EXPECTED["window"]["started_at"]), _utc(EXPECTED["window"]["ended_at"])
    snap = {"feature": FEATURE, "task": "T900", "run_id": "run-T900"}
    return taskrun._record(project, snap, None, "done", ts=end.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000"),
                           duration_ms=int((end - start).total_seconds() * 1000))


def _usage_events(project: Path) -> list[dict]:
    return [r for r in runlog.read_jsonl(project / ".dk/runs/events.jsonl") if r.get("event") == "task.usage"]


def test_verify_captures_task_usage_from_the_transcript(project):
    line = _record(project)
    [rec] = _usage_events(project)
    assert line["agent_session_id"] == EXPECTED["session_id"] and rec["run_id"] == line["run_id"] == "run-T900"
    assert rec["unmeasured"] is None and rec["revision"] == 1 and rec["schema"] == "dk.task-usage.v1"
    assert rec["tokens"] == EXPECTED["tokens"] and rec["messages"] == EXPECTED["messages"]
    assert [c["rereads_after"] for c in rec["compactions"]] == [c["rereads_after"] for c in EXPECTED["compactions"]]
    out = io.StringIO()
    assert usage.export(project, stdout=out, stderr=io.StringIO()) == 0  # and it projects to dk.run.v3
    assert json.loads(out.getvalue())["tokens"] == EXPECTED["tokens"]


def test_a_missing_transcript_records_unmeasured_and_keeps_the_attempt(project, monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "no-such-config"))
    line = _record(project)
    assert runlog.attempts(project)[-1] == line and line["outcome"] == "done"
    [rec] = _usage_events(project)
    assert rec["unmeasured"] == "transcript-missing" and rec["tokens"] == dict.fromkeys(usage.BUCKETS)


def test_an_exception_in_capture_never_reaches_the_verdict(project, monkeypatch, capsys):
    def boom(*args, **kwargs):
        raise RuntimeError("transcript exploded")

    monkeypatch.setattr(usage, "measure", boom)
    line = _record(project)
    assert runlog.attempts(project)[-1] == line and line["outcome"] == "done"
    assert _usage_events(project) == []
    assert "usage capture skipped for T900" in capsys.readouterr().err


def test_no_events_and_no_session_are_cheap(project, monkeypatch):
    monkeypatch.setenv("DKIFY_NO_EVENTS", "1")
    _record(project)
    monkeypatch.delenv("DKIFY_NO_EVENTS")
    assert _usage_events(project) == []
    monkeypatch.setenv("DKIFY_AGENT", "codex")  # outside Claude Code: no session id, no transcript is read
    monkeypatch.setattr(usage, "session_files", lambda *a: pytest.fail("a transcript was looked for"))
    _record(project)
    [rec] = _usage_events(project)
    assert rec["unmeasured"] == "no-session-id"


def _git(root: Path, *argv: str) -> None:
    subprocess.run(["git", *argv], cwd=root, check=True, capture_output=True)


def test_task_verify_keeps_its_verdict_and_one_result_line_without_a_transcript(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    env = {**os.environ, "DKIFY_HOME": str(tmp_path / "home"), "DKIFY_AGENT": "claude", "GIT_CONFIG_NOSYSTEM": "1",
           "CLAUDE_CODE_SESSION_ID": EXPECTED["session_id"], "CLAUDE_CONFIG_DIR": str(tmp_path / "empty-config")}
    for key in ("VIRTUAL_ENV", "PYTHONPATH", "DKIFY_NO_EVENTS", "DKIFY_WAVE", "DKIFY_SWARM_RUN"):
        env.pop(key, None)

    def dk(*argv: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-m", "dkify", *argv], cwd=root, env=env, capture_output=True, text=True, timeout=120)

    _git(root, "init", "-q", "-b", "main")
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com"), ("commit.gpgsign", "false")):
        _git(root, "config", key, value)
    assert dk("init", ".", "--agents", "claude").returncode == 0
    with (root / ".dk/config.toml").open("a") as fh:
        fh.write('\n[gates]\npreset = "none"\n\n[[gates.extra]]\nname = "ok"\nrun = "true"\n')
    (root / f".dk/specs/{FEATURE}").mkdir(parents=True)
    (root / f".dk/specs/{FEATURE}/tasks.md").write_text("# Tasks\n\n## Phase 1\n\n- [ ] T001 Add a — `a.txt`\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "setup")
    assert dk("task", "begin", "T001", "--feature", FEATURE).returncode == 0
    (root / "a.txt").write_text("a\n")
    out = dk("--json", "task", "verify", "T001")
    assert out.returncode == 0, out.stdout + out.stderr
    events = [json.loads(x) for x in out.stdout.splitlines() if x.startswith("{")]
    assert [e["event"] for e in events].count("result") == 1 and events[-1]["event"] == "result"
    [rec] = [e for e in events if e["event"] == "task.usage"]
    assert rec["unmeasured"] == "transcript-missing" and rec["task"] == "T001"
    assert [a["outcome"] for a in runlog.attempts(root)] == ["done"]


def test_usage_export_runs_from_the_installed_package(project):
    """No scripts/ on sys.path (-I) and none in the tree: the packaged command alone exports."""
    assert not list((REPO / "scripts" / "run_usage").glob("*.py"))  # a stale __pycache__ is no module
    _record(project)
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    out = subprocess.run([sys.executable, "-I", "-c", "import importlib.util, sys; from dkify import cli; "
                          "assert importlib.util.find_spec('run_usage') is None; sys.exit(cli.main(['--json', 'usage', 'export']))"],
                         cwd=project, env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    [doc] = [json.loads(x) for x in out.stdout.splitlines()]
    assert doc["schema"] == "dk.run.v3" and doc["run_id"] == "run-T900" and doc["tokens"] == EXPECTED["tokens"]
    assert out.stderr.strip().splitlines()[-1] == "exported 1, withheld 0 (cohort-unknown: 0, invalid: 0), without usage 0"
