"""A lane resolves to one configured agent and its model, and dispatches that agent's argv."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest
from dkify import lane

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "agents" / "agent.py"


def cfg(**pins: dict[str, str]) -> dict:
    return {"agents": ["claude", "codex", "omp"], "lanes": pins}


def installed(tmp_path: Path, *names: str) -> Path:
    """A bin directory holding the fake agent under each of `names`."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name in names:
        target = bindir / name
        shutil.copy2(FIXTURE, target)
        target.chmod(0o755)
    return bindir


def path_with(monkeypatch: pytest.MonkeyPatch, bindir: Path) -> None:
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}")


def test_the_first_configured_agent_wins():
    pinned = cfg(mid={"omp": "o-model", "claude": "c-model"})
    assert lane.resolve(pinned, "mid") == lane.Lane(name="mid", agent="claude", model="c-model")


def test_resolution_order_is_the_agents_list():
    pinned = {"agents": ["omp", "claude"],
              "lanes": {"mid": {"claude": "c-model", "omp": "o-model"}}}
    resolved = lane.resolve(pinned, "mid")
    assert resolved is not None and resolved.agent == "omp"


def test_an_unpinned_lane_resolves_to_none():
    assert lane.resolve({"lanes": {"mid": {"claude": "  "}}}, "mid") is None
    assert lane.resolve({}, "mid") is None


@pytest.mark.parametrize(("agent", "head", "flags"), [
    ("omp", ["omp", "-p"], ["--model", "m", "--auto-approve"]),
    ("claude", ["claude", "-p"], ["--model", "m", "--permission-mode", "acceptEdits"]),
    ("codex", ["codex", "exec"], ["-m", "m", "-s", "workspace-write"]),
])
def test_argv_per_agent(agent, head, flags):
    found = lane.argv(lane.Lane(name="mid", agent=agent, model="m"), "do the thing")
    assert found[:len(head)] == head
    assert "do the thing" in found
    assert all(item in found for item in flags)


def test_an_unknown_agent_is_refused():
    with pytest.raises(lane.LaneError, match="unknown agent 'turbo'"):
        lane.argv(lane.Lane(name="mid", agent="turbo", model="m"), "task")


def test_availability_follows_path(tmp_path, monkeypatch):
    pinned = lane.Lane(name="fast", agent="omp", model="m")
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    assert not lane.available(pinned)
    path_with(monkeypatch, installed(tmp_path, "omp"))
    assert lane.available(pinned)


def test_dispatch_runs_the_agents_argv(tmp_path, monkeypatch):
    bindir = installed(tmp_path, "omp")
    record = tmp_path / "argv.jsonl"
    path_with(monkeypatch, bindir)
    monkeypatch.setenv("AGENT_RECORD", str(record))
    fast = lane.Lane(name="fast", agent="omp", model="m")
    result = lane.dispatch(fast, "write hello", cwd=tmp_path)
    assert (result.exit, result.timed_out) == (0, False)
    [argv] = [json.loads(line) for line in record.read_text().splitlines()]
    assert argv[1:3] == ["-p", "write hello"]
    assert "--model" in argv and "m" in argv


def test_a_budget_breach_reports_timed_out(tmp_path, monkeypatch):
    path_with(monkeypatch, installed(tmp_path, "omp"))
    monkeypatch.setenv("AGENT_SLEEP", "5")
    fast = lane.Lane(name="fast", agent="omp", model="m")
    result = lane.dispatch(fast, "slow", cwd=tmp_path, timeout=0.3)
    assert result.timed_out
    assert result.seconds < 5
