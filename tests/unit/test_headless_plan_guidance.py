"""A headless `/dk-plan` (no person to ask) answers ordinary open markers as recorded assumptions and writes the plan;
a fact only a person has stops the run with a `Stopped:` line and no plan (#802). The body is prose, so the test
holds it to the words it must contain. The behaviour tests are red until T004 rewrites step 2, the Rules and the Output."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from dkify.render import for_agent, invocation, split_frontmatter

COMMANDS = Path(__file__).resolve().parents[2] / "src" / "dkify" / "share" / "commands"
AGENTS = ("claude", "codex")
BUDGET = 9216
# sha256 of the source files as of f87126ed (T002): /dk-auto and /dk-clarify must not change in this feature.
UNCHANGED = {
    "dk-auto": "e1b226c3f0229efb92b767dbc948cdd399252920f7acbd183da93fe55b1909be",
    "dk-clarify": "5975cbe5fccd23396d759d339b59cd0b2f3e5d131c9b7b7f2f9f6917fa4d7dd7",
}
RED = "red until T004: dk-plan.md still stops on open markers when no person can answer them"


def _body(agent: str) -> str:
    return for_agent(split_frontmatter((COMMANDS / "dk-plan.md").read_text(encoding="utf-8"))[1], agent)


def _block(body: str, start: str, end: str) -> str:
    """The text from the line starting `start` up to the line starting `end` (or the end of the body)."""
    lines = body.splitlines()
    first = next((i for i, line in enumerate(lines) if line.startswith(start)), len(lines))
    last = next((i for i, line in enumerate(lines) if i > first and line.startswith(end)), len(lines))
    return "\n".join(lines[first:last])


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=RED)
@pytest.mark.parametrize("agent", AGENTS)
def test_dk_plan_answers_open_markers_when_no_one_can_ask(agent: str) -> None:
    step = _block(_body(agent), "2. ", "3. ")
    lowered = step.lower()
    assert "[NEEDS CLARIFICATION]" in step and "Pending" in step
    for need in ("(source: assumption)", "## Clarifications", "Stopped:"):
        assert need in step, need
    assert "no person" in lowered or "headless" in lowered, "step 2 names no no-one-to-ask condition"
    assert invocation("dk-clarify", agent) in step, "the interactive case no longer names /dk-clarify"
    assert "plan.md" in step, "step 2 does not say that no plan is written when it stops"


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=RED)
@pytest.mark.parametrize("agent", AGENTS)
def test_dk_plan_reports_its_assumptions(agent: str) -> None:
    body = _body(agent)
    assert "Assumptions:" in _block(body, "## Output", "## User input")
    rules = _block(body, "## Rules", "## Output")
    assert "## Clarifications" in rules, "the Rules do not allow `## Clarifications` entries"
    assert "Never change `spec.md` here, except to note a contradiction" not in rules


@pytest.mark.parametrize("agent", AGENTS)
def test_dk_plan_body_stays_within_the_command_budget(agent: str) -> None:
    size = len(_body(agent).encode("utf-8"))
    assert size <= BUDGET, f"{size} bytes > {BUDGET}"


@pytest.mark.parametrize("name", sorted(UNCHANGED))
def test_dk_auto_and_dk_clarify_are_unchanged(name: str) -> None:
    digest = hashlib.sha256((COMMANDS / f"{name}.md").read_bytes()).hexdigest()
    assert digest == UNCHANGED[name], f"{name}.md changed; this feature edits dk-plan.md only"
