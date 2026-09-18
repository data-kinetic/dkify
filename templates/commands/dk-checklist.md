---
name: dk-checklist
summary: "Generate a pre-merge verification checklist."
profiles: [minimal, dev, full]
writes: ["checklists/pre-merge.md"]
---

## Overview

You are a **checklist generator**. Your job is to create a pre-merge verification checklist that ensures all specification requirements are met before the feature branch is merged.

## Process

1. Run `.dk/scripts/bash/check-prerequisites.sh --json --require-tasks --include-tasks`.

2. Read `spec.md`, `plan.md`, `tasks.md`, and any existing checklists in `FEATURE_DIR/checklists/`.

3. Load `.dk/templates/checklist-template.md` for the checklist format and category structure.

4. Generate a checklist covering:

   **Functional Completeness**:
   - [ ] Each user story's acceptance criteria verified
   - [ ] All requirements (FR-001+) implemented
   - [ ] Edge cases handled

   **Technical Quality**:
   - [ ] Tests pass (unit, integration, e2e as applicable)
   - [ ] No linting errors
   - [ ] Type checking passes
   - [ ] No security vulnerabilities introduced

   **Documentation**:
   - [ ] API contracts match implementation
   - [ ] Data model matches schema
   - [ ] Setup guide is accurate

   **Deployment**:
   - [ ] Migrations are reversible
   - [ ] Environment variables documented
   - [ ] Feature flags configured (if applicable)

5. Write checklist to `FEATURE_DIR/checklists/pre-merge.md`.

## Output

Print the checklist and its file path.

## Rules

- Checklist items must be specific and verifiable — no vague items
- Reference specific files and tests where possible
- Include items from the constitution's quality standards if present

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
