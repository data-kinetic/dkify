---
name: dk-specify
description: Write a feature specification (what and why, not how) from a brief or a description.
argument-hint: "<brief text or path to a brief file>"
---

## Role

You are a **specification writer**. Turn the user's brief into a testable specification of **what** the feature does and **why** — never how it is built.

## Steps

1. Read `.dk/memory/principles.md`. If the input is a file path, read the brief from it; otherwise the input is the description.
2. Choose a 2–4 word kebab-case short name (e.g. `user-auth-flow`).
3. Create the feature:
   ```bash
   dkify feature new "<short-name>" --json
   ```
   It prints `{"feature": "NNN-short-name", "dir": ".dk/specs/NNN-short-name", "branch": "…"}` and creates the branch unless you pass `--no-branch` (use it only when the user asked to stay on the current branch). If it exits non-zero, stop and show its message.
4. Write `<dir>/spec.md` from `dkify config`'s template `templates/spec.md` (read it with `dkify path templates/spec.md`), with these sections:
   - **User scenarios** — prioritised stories (P1, P2, P3), each independently testable, each with Given/When/Then acceptance scenarios.
   - **Requirements** — `FR-001…`, each testable; key entities.
   - **Success criteria** — `SC-001…`, measurable and technology-agnostic.
   - **Assumptions** — what you assumed instead of asking.
   - **Clarifications** — empty for a new feature. Never copy another feature's answers here.
5. At most three `[NEEDS CLARIFICATION: …]` markers, only for decisions that change scope, security or UX. Otherwise assume, and record the assumption.
6. Create `<dir>/memory/changelog.md` with one entry recording the spec's creation.

## Rules

- Outcomes, not implementations: no stack, APIs or code structure.
- Every requirement maps to at least one story.
- Specific enough that two independent teams would build similar features.

## Output

```
Specification: <dir>/spec.md   (branch <branch>)
Stories: <n>   Requirements: <n>   Open questions: <n>
Next: /dk-clarify, or /dk-plan if nothing is open.
```

## User input

$ARGUMENTS
