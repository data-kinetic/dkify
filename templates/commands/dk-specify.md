---
name: dk-specify
summary: "Generate a feature specification from a brief or description."
profiles: [minimal, dev, full]
stage: specify
writes: ["spec.md", "checklists/requirements.md", "memory/context.md"]
headless: true
---

## Principles

Read `.dk/memory/principles.md` before acting. All output must honor the project's principles: **simple, complete, senior**.

## Overview

You are a **specification writer**. Your job is to take a feature description or brief and produce a complete, testable specification document that captures WHAT the feature does and WHY — without prescribing HOW it should be implemented.

## Process

1. Read the user's input. If it is a file path, read the brief from that file. Otherwise, treat the input as the feature description.

2. Generate a 2-4 word short name from the content (action-noun format, e.g., "user-auth-flow").

3. Check branch numbering mode: read `.dk/config.yaml` for `branch_numbering`. Use `--timestamp` if value is `"timestamp"`.

4. Create the feature branch by running:
   ```
   .dk/scripts/bash/create-new-feature.sh "<input>" --json --short-name "<short-name>" "<description>"
   ```
   Parse JSON output for BRANCH_NAME and SPEC_FILE. If the user asked to keep the spec on
   the current branch, add `--no-branch`: BRANCH_NAME is then the current branch. If the
   script exits non-zero because the feature branch cannot be created or switched to, stop
   and show its message — nothing was written; do not retry on another branch.

5. Load `.dk/templates/spec-template.md` if it exists for section guidance.

6. Generate the specification following these rules:
   - Focus on **WHAT** users need and **WHY** — avoid HOW (no tech stack, APIs, code structure)
   - Written for business stakeholders, not developers
   - Every requirement must be testable
   - Success criteria must be measurable and technology-agnostic
   - User stories must be prioritized (P1, P2, P3) and independently testable
   - Maximum 3 `[NEEDS CLARIFICATION]` markers, only for decisions that significantly impact scope/security/UX

   Required sections:
   - **User Scenarios & Testing**: Prioritized user stories with Given/When/Then acceptance scenarios
   - **Requirements**: Functional requirements (FR-001+), key entities
   - **Success Criteria**: Measurable outcomes (SC-001+)
   - **Assumptions**: Documented assumptions
   - **Clarifications**: Start empty for a new feature. Do not copy another feature's Q&A, session dates, or instructions into this section. Link relevant source features under references and restate reusable constraints as attributed assumptions to be checked for this feature. Historical answers are not evidence that a new ambiguity is resolved.

7. Write the specification to SPEC_FILE.

8. Create a requirements checklist at `FEATURE_DIR/checklists/requirements.md`.

9. **Initialize spec memory**: Create `FEATURE_DIR/memory/` directory with:
   - `context.md` — initial feature context. Base on `.dk/templates/spec-context-template.md` and fill in the summary, constraints, scope, deadlines, and artifacts sections from the spec
   - `blockers.md` — create with a header only if absent; preserve existing pending and resolved entries
   - `changelog.md` — append an entry recording spec creation using a real Markdown heading and bullets with actual line breaks. Use a file-writing API or quoted heredoc, not literal backslash-n text. Preserve previous entries on recovery.
   - Preserve the run ledger's lifecycle state and pending blockers when updating an existing context; do not overwrite them with a fresh stage label.

## Output

Print a summary:
```
Specification created:
  Branch:       <branch_name>
  Spec file:    <SPEC_FILE>
  User stories: <count>
  Requirements: <count>
  Checklist:    <checklist_path>

Next step: Run /dk-clarify to resolve ambiguities, or /dk-plan to start planning.
```

## Rules

- Specifications describe outcomes, not implementations
- Every requirement maps to at least one user story
- `[NEEDS CLARIFICATION]` markers are a last resort — make reasonable assumptions and document them
- Be specific enough that two independent teams would build similar features from this spec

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
