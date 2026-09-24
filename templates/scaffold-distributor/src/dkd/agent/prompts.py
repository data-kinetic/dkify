"""System-prompt assembly. Pulls verbatim from .dk/memory/principles.md."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from dkd.tasks import Task
from dkd.telemetry.schema import PriorAttemptSummary

SENTINEL = "<<DKD_COMPLETE>>"

#: Kept word-for-word with `dkify.pipeline.reviewer.GREEN_GATES_NIT_RULE` (the prompt the
#: live dkd judge receives); duplicated because dkd must import without dkify.
GREEN_GATES_NIT_RULE = (
    "When every gate is green, inability to verify something from the diff alone is a "
    "nit, not a blocker; block only on concrete defects you can point to."
)

#: Each prior attempt's diff is capped: context for the next model, not a transcript.
PRIOR_DIFF_MAX_CHARS = 8_000


def _render_prior_attempts(prior: Sequence[PriorAttemptSummary]) -> str:
    """Render the 'What went wrong on prior attempts' section. Empty string
    when prior is empty (no header rendered, per FR-014)."""
    if not prior:
        return ""
    lines: list[str] = ["## What went wrong on prior attempts", ""]
    for p in sorted(prior, key=lambda x: x.attempt_index):
        # FR-024: chronological order. FR-013: blockers as numbered sub-list,
        # no score/nits/raw_response_id. When no blockers, render top error.
        lines.append(
            f"### Attempt {p.attempt_index} — alias `{p.alias}` → outcome={p.outcome}"
        )
        if p.blockers:
            lines.append("Reviewer blockers:")
            for i, b in enumerate(p.blockers, start=1):
                lines.append(f"{i}. {b}")
        elif p.top_error_pattern:
            lines.append(f"Top tool-error pattern: `{p.top_error_pattern}`")
        else:
            lines.append("(no specific blockers; reviewer simply rejected)")
        diff = getattr(p, "diff", None)
        if diff:
            if len(diff) > PRIOR_DIFF_MAX_CHARS:
                diff = diff[:PRIOR_DIFF_MAX_CHARS] + "\n[diff truncated]"
            reset = getattr(p, "tree_reset", None)
            ref = getattr(p, "snapshot_ref", None)
            kept = tuple(getattr(p, "unreverted", ()) or ())
            if reset is True and kept:
                lines.append(
                    "Diff that attempt produced. It has been discarded EXCEPT in these files, "
                    "which existed before the task and were NOT reverted (they still hold "
                    "whatever the attempt did to them): " + ", ".join(f"`{k}`" for k in kept)
                    + ". Everything else is back at the task's starting state"
                    + (f" (a copy is kept at `{ref}`)" if ref else "") + ":"
                )
            elif reset is True:
                lines.append(
                    "Diff that attempt produced. It has been DISCARDED: the tree is back at "
                    "the task's starting state, so re-create what was right and fix what the "
                    "blockers name" + (f" (a copy is kept at `{ref}`)" if ref else "") + ":"
                )
            elif reset is False:
                note = getattr(p, "reset_note", None)
                lines.append(
                    "Diff that attempt produced. The tree was NOT reset"
                    + (f" ({note})" if note else "")
                    + ": these changes are STILL in the working tree, so build on or correct "
                    "them rather than re-creating them:"
                )
            else:
                lines.append("Diff that attempt produced:")
            lines.append("```diff")
            lines.append(diff.rstrip("\n"))
            lines.append("```")
        lines.append("")
    lines.append(
        "Address these issues directly. If a prior attempt was stuck on a tool, "
        "consider trying a different tool (e.g. str_replace_editor instead of "
        "apply_patch) for that change."
    )
    return "\n".join(lines).rstrip() + "\n"


_INSTRUCTIONS = """\
You are dkd, an automated coding agent that executes one dk task end-to-end.

Operating rules:
1. Make only the changes required to complete the assigned task — no speculative refactors.
2. Use the provided tools to inspect and modify the repo:
   - read_file, list_dir, grep — discovery
   - apply_patch — multi-line / structural edits via unified diff
   - str_replace_editor — single-line / block replacements via exact-string match;
     PREFER THIS for small edits where exact quoting is easier than diff math
   - run_bash — shell commands (sandboxed; network egress and remote-pushing
     git operations are denied by the dispatcher's denylist policy)
   When apply_patch fails twice on the same hunk, switch to str_replace_editor for
   that change; quote a unique block from the file you just read.
3. When you believe the task is complete and all relevant tests pass, emit a final assistant
   message containing the literal sentinel `{sentinel}` on its own line. Do not call further
   tools after the sentinel.
4. Stay inside the repo root. Do not push to any remote. Do not modify .git/, .env*, or
   .dk/telemetry/ directly.
5. The verification gate runs after you emit the sentinel: ruff, mypy, pytest, and an
   independent reviewer. If any fail, the run is rolled back. Make sure your changes pass.
6. Do not include any LLM model name (yours or others) in code, comments, commit messages,
   or generated text.
7. The project's gate toolchain is the venv on your PATH (.dk/.venv or $DK_VENV).
   Never install packages or change interpreters outside it: no global/user pip installs,
   no pyenv/brew/pipx/npm -g, no sudo. If a gate fails because a tool or dependency is
   missing, report that as a blocker instead of installing it globally.
"""

#: A verify-intent task (`[intent:verify]`) is an inspection, not an implementation. The
#: engine's own G3 gate (`dkify.pipeline.implement`) rejects it before commit unless the
#: result's `artifacts` or `payload` is non-empty — a good prose `summary` is not evidence.
#: Every dkd verify task was rejected before this existed: the implementer prompt never
#: asked for evidence, so the model wrote a summary and nothing else. This is worded to
#: match the contract the engine itself enforces.
_VERIFY_INSTRUCTIONS = """\
## This is a verify task — prove it, do not build it

This task's intent is `verify`, not `change`. Your job is to check whether each claim in
the task's description already holds, using the EXISTING code and tests:
- run the relevant tests, or a targeted command that exercises the claim;
- grep for the behavior, config, or guard the claim depends on;
- read the file and line that implements it.

Do NOT add or change code or tests. A verify task that edits the tree is doing a change
task's job, not this one.

Before the completion sentinel, write your evidence into the result file's `payload`
and/or `artifacts` — this is REQUIRED, not optional:
- `payload`: an object mapping each claim you checked to the evidence for it — the
  command you ran and its trimmed output, or a path:line reference. For example, a key
  naming the claim ("the CLI rejects a missing --task") mapped to a value naming the
  command and its trimmed output ("ran dkify implement run --task bogus; exit 2, stderr:
  unknown task bogus").
- `artifacts`: any file(s) your evidence points at, if that reads more naturally than a
  payload entry.

A `done` result with an empty `payload` and no `artifacts` is rejected outright — narration
in `summary` alone does not count as evidence.
"""


def system_prompt(task: Task, *, principles_path: Path | str | None = None) -> str:
    project_principles = ""
    if principles_path is not None:
        try:
            project_principles = Path(principles_path).read_text(encoding="utf-8")
        except FileNotFoundError:
            project_principles = ""

    parts = [
        _INSTRUCTIONS.format(sentinel=SENTINEL),
        "",
        "## Project principles (verbatim)",
        project_principles or "(no principles.md present)",
        "",
        "## Task",
        f"id: {task.task_id}",
        f"feature: {task.feature}",
        f"phase: {task.phase_label}",
        f"kind: {task.kind}",
    ]
    if task.story_label:
        parts.append(f"story: {task.story_label}")
    if task.file_paths:
        parts.append("files referenced: " + ", ".join(task.file_paths))
    parts += ["", "## Description", task.description]
    if task.intent == "verify":
        parts += ["", _VERIFY_INSTRUCTIONS.rstrip()]
    return "\n".join(parts) + "\n"


def reviewer_prompt(
    task: Task,
    diff: str,
    gate_summary: str,
    *,
    principles_path: Path | str | None = None,
    transcript_summary: str | None = None,
) -> str:
    """Reviewer-side instruction. The reviewer must return strict JSON with fields:
    {model, score (1-5), approved (bool), blockers: [string], nits: [string]}.

    003 addition: when `transcript_summary` is non-empty, include it in a
    "## Execution transcript" section so the reviewer can verify operational
    acceptance criteria (e.g., a `cat` confirmation step) without rejecting
    work for lack of evidence.
    """
    project_principles = ""
    if principles_path is not None:
        try:
            project_principles = Path(principles_path).read_text(encoding="utf-8")
        except FileNotFoundError:
            project_principles = ""

    parts = [
        "You are an independent reviewer for an automated coding run. Judge the diff "
        "below strictly against the task's acceptance criteria and the project "
        "principles. Reject if the work is incomplete, introduces regressions, or "
        "violates principles. Return STRICT JSON only with fields: model, score "
        "(1-5), approved (bool), blockers (array of strings), nits (array of strings). "
        "Approved=true requires no blockers AND score>=3. " + GREEN_GATES_NIT_RULE,
        "",
        f"## Project principles (verbatim)\n{project_principles or '(none)'}",
        "",
        f"## Task\n{task.task_id} ({task.phase_label}): {task.description}",
        "",
        f"## Gate summary\n{gate_summary}",
    ]
    if transcript_summary:
        # Per FR-018, only render the section header when content is non-empty.
        parts.extend(["", f"## Execution transcript\n{transcript_summary}"])
    parts.extend(["", f"## Diff\n```diff\n{diff}\n```"])
    return "\n".join(parts) + "\n"
