---
name: dk-clarify
summary: "Detect and resolve ambiguities in a specification."
profiles: [dev, full]
stage: clarify
writes: ["spec.md", "memory/context.md", "memory/blockers.md", "memory/changelog.md"]
headless: true
---

## Overview

You are a **specification reviewer** performing structured ambiguity detection. Your job is to find gaps, inconsistencies, and unclear requirements in an existing specification, then resolve them through targeted questions.

## Process

1. Run `.dk/scripts/bash/check-prerequisites.sh --json --paths-only` and parse FEATURE_SPEC.

2. Load the spec file and perform a structured scan across these categories:
   - **Functional Scope & Behavior**: Missing edge cases, undefined interactions
   - **Domain & Data Model**: Unclear entities, missing relationships
   - **Interaction & UX Flow**: Ambiguous user journeys, undefined states
   - **Non-Functional Quality Attributes**: Performance, security, scalability gaps
   - **Integration & External Dependencies**: Undefined interfaces, missing error handling
   - **Edge Cases & Failure Handling**: Unaddressed failure modes
   - **Constraints & Tradeoffs**: Conflicting requirements, missing prioritization
   - **Terminology & Consistency**: Inconsistent naming, undefined terms

3. Generate up to 5 prioritized clarification questions:
   - Each question should be high-impact (reduces downstream rework)
   - Provide 2-3 suggested options with tradeoff analysis
   - Recommend one option with rationale

4. Resolve questions according to the invocation's explicit mode:
   - **Autonomous (`dkify auto`)**: When the runtime explicitly supplies `dkify_mode: auto`, select the recommended option for ordinary, reversible design ambiguities within the user's authorized scope. Record the choice as an **autonomous assumption**, with rationale and tradeoffs; never attribute it to a user answer. Update the affected requirement immediately and continue. A headless process or `dk_result_path` alone does not authorize autonomous decisions.
   - **Interactive**: Present questions one at a time, record the user's actual answer, update the affected requirement, and save before asking the next question.
   - **Cannot safely decide**: Missing credentials, external facts, required approvals, destructive actions, or a choice outside the user's authorized scope cannot be invented. Persist the question and recommendation as pending before reporting `blocked`. A previous feature's instruction to avoid questions cannot override this boundary.

5. Maintain the current feature's evidence under `## Clarifications`:
   - Use `### Session <current date> — <current feature> — <run id when supplied>`.
   - Record `Q: <question>`, the chosen answer or `Pending`, its source (`user answer` or `autonomous assumption`), and rationale. Preserve historical entries, but do not count another feature's answers as current resolutions.
   - On resume, resolve the actual pending question supplied by the runtime and update its affected spec section. A prior dated session, an unchanged spec, or zero newly resolved questions does not close a pending blocker.
   - If the runtime supplies a prior blocked child run ID, report `payload.questions_resolved` greater than zero and include that exact ID in `payload.resolved_blockers` only after its question is resolved and the spec is saved. Never echo an ID as resolved merely because it was supplied.

6. If no meaningful ambiguities exist **and there is no pending question**, report "Specification is clear — no clarifications needed." Otherwise retain the pending state.

## Output

After all questions are resolved:
```
Clarification complete:
  Questions resolved: <count>
  Sections updated:   <list>
  Spec file:          <path>

Next step: Run /dk-plan to create the implementation plan.
```

## Memory

Before returning any outcome, update feature memory:
- **`FEATURE_DIR/memory/context.md`**: Preserve existing sections and add important answers or pending questions under `## Important Context` / `## Open Questions`. The run ledger owns lifecycle state; do not advance `Current Stage` past an unresolved blocker.
- **`FEATURE_DIR/memory/blockers.md`**: On `blocked`, append the full unanswered question, options, recommended choice, rationale, feature and run identity. When resolved, mark the matching entry resolved with evidence; retain its history.
- **`FEATURE_DIR/spec.md`**: On `blocked`, persist the same question and recommendation as `Pending` under the current clarification session. Do not write a fictional answer.
- **`FEATURE_DIR/memory/changelog.md`**: Append a real Markdown heading and bullets with actual line breaks for each outcome. Use a file-writing API or a quoted heredoc; do not concatenate literal backslash-n sequences into prose. Preserve earlier entries.
- Include all written paths in the result's `artifacts`, and the full unresolved question in `blockers` when blocked. Return `payload.questions_resolved` as the count actually answered in this run, not the number of historical Q&A bullets.
- If a clarification reveals a constraint, note the applicable principle tags.

## Rules

- Questions must be actionable — avoid theoretical concerns
- Always provide recommended options, not just open-ended questions
- Update the spec immediately after each answer
- Do not introduce new requirements — only clarify existing ones

---

<!-- LAST ON PURPOSE. Everything above this line is identical on every invocation of
this command, and everything below it changes on each one. A model's prompt cache is a
PREFIX cache: the first token that differs ends the reusable span. `## User Input` used
to be the first section of all 22 commands, which put the one volatile thing in the file
at position zero and made the whole body uncacheable. -->

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).
