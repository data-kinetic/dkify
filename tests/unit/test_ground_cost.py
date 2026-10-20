"""`scripts/ground_cost.py` measures the tokens a planning session spent from its first prompt to the first write of
the feature's `spec.md` (#710). It runs on a hand-made transcript fixture; nothing real is read, and nothing from a
transcript but counts reaches the record."""

from __future__ import annotations

import importlib
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

import pytest

from dkify import emit, usage

REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "tests" / "fixtures" / "ground-usage"
EXPECTED = json.loads((FIXTURE / "expected.json").read_text())
SID, FEATURE, CANARY = EXPECTED["session"], EXPECTED["feature"], "CANARY-TEXT-DO-NOT-LEAK"
SPEC = "/example/.dk/specs/001-demo/spec.md"
sys.path.insert(0, str(REPO / "scripts"))
RED = pytest.mark.xfail(strict=True, raises=ModuleNotFoundError, reason="red until T010: scripts/ground_cost.py does not exist yet")


def ground_cost():
    return importlib.import_module("ground_cost")  # inside each test: a missing module is the test's error, not a collection error


@pytest.fixture
def transcripts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "claude"
    shutil.copytree(FIXTURE, root, ignore=shutil.ignore_patterns("expected.json", "README.md"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(root))
    return root / "projects" / "-example"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "proj"
    (root / ".dk").mkdir(parents=True)
    (root / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    monkeypatch.chdir(root)
    monkeypatch.delenv("DKIFY_NO_EVENTS", raising=False)
    yield root
    emit.configure(json_mode=False, project=None)


def records(project: Path) -> list[dict]:
    path = project / ".dk" / "runs" / "events.jsonl"
    found = [json.loads(line) for line in path.read_text().splitlines()] if path.is_file() else []
    return [r for r in found if r.get("event") == "ground.usage"]


def run(argv: list[str] | None = None, *, session: str = SID) -> int:
    return ground_cost().main(["--session", session, "--feature", FEATURE, *(argv or [])])


def edit(path: Path, change) -> None:
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    path.write_text("".join(json.dumps(line) + "\n" for line in change(lines)))


def moment(value: str) -> datetime:
    return usage.parse_ts(value)


@RED
def test_the_window_runs_from_the_first_prompt_to_the_first_spec_write(transcripts, project, capsys) -> None:
    assert run(["--json"]) == 0
    [record] = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    assert record["schema"] == "dk.ground-usage.v1" and record["revision"] == 1 and record["unmeasured"] is None
    assert record["feature"] == FEATURE and record["agent_session_id"] == SID
    assert record["tokens"] == EXPECTED["tokens"] and record["messages"] == EXPECTED["messages"]
    assert moment(record["window"]["started_at"]) == moment(EXPECTED["window"]["started_at"])
    assert moment(record["window"]["ended_at"]) == moment(EXPECTED["window"]["ended_at"])
    assert record["usage_basis"] == usage.USAGE_BASIS and record["models"] == ["claude-sonnet-x"]


def _subagent_writes_the_spec(lines: list[dict], *, sub: bool) -> list[dict]:
    if not sub:  # the main file's own write becomes a read, so the subagent's is the first
        for line in lines:
            for block in line["message"]["content"] if line["type"] == "assistant" else []:
                if block.get("name") == "Write":
                    block["name"], block["input"] = "Read", {"file_path": "/example/other.md"}
        return lines
    early = {"type": "assistant", "timestamp": "2026-10-20T09:00:20.000Z", "isSidechain": True,
             "message": {"id": "s0", "model": "claude-sonnet-x", "role": "assistant",
                         "content": [{"type": "tool_use", "id": "s0-0", "name": "Write", "input": {"file_path": SPEC}}],
                         "usage": {"input_tokens": 5, "output_tokens": 5, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}}}
    return [lines[0], early, lines[1]]


def _shell_writes_the_spec(lines: list[dict]) -> list[dict]:
    for line in lines:
        for block in line["message"]["content"] if line["type"] == "assistant" else []:
            if block.get("name") == "Write":
                block["name"], block["input"] = "Bash", {"command": f"cat > {SPEC} <<'EOF'\nx\nEOF"}
    return lines


@RED
@pytest.mark.parametrize(("how", "tokens", "messages"), [
    ("subagent-write", {"prompt": 162, "completion": 38, "thinking": None, "cache_read": 2570, "cache_write": 200}, 4),
    ("shell-heredoc", EXPECTED["tokens"], EXPECTED["messages"]),
])
def test_a_subagent_or_shell_write_of_the_spec_ends_the_window(transcripts, project, capsys, how, tokens, messages) -> None:
    main = transcripts / f"{SID}.jsonl"
    if how == "subagent-write":
        edit(main, lambda lines: _subagent_writes_the_spec(lines, sub=False))
        edit(transcripts / SID / "subagents" / "agent-1.jsonl", lambda lines: _subagent_writes_the_spec(lines, sub=True))
    else:
        edit(main, _shell_writes_the_spec)
    assert run(["--json"]) == 0
    [record] = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    assert record["tokens"] == tokens and record["messages"] == messages


def _no_prompt(lines: list[dict]) -> list[dict]:
    return lines[1:]


def _no_spec_write(lines: list[dict]) -> list[dict]:
    return _subagent_writes_the_spec(lines, sub=False)


def _no_messages(lines: list[dict]) -> list[dict]:
    write = next(line for line in lines if line["type"] == "assistant" and line["message"]["id"] == "m4")
    del write["message"]["usage"]
    return [lines[0], write]


@RED
@pytest.mark.parametrize(("reason", "mutate"), [
    ("transcript-missing", None), ("prompt-not-found", _no_prompt),
    ("spec-write-not-found", _no_spec_write), ("window-empty", _no_messages),
])
def test_each_reason_it_cannot_measure(transcripts, project, reason, mutate) -> None:
    session = SID
    if mutate is None:
        session = "00000000-0000-4000-8000-000000000000"
    else:
        edit(transcripts / f"{SID}.jsonl", mutate)
        if reason == "window-empty":
            shutil.rmtree(transcripts / SID)
    assert run(session=session) == 1
    [record] = records(project)
    assert record["unmeasured"] == reason
    assert record["tokens"] == dict.fromkeys(usage.BUCKETS)  # unknown is null, never 0


@RED
def test_the_record_is_appended_once_unless_recompute(transcripts, project) -> None:
    assert run() == 0 and len(records(project)) == 1
    assert run() == 0 and len(records(project)) == 1  # a repeat appends nothing
    assert run(["--recompute"]) == 0
    assert [r["revision"] for r in records(project)] == [1, 2]


@RED
def test_nothing_from_the_transcript_enters_the_record(transcripts, project, capsys) -> None:
    assert run(["--json"]) == 0
    assert CANARY not in capsys.readouterr().out
    assert CANARY not in (project / ".dk" / "runs" / "events.jsonl").read_text()
    assert run(["--recompute"]) == 0
    assert CANARY not in capsys.readouterr().out
