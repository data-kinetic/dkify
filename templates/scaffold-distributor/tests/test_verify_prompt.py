"""A `[intent:verify]` task's implementer prompt must ask for evidence and forbid code
changes — the engine's own G3 gate (`dkify.pipeline.implement`) rejects a `done` verify
task whose `result.artifacts`/`result.payload` is empty, and dkd never told the model
that. See `dkd.agent.prompts.system_prompt` and `dkd.agent.prompts._VERIFY_INSTRUCTIONS`.
"""

from __future__ import annotations

from dkd.agent.prompts import system_prompt
from dkd.tasks import Task


def _task(*, intent: str = "change") -> Task:
    return Task(
        task_id="T001",
        feature="x",
        kind="test" if intent == "verify" else "code",
        phase_label="Phase 3 — User Story (P1)",
        parallelizable=False,
        description="Check that the CLI rejects an unknown --task id.",
        intent=intent,
    )


def test_verify_prompt_demands_evidence_and_forbids_code_changes() -> None:
    prompt = system_prompt(_task(intent="verify"))
    lowered = prompt.lower()
    assert "do not add or change code" in lowered
    assert "payload" in lowered
    assert "artifacts" in lowered
    # The no-evidence rejection must be spelled out, not merely implied.
    assert "rejected" in lowered


def test_verify_prompt_tells_the_model_to_use_existing_code_and_tests() -> None:
    prompt = system_prompt(_task(intent="verify"))
    lowered = prompt.lower()
    assert "existing code" in lowered
    assert "run" in lowered  # run the tests / a targeted command
    assert "grep" in lowered


def test_change_task_prompt_has_no_verify_instructions() -> None:
    prompt = system_prompt(_task(intent="change"))
    assert "verify task" not in prompt.lower()
    assert "do not add or change code" not in prompt.lower()


def test_verify_prompt_still_carries_the_task_description() -> None:
    prompt = system_prompt(_task(intent="verify"))
    assert "Check that the CLI rejects an unknown --task id." in prompt
