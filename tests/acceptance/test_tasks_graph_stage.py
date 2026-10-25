"""Black box: the installed `dkify` binary against a throwaway git repo with a feature,
tasks.md, a task-attempt log and stage-status.md. DKIFY_HOME is a temp dir."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

DKIFY = Path(sys.executable).with_name("dkify")
FEATURE = "001-demo"

TASKS = """\
# Tasks: 001-demo

## Phase 1 — Setup

- [x] T001 Set up the package — `pyproject.toml`
- [ ] T002 [P] Add the lint config — `ruff.toml`

## Phase 2 — Core

- [ ] T003 Add the loader — `src/app/config.py`
- [ ] T004 [P] Write tests for the loader — `tests/test_config.py`
- [ ] T005 [needs:T003] Add the token store — `src/app/config.py`
- [ ] ⏸ T006 (deferred — scope-split: moved to 002) Add caching — `src/app/cache.py`
- [ ] T007 [needs:T006] Warm the cache — `src/app/warm.py`
- [ ] T008 [needs:T099] Wire the thing — `src/app/wire.py`
"""

STAGES = """\
# Feature 001-demo — Stage Status (as of 2026-09-28)

**Pipeline state**: in-progress
**Current stage pointer**: Stage 1
**Last updated by**: /dk-stage init at 2026-09-28T09:00Z

## Dashboard

Stage 1 ⏳  Stage 2 ⏳

## Stage 1 — Setup ⏳

**Entry gate**: plan analysed
**Exit gate type**: code-only-safe
**Exit gate**: tests pass + PR merged
**Task range**: T001-T002
**PR**: not opened

## Stage 2 — Core ⏳

**Entry gate**: Stage 1 merged
**Exit gate type**: runtime-green
**Exit gate**: tests pass + PR merged
**Task range**: T003-T008

## Cumulative production state

| Change | Where | Reversal |
|---|---|---|

**Next action**: Run `/dk-implement` for Stage 1.
"""


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def project(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    env = {**os.environ, "DKIFY_HOME": str(tmp_path / "dkhome")}
    env.pop("DKIFY_NO_EVENTS", None)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "t@example.com")
    git(repo, "config", "user.name", "t")
    subprocess.run([str(DKIFY), "init", "."], cwd=repo, env=env, check=True, capture_output=True)
    feature = repo / ".dk" / "specs" / FEATURE
    feature.mkdir(parents=True)
    (feature / "tasks.md").write_text(TASKS)
    (feature / "stage-status.md").write_text(STAGES)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "init")
    merged = git(repo, "rev-parse", "HEAD")
    git(repo, "switch", "-q", "-c", "lane")
    (repo / "lane.txt").write_text("lane")
    git(repo, "add", "lane.txt")
    git(repo, "commit", "-q", "-m", "lane")
    unmerged = git(repo, "rev-parse", "HEAD")
    git(repo, "switch", "-q", "main")
    runs = repo / ".dk" / "runs"
    runs.mkdir(exist_ok=True)
    with (runs / "tasks.jsonl").open("a") as fh:
        for task, outcome, commit in (("T002", "done", merged), ("T003", "done", unmerged)):
            fh.write(json.dumps({"schema": "dk.task-attempt.v1", "feature": FEATURE, "task": task,
                                 "attempt": 1, "outcome": outcome, "commit": commit}) + "\n")

    def run(*args: str, code: int = 0) -> subprocess.CompletedProcess:
        out = subprocess.run([str(DKIFY), *args], cwd=repo, env=env, capture_output=True, text=True, timeout=30)
        assert out.returncode == code, (args, out.returncode, out.stdout, out.stderr)
        return out

    run.repo = repo
    run.feature = feature
    return run


def result(out: subprocess.CompletedProcess) -> dict:
    lines = [json.loads(line) for line in out.stdout.splitlines() if line.strip()]
    return [line for line in lines if line.get("event") == "result"][-1]


def test_tasks_reports_every_state(project):
    payload = result(project("tasks", "--feature", FEATURE, "--json"))
    states = {t["id"]: t["state"] for t in payload["tasks"]}
    assert states == {"T001": "landed", "T002": "landed", "T003": "awaiting_merge", "T004": "runnable",
                      "T005": "waiting", "T006": "held", "T007": "waiting", "T008": "waiting"}
    reasons = {t["id"]: t["reasons"] for t in payload["tasks"]}
    assert "needs T003 (awaiting merge)" in reasons["T005"]
    assert any("held dependency T006" in r for r in reasons["T007"])
    assert payload["counts"] == {"landed": 2, "awaiting_merge": 1, "held": 1, "waiting": 3, "runnable": 1, "total": 8}
    human = project("tasks", "--feature", "1").stdout
    assert "T003   awaiting_merge" in human and "8 tasks:" in human
    # the global flag works too
    assert result(project("--json", "tasks", "--feature", "demo"))["counts"]["total"] == 8


def test_graph_check_exits_1_on_errors(project):
    out = project("graph", "check", "--feature", FEATURE, "--json", code=1)
    codes = {d["code"] for d in result(out)["diagnostics"]}
    assert "GRAPH-MISSING-DEP" in codes
    tasks_md = project.feature / "tasks.md"
    tasks_md.write_text(tasks_md.read_text().replace("[needs:T099] ", ""))
    project("graph", "check", "--feature", FEATURE)


def test_graph_waves_path_blast_why(project):
    waves = result(project("graph", "waves", "--feature", FEATURE, "--json"))
    assert [[t["id"] for t in w["tasks"]] for w in waves["waves"]] == [["T004"]]
    stuck = {s["id"] for s in waves["stuck"]}
    assert stuck == {"T005", "T007", "T008"}
    assert waves["awaiting_merge"] == ["T003"]

    path = result(project("graph", "path", "--feature", FEATURE, "--json"))
    assert path["path"] == ["T003", "T005"]

    blast = result(project("graph", "blast", "src/app/config.py", "--feature", FEATURE, "--json"))
    assert blast["direct"] == ["T003", "T005"]

    why = result(project("graph", "why", "T005", "--feature", FEATURE, "--json"))
    assert why["state"] == "waiting"
    assert {"task": "T003", "file": "src/app/config.py"} in why["conflicts"]
    project("graph", "why", "T404", "--feature", FEATURE, code=2)


def test_graph_waves_stage_limits_to_a_stage(project):
    def ids(*extra, code=0):
        out = result(project("graph", "waves", "--feature", FEATURE, "--json", *extra, code=code))
        return [t["id"] for w in out["waves"] for t in w["tasks"]]

    assert ids("--stage") == [] and ids("--stage", "2") == ["T004"]  # bare: current stage 1, all landed
    project("graph", "waves", "--feature", FEATURE, "--stage", "9", code=2)
    (project.feature / "stage-status.md").unlink()
    project("graph", "waves", "--feature", FEATURE, "--stage", code=2)


def test_merging_the_lane_lands_it_and_a_conflict_splits_the_wave(project):
    git(project.repo, "merge", "-q", "--no-edit", "lane")
    states = {t["id"]: t["state"] for t in result(project("tasks", "--feature", FEATURE, "--json"))["tasks"]}
    assert states["T003"] == "landed" and states["T005"] == "runnable"
    waves = result(project("graph", "waves", "--feature", FEATURE, "--json", "--max", "4"))
    assert [[t["id"] for t in w["tasks"]] for w in waves["waves"]] == [["T004", "T005"]]
    tasks_md = project.feature / "tasks.md"
    tasks_md.write_text(tasks_md.read_text().replace("`tests/test_config.py`", "`src/app/`"))
    waves = result(project("graph", "waves", "--feature", FEATURE, "--json", "--max", "4"))
    assert [[t["id"] for t in w["tasks"]] for w in waves["waves"]] == [["T004"], ["T005"]]


def test_cycle_empties_waves(project):
    tasks_md = project.feature / "tasks.md"
    tasks_md.write_text(tasks_md.read_text().replace("- [ ] T003 Add", "- [ ] T003 [needs:T005] Add"))
    out = result(project("graph", "waves", "--feature", FEATURE, "--json", code=1))
    assert out["waves"] == [] and out["cycles"]
    check = result(project("graph", "check", "--feature", FEATURE, "--json", code=1))
    assert "GRAPH-CYCLE" in {d["code"] for d in check["diagnostics"]}


def test_stage_status_next_close(project):
    status = result(project("stage", "status", "--feature", FEATURE, "--json"))
    assert status["current_stage"] == 1
    assert status["next_action"] == "Run `/dk-implement` for Stage 1."
    assert {t["id"]: t["state"] for t in status["tasks"]} == {"T001": "landed", "T002": "landed"}

    nxt = result(project("stage", "next", "--feature", FEATURE, "--stage", "2", "--json"))
    assert [t["id"] for t in nxt["runnable"]] == ["T004"]

    project("stage", "close", "--feature", FEATURE, code=2)  # --next-action is required
    # no **Closed by** evidence: refused (DKOSPLAT-77), and nothing is written
    project("stage", "close", "--feature", FEATURE, "--pr", "#7", "--next-action", "x", code=2)
    assert "## Stage 1 — Setup ⏳" in (project.feature / "stage-status.md").read_text()
    closed = result(project("stage", "close", "--feature", FEATURE, "--json", "--pr", "#7", "--no-evidence",
                            "--next-action", "Run `/dk-swarm` for Stage 2."))
    assert closed["closed"] and closed["pointer"] == 2
    text = (project.feature / "stage-status.md").read_text()
    assert "## Stage 1 — Setup ✅" in text and "**PR**: #7" in text
    assert "| no runtime state changed | Stage 1 | — |" in text
    assert text.rstrip().splitlines()[-1] == "**Next action**: Run `/dk-swarm` for Stage 2."
    events = (project.repo / ".dk" / "runs" / "events.jsonl").read_text()
    assert '"event": "stage.close"' in events

    again = result(project("stage", "status", "--feature", FEATURE, "--json"))
    assert again["current_stage"] == 2 and again["next_action"] == "Run `/dk-swarm` for Stage 2."
    project("stage", "close", "--feature", FEATURE, "--stage", "1", "--next-action", "x", code=2)  # immutable

    refused = result(project("stage", "close", "--feature", FEATURE, "--json", "--next-action", "x", code=1))
    assert {b["id"] for b in refused["blocking"]} == {"T003", "T004", "T005", "T007", "T008"}  # T006 is a tagged deferral
    assert (project.feature / "stage-status.md").read_text() == text


def test_stage_status_without_a_file_is_nothing_to_check(project):
    (project.feature / "stage-status.md").unlink()
    out = result(project("stage", "status", "--feature", FEATURE, "--json", code=3))
    assert out["stage_status_exists"] is False


def test_stage_status_flags_a_missing_next_action(project):
    path = project.feature / "stage-status.md"
    path.write_text(path.read_text().replace("**Next action**: Run `/dk-implement` for Stage 1.\n", ""))
    project("stage", "status", "--feature", FEATURE, code=1)


def test_unknown_feature_is_a_usage_error(project):
    project("tasks", "--feature", "999", code=2)


# ---- operator signals (826, T003): red until T004 adds the three signals to `stage status`

def _note(project, task: str, text: str) -> None:
    (project.feature / "verification").mkdir(exist_ok=True)
    (project.feature / "verification" / f"{task}.md").write_text(text, encoding="utf-8")


def test_stage_status_lists_due_items_and_stale_signals(project):
    _note(project, "T004", "- [ ] Due 2020-01-01T00:00Z — old re-check\n"
                           "- [ ] Due 2099-01-01 — far numbers\n"
                           "- [x] Due 2020-01-02T00:00Z — already done\n")
    _note(project, "T099", "- [ ] Due 2020-02-01T00:00Z — orphan note\n")  # T099 is not in tasks.md
    (project.feature / "build-plan.md").write_text("# Build plan\n\nStage 1: T001, T002. Stage 2: T004-T008.\n")
    with (project.feature / "tasks.md").open("a") as fh:
        fh.write("- [ ] T009 Add a new row no stage holds — `src/app/new.py`\n")

    payload = result(project("stage", "status", "--feature", FEATURE, "--json"))
    due = [(d["task"], d["due"], d["what"], d["overdue"]) for d in payload["due"]]
    assert due == [("T004", "2020-01-01T00:00Z", "old re-check", True),
                   ("T099", "2020-02-01T00:00Z", "orphan note", True),
                   ("T004", "2099-01-01", "far numbers", False)]
    assert payload["build_plan_missing"] == ["T003", "T009"]
    assert payload["unstaged"] == ["T009"]

    human = project("stage", "status", "--feature", FEATURE).stdout
    assert "Due: T004 2020-01-01T00:00Z OVERDUE — old re-check" in human
    assert "Due: T099 2020-02-01T00:00Z OVERDUE — orphan note" in human
    assert "Due: T004 2099-01-01 — far numbers" in human
    assert "already done" not in human
    assert "build-plan.md does not name T003" in human and "re-run /dk-analyze --for-build" in human
    assert "not in any stage: T009" in human


def test_a_range_in_the_build_plan_names_every_id_in_it(project):
    (project.feature / "build-plan.md").write_text("# Build plan\n\nT001-T008 in order.\n")
    payload = result(project("stage", "status", "--feature", FEATURE, "--json"))
    assert payload["build_plan_missing"] == []


def test_stage_status_signals_change_no_exit_code_and_stay_before_the_result(project):
    _note(project, "T004", "- [ ] Due 2020-01-01T00:00Z — old re-check\n")
    (project.feature / "build-plan.md").write_text("T001-T002\n")
    out = project("stage", "status", "--feature", FEATURE, "--json", code=0)
    lines = [json.loads(line) for line in out.stdout.splitlines() if line.strip()]
    assert lines[-1].get("event") == "result"
    assert lines[-1]["due"] and lines[-1]["build_plan_missing"]
    human = project("stage", "status", "--feature", FEATURE, code=0).stdout
    assert "OVERDUE" in human
    assert human.rstrip().splitlines()[-1].startswith("Next action:")


def test_stage_status_without_notes_or_plan_is_unchanged(project):
    payload = result(project("stage", "status", "--feature", FEATURE, "--json"))
    assert payload["due"] == []
    assert payload["build_plan_missing"] is None
    assert payload["unstaged"] == []
    human = project("stage", "status", "--feature", FEATURE).stdout
    assert "Due:" not in human and "build-plan.md" not in human and "not in any stage" not in human
    assert human.rstrip().splitlines()[-1] == "Next action: Run `/dk-implement` for Stage 1."


# ---- unclosed stage signal (830, T002): red until T004 adds `unclosed` to `stage status`

RED_830 = "red until T004: stage status has no `unclosed` key or line"
CLOSED_BY = "a" * 40 + " · CI https://ci.example/run/1 · success · recorded 2026-10-25T10:00Z"


def _past_stage_1(project) -> None:
    """The #824 shape: Stage 1's rows all landed (T001 ticked, T002 landed but unticked), heading still ⏳,
    pointer on Stage 2."""
    path = project.feature / "stage-status.md"
    text = path.read_text().replace("**Current stage pointer**: Stage 1", "**Current stage pointer**: Stage 2")
    path.write_text(text.replace("Run `/dk-implement` for Stage 1.", "Run `/dk-swarm` for Stage 2."))


def _closed_by(project) -> None:
    path = project.feature / "stage-status.md"
    path.write_text(path.read_text().replace("**Task range**: T001-T002\n",
                                             f"**Task range**: T001-T002\n**Closed by**: {CLOSED_BY}\n"))


def _unclosed_lines(human: str) -> tuple[list[str], int]:
    lines = human.splitlines()
    nxt = next(i for i, line in enumerate(lines) if line.startswith("Next action:"))
    return [line for line in lines[:nxt] if "Stage 1" in line and "not closed" in line], nxt


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=RED_830)
def test_stage_status_names_a_stage_whose_tasks_all_landed_but_never_closed(project):
    _past_stage_1(project)
    payload = result(project("stage", "status", "--feature", FEATURE, "--json"))
    assert payload.get("unclosed") == [{"number": 1, "title": "Setup", "exit_gate_type": "code-only-safe",
                                        "evidence": False, "waits": ["exit-gate evidence"]}], payload
    human = project("stage", "status", "--feature", FEATURE, code=0).stdout
    found, nxt = _unclosed_lines(human)
    assert len(found) == 1 and "every task landed" in found[0], human
    assert human.splitlines()[nxt] == "Next action: Run `/dk-swarm` for Stage 2."


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=RED_830)
def test_an_unclosed_stage_with_evidence_is_ready(project):
    _past_stage_1(project)
    _closed_by(project)
    payload = result(project("stage", "status", "--feature", FEATURE, "--json"))
    entries = payload.get("unclosed")
    assert entries and entries[0]["number"] == 1, payload
    assert entries[0]["evidence"] is True and entries[0]["waits"] == []
    found, _ = _unclosed_lines(project("stage", "status", "--feature", FEATURE).stdout)
    assert len(found) == 1 and "ready" in found[0] and "dkify stage close --stage 1" in found[0], found


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=RED_830)
def test_an_unsigned_sign_off_is_what_it_waits_on(project):
    _past_stage_1(project)
    _closed_by(project)  # evidence present: the sign-off is the only thing left
    tasks_md = project.feature / "tasks.md"
    tasks_md.write_text(tasks_md.read_text().replace(
        "- [ ] T002 [P] Add the lint config", "- [ ] ⏸ T002 (deferred — operator-sign-off: ops approves) Add the lint config"))
    log = project.repo / ".dk" / "runs" / "tasks.jsonl"  # T002 is held, not landed
    log.write_text("".join(line + "\n" for line in log.read_text().splitlines() if '"T002"' not in line))
    (project.feature / "verification").mkdir(exist_ok=True)
    (project.feature / "verification" / "T002.md").write_text("")
    payload = result(project("stage", "status", "--feature", FEATURE, "--json"))
    entries = payload.get("unclosed")
    assert entries and entries[0]["number"] == 1, payload
    assert len(entries[0]["waits"]) == 1 and "T002" in entries[0]["waits"][0], entries
    found, _ = _unclosed_lines(project("stage", "status", "--feature", FEATURE).stdout)
    assert len(found) == 1 and "T002" in found[0], found


def test_open_stages_with_unlanded_tasks_are_not_unclosed(project):
    # Stage 1 has an unlanded task (T001 unticked, no attempt) and Stage 2 has several: nothing is unclosed.
    tasks_md = project.feature / "tasks.md"
    tasks_md.write_text(tasks_md.read_text().replace("- [x] T001", "- [ ] T001"))
    payload = result(project("stage", "status", "--feature", FEATURE, "--json"))
    assert payload.get("unclosed", []) == []
    human = project("stage", "status", "--feature", FEATURE).stdout
    assert "not closed" not in human
    assert human.rstrip().splitlines()[-1] == "Next action: Run `/dk-implement` for Stage 1."
