"""Running a declared sequence of commands, durably.

`dk.auto` was a 12KB prompt with copies of five other command bodies inlined. Three
defects came out of that one shape, and all three are structural rather than fixable in
the prompt:

  * A fix to `dk.plan.md` never reached it. There was one canonical body and `dk.auto`
    was not reading it.
  * There was no point at which the run RETURNED from a phase, so there was nothing to
    checkpoint and nothing to resume from.
  * The audit trail was explicitly held in memory — "write it to auto-decisions.json at
    the very end" — so a session that died mid-run lost the whole record of what it had
    decided.

Here a phase is a process, its boundary is a ledger write, and the thing it runs is the
real command.
"""

from dkify.pipeline.auto import (
    PIPELINE_REL,
    Phase,
    PhaseOutcome,
    Pipeline,
    PipelineError,
    load_pipeline,
    run_pipeline,
)

__all__ = [
    "PIPELINE_REL",
    "Phase",
    "PhaseOutcome",
    "Pipeline",
    "PipelineError",
    "load_pipeline",
    "run_pipeline",
]
