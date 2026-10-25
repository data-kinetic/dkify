"""Issue #824 reproduction (planning evidence, red on origin/main f87126ed).

Stage 1's tasks have all landed, yet its heading is still ⏳, and the pointer has moved on to Stage 2 (in the report:
Stages 9, 10 and 11). Neither `dkify stage status` nor the SessionStart brief says so, so a cold session cannot tell
"waiting on exit-gate evidence" from "never closed".
"""

from __future__ import annotations

import json
import subprocess
import sys

from test_tasks_graph_stage import DKIFY, FEATURE, project, result  # noqa: F401


def _pointer_past_stage_1(project) -> None:
    path = project.feature / "stage-status.md"
    text = path.read_text().replace("**Current stage pointer**: Stage 1", "**Current stage pointer**: Stage 2")
    path.write_text(text.replace("Run `/dk-implement` for Stage 1.", "Run `/dk-swarm` for Stage 2."))


def test_stage_status_names_a_stage_whose_tasks_all_landed_but_never_closed(project) -> None:
    _pointer_past_stage_1(project)
    payload = result(project("stage", "status", "--feature", FEATURE, "--json"))
    assert [s["number"] for s in payload.get("unclosed", [])] == [1], payload  # main: no such key
    human = project("stage", "status", "--feature", FEATURE).stdout
    assert "Stage 1" in human.split("\n", 2)[2], human  # main: Stage 1 appears only on the dashboard line


def test_the_session_brief_names_it_too(project) -> None:
    _pointer_past_stage_1(project)
    subprocess.run(["git", "switch", "-q", "-c", FEATURE], cwd=project.repo, check=True)
    out = subprocess.run([str(DKIFY), "hook", "brief"], cwd=project.repo, capture_output=True, text=True, timeout=30,
                         input=json.dumps({"cwd": str(project.repo)}))
    context = json.loads(out.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "Stage 1" in context, context  # main: only the feature line, the Next action and the principles line
