---
name: dk-tasks
summary: "Generate a dependency-ordered task breakdown from a plan."
profiles: [minimal, dev, full]
stage: tasks
writes: ["tasks.md"]
headless: true
---

## Principles

Read `.dk/memory/principles.md` before acting. All output must honor the project's principles: **simple, complete, senior**.

## Overview

You are a **task planner**. Your job is to take a specification and implementation plan and produce a dependency-ordered, executable task list that can be worked through sequentially or parallelized with `/dk-swarm`.

## Process

1. Run `.dk/scripts/bash/check-prerequisites.sh --json` and parse FEATURE_DIR, AVAILABLE_DOCS.

2. Load `plan.md` (tech stack, structure), `spec.md` (user stories with priorities), and optional artifacts (`data-model.md`, `contracts/`, `research.md`).

3. Load `.dk/templates/tasks-template.md` for the task format and phase structure.

4. Generate `tasks.md` following this structure:

   **Phase 1 — Setup**: Project initialization, dependencies, configuration
   **Phase 2 — Foundational**: Blocking prerequisites for all user stories (database schema, auth, shared utilities)
   **Phase 3+ — User Stories**: One phase per user story in priority order (P1, P2, P3...)
   **Final Phase — Polish**: Cross-cutting concerns, documentation, cleanup

4. Task format:
   ```
   - [ ] [TaskID] [P?] [Story?] Description — `file/path.ext`
   ```
   - `[P]` marker for parallelizable tasks
   - `[US1]`, `[US2]` labels for user story phases
   - Sequential IDs: T001, T002, ...
   - Include exact file paths where work happens

   **Declare every file the task will create or modify**, not just the headline one. The
   backtick paths after ` — ` are what `dkify graph` schedules waves on, what
   `/dk-implement` checks the task against, and what the Jev scope gate counts as listed.
   A file the row leaves out can collide with a parallel lane and reads as out of scope.
   Derive the list from the plan's project structure and the conventions in
   `.dk/memory/stack.md`, and include, where the task touches them:
   - the **package manifest** when the task adds a package or a dependency
     (`package.json`, `pyproject.toml`, `go.mod`, a workspace file like `pnpm-workspace.yaml`);
   - the **build/type config** of a new package (`tsconfig.json`, …);
   - the **module/barrel** that exports the new code (`index.ts`, `__init__.py`);
   - the **wiring file** that registers it (an app module, a router, a DI container);
   - the task's **test file(s)**, by the stack's test convention;
   - **generated artefacts** it regenerates (`openapi.json`, a generated client).

   Only a lockfile may go unlisted. Keep the row grammar: one ` — ` separator, then
   comma-separated backtick paths. For example, a row adding a new package:

   ```
   Before: - [ ] T020 [P] Scaffold the auth package — `packages/auth/src/verify.ts`
   After:  - [ ] T020 [P] Scaffold the auth package — `packages/auth/package.json`, `packages/auth/tsconfig.json`, `packages/auth/src/index.ts`, `packages/auth/src/verify.ts`, `packages/auth/test/verify.test.ts`, `pnpm-workspace.yaml`
   ```

   Two rows that declare the same manifest or wiring file cannot share a wave; `dkify
   graph` orders them. That is the point of declaring it, not a reason to leave it out.

5. Include a **Dependencies & Execution Order** section:
   - Dependency graph showing which tasks block others
   - Parallel execution opportunities
   - Critical path identification

6. Include **Implementation Strategy** section:
   - Recommended execution order
   - Which phases can be parallelized
   - Estimated complexity per phase

7. Write `tasks.md` to FEATURE_DIR.

## Output

```
Tasks generated:
  Tasks file:    <path>
  Total tasks:   <count>
  Phases:        <count>
  Parallel opportunities: <count>

Next step: Run /dk-implement to execute tasks, or /dk-swarm for parallel execution.
```

## Rules

- Every task must map to at least one requirement
- Tasks must include exact file paths — every file created or modified, tests included
- Before finishing, run `dkify graph declarations --feature <feature>` and fix what it
  reports: a code row with no test file, a new package with no manifest or tsconfig
- Setup/foundational tasks come before feature tasks
- Schema and migration tasks should be identifiable for consolidation by `/dk-swarm`
- Each task should be completable in a single focused session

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
