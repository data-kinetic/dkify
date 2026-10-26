"""835-worker-path-anchoring (#840, FR-001–FR-003): a swarm worker's relative path resolves against the lead's
checkout, so its edit leaks there. The wave guard names the worker's absolute path, `swarm report` warns when a done
lane's edit landed in the lead checkout, and the brief and skills state the rule. Black-box on a real throwaway
repository with a prepared wave (helpers from the wave-guard and swarm tests).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "acceptance"))
from test_swarm import TWO_WAVES, Repo, make_repo  # noqa: E402
from test_wave_guard import edit_tool, hook, wave  # noqa: E402

from dkify.render import for_agent, split_frontmatter  # noqa: E402

SHARE = Path(__file__).resolve().parents[2] / "src" / "dkify" / "share"
CAP = 9216


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return make_repo(tmp_path, TWO_WAVES)


def lane_of(prepared: dict, task: str = "T001") -> dict:
    return next(lane for lane in prepared["lanes"] if lane["task"] == task)


def report_done(repo: Repo, prepared: dict, json_mode: bool = False):
    args = ["swarm", "report", "--run", prepared["run"], "--task", "T001", "--outcome", "done", "--summary", "x"]
    return repo.dk(*(["--json"] if json_mode else []), *args, expect=0)


def warned_texts(out) -> list[str]:
    return [line for line in out.stderr.splitlines() if "warning" in line.lower()]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T003: the guard names no worker path")
def test_a_blocked_relative_path_names_the_worker_worktree_path(repo: Repo) -> None:
    prepared = wave(repo)
    worktree = lane_of(prepared)["worktree"]
    out = hook(repo, {"tool_name": "Edit", "tool_input": {"file_path": "a.py"}})
    assert out.returncode == 2, (out.returncode, out.stderr)
    assert f"{worktree}/a.py" in out.stderr, out.stderr
    assert "relative path" in out.stderr, out.stderr


def test_the_absolute_worktree_path_is_not_blocked(repo: Repo) -> None:
    prepared = wave(repo)
    worktree = Path(lane_of(prepared)["worktree"])
    out = hook(repo, edit_tool("Edit", worktree / "a.py"))
    assert out.returncode == 0, (out.returncode, out.stderr)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T004: report does not compare the checkouts")
def test_report_warns_when_the_edit_landed_in_the_lead_checkout(repo: Repo) -> None:
    prepared = wave(repo)
    worktree = lane_of(prepared)["worktree"]
    repo.write("a.py", "a = 1\n")  # the leak: the edit landed in the lead checkout, the lane is untouched
    out = report_done(repo, prepared)
    hits = warned_texts(out)
    assert len(hits) == 1, out.stderr
    assert "a.py" in hits[0] and worktree in hits[0], hits
    assert [r["outcome"] for r in repo.board(prepared["run"]) if r.get("status") == "reported"] == ["done"]
    as_json = report_done(repo, prepared, json_mode=True)
    result = [json.loads(l) for l in as_json.stdout.splitlines() if l.startswith("{") and '"result"' in l][-1]
    warnings = result.get("warnings")
    assert isinstance(warnings, list) and warnings and "a.py" in json.dumps(warnings), result


def test_no_warning_when_the_lane_changed_files(repo: Repo) -> None:
    prepared = wave(repo)
    repo.write("a.py", "a = 1\n")
    repo.write("a.py", "a = 2\n", root=Path(lane_of(prepared)["worktree"]))
    out = report_done(repo, prepared)
    assert warned_texts(out) == [], out.stderr


def test_no_warning_without_a_lead_change(repo: Repo) -> None:
    prepared = wave(repo)
    out = report_done(repo, prepared)
    assert warned_texts(out) == [], out.stderr


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T004: the brief states no path rule")
def test_the_brief_states_the_absolute_path_rule(repo: Repo) -> None:
    prepared = wave(repo)
    brief = Path(lane_of(prepared)["brief"]).read_text(encoding="utf-8")
    assert "absolute path" in brief and "relative" in brief, brief


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T005: the skill texts state no path rule")
def test_worker_and_swarm_texts_state_the_absolute_path_rule() -> None:
    gaps = []
    for source in (SHARE / "agents" / "dk-worker.md", SHARE / "commands" / "dk-swarm.md"):
        raw = split_frontmatter(source.read_text(encoding="utf-8"))[1]
        for agent in ("claude", "codex"):
            body = for_agent(raw, agent)
            assert len(body.encode("utf-8")) <= CAP, (source.name, agent)
            if "absolute path" not in body or "relative" not in body:
                gaps.append((source.name, agent))
    assert gaps == [], gaps
