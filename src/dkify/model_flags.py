"""The model flags every task runner shares (#414): `--force-model`, `--escalate-to`,
`--no-escalate`, and `--model` as a deprecated spelling of `--force-model`.

  --force-model <lane>  every task runs on that lane, pinned: no escalation. It overrides
                        the allocation (`[model:]` markers, `/dk-allocate`'s lanes), and says so.
  --escalate-to <lane>  a stuck task retries on that lane instead of its `[fallback:]`/the
                        kind's chain. First attempts are untouched.
  --no-escalate         one attempt per task for this run.

Used by `dkify implement run` and `dkify swarm run`; dkd's `run` has the same four, and
`dkify distributor run` passes them through.
"""

from __future__ import annotations

from dataclasses import dataclass

import typer

FORCE_HELP = ("Run EVERY task on this lane (fast, docs, mid, premium), pinned: no "
              "escalation. Overrides the allocation ([model:] markers and /dk-allocate).")
ESCALATE_TO_HELP = ("A task that fails for a model reason retries on this lane instead of "
                    "its [fallback:] lane or the kind's chain. First attempts are unchanged.")
NO_ESCALATE_HELP = "One attempt per task for this run, whatever execution.escalate says."
MODEL_HELP = "Deprecated: use --force-model."


@dataclass(frozen=True)
class ModelFlags:
    force_model: str | None = None
    escalate_to: str | None = None
    no_escalate: bool = False

    def argv(self) -> list[str]:
        """The flags as a command line, to re-run with the same choice."""
        return [*([f"--force-model {self.force_model}"] if self.force_model else []),
                *([f"--escalate-to {self.escalate_to}"] if self.escalate_to else []),
                *(["--no-escalate"] if self.no_escalate else [])]


def _lane(name: str | None) -> str | None:
    from dkify.pipeline.retry_policy import lanes

    return lanes().canonical(name) if name else name


def contradiction(*, force_model: str | None, model: str | None, escalate_to: str | None,
                  no_escalate: bool) -> str | None:
    """Why this combination cannot run, or None. Names are compared as lanes: `--model
    sonnet --force-model mid` agree."""
    if model and force_model and _lane(model) != _lane(force_model):
        return f"--model {model} and --force-model {force_model} disagree; pass one."
    forced = force_model or model
    if forced and (escalate_to or no_escalate):
        return ("--force-model already pins every task (no escalation); drop "
                + ("--escalate-to." if escalate_to else "--no-escalate."))
    if escalate_to and no_escalate:
        return "--escalate-to and --no-escalate contradict each other; pass one."
    return None


def resolve_flags(*, force_model: str | None, model: str | None, escalate_to: str | None,
                  no_escalate: bool, warn) -> ModelFlags:
    """Validate the combination and print the warnings. `warn(text)` prints one line.
    Raises `typer.Exit(2)` on a contradiction."""
    if model:
        warn("--model is deprecated and will be removed: use --force-model (the same "
             "behaviour — every task on that lane, pinned).")
    problem = contradiction(force_model=force_model, model=model, escalate_to=escalate_to,
                            no_escalate=no_escalate)
    if problem:
        warn(problem)
        raise typer.Exit(2)
    force_model = force_model or model
    if force_model:
        warn(f"--force-model {force_model} overrides the allocation: every task runs on "
             f"{force_model}, ignoring [model:] markers and /dk-allocate's lanes, and no task "
             "escalates.")
    return ModelFlags(force_model=force_model, escalate_to=escalate_to, no_escalate=no_escalate)
