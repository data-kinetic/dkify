# Task Breakdown

**Branch**: [BRANCH_NAME]
**Spec**: [SPEC_FILE]
**Plan**: [PLAN_FILE]

## Task Format

```
- [ ] [ID] [P?] [Story?] [needs:IDs?] [kind:?] [model:alias?] [intent:change|verify] Description — `file/path.ext`
```

- `[ID]`: Sequential, zero-padded (T001, T002, ...). The padding is load-bearing: commit
  messages and the run ledger match on it.
- `[P]`: Parallelizable (different files, no dependencies)
- `[docs]`: This row is documentation-only — a completion that touches only pipeline
  files (`tasks.md`, `memory/`) is legitimate. Explicit and per-task; a code row without
  it whose `done` touches no real file is rejected by `dkify implement`.
- `[needs:T004,T007]`: Tasks that must finish first. Optional, and worth writing — it is
  the only DECLARED ordering signal the file has. Without it `dkify graph` can still infer
  that two tasks writing the same file conflict, but it cannot know that one must precede
  the other, and `dkify graph orphans` will say so.
- `[Story]`: User story reference (US1, US2, ...)
- `[model:alias]`: Optional explicit dispatch target (only when `.dk/distributor.yaml` exists). Without it, the router falls back to `routes.by_task_kind` for the task's inferred kind, then to `routes.default`. Run `/dk-allocate` to auto-fill markers across the file.
- `[kind:setup|test|code|refactor|docs]`: Optional. The kind the distributor routes this row by
  (`routes.by_task_kind`). Without it the kind is read from `[docs]`, `[intent:verify]` (test),
  a `Setup` phase heading, the declared paths (all docs → docs, all tests → test), then the
  description's leading verb ("Refactor …", "Write tests …", "Document …"); anything else is
  `code`. `review` is never a task kind — the reviewer is chosen separately.
- `[intent:change|verify]`: `change` (the default) must touch every declared output;
  `verify` may leave inspected files unchanged but must return durable evidence.
- File paths in backticks for exact location: **every** file the task creates or modifies —
  the headline file plus its test file(s), the package manifest and build/type config of a
  new package, the barrel that exports it, the wiring file that registers it and any
  generated artefact it regenerates. `dkify graph declarations` flags code with no test and
  new packages with no manifest.

> **Dependencies are read by `dkify graph`**, which builds the wave plan `/dk-swarm`
> executes and answers "what breaks if I touch this file". It reads `[needs:]` and the
> backtick paths — so a task that declares neither is invisible to ordering. The prose
> "Dependencies & Execution Order" section below is for humans; the machine reads the rows.

> **Routing**: each task dispatches to the first of these that applies — an explicit
> `[model:alias]` marker on the row, then `routes.by_task_kind` for the task's inferred
> kind (setup, test, code, refactor, docs, review), then `routes.default`. Adjust
> `distributor.yaml` or override per-task with `[model:alias]`.

## Phase 1 — Setup

*Project initialization, dependencies, configuration. Run first, sequentially.*

- [ ] T001 Setup description — `path/to/file`

## Phase 2 — Foundational

*Blocking prerequisites for all user stories: database schema, auth, shared utilities.*

- [ ] T00X Foundational task — `path/to/file`

## Phase 3 — [User Story 1 Title] (P1)

*Highest priority user story. Each task maps to a requirement.*

- [ ] T0XX [US1] Task description — `path/to/file`

## Phase 4 — [User Story 2 Title] (P2)

- [ ] T0XX [P] [US2] Task description — `path/to/file`

## Phase N — Polish & Cross-Cutting

*Documentation, error handling improvements, performance, cleanup.*

- [ ] T0XX Polish task — `path/to/file`

---

## Dependencies & Execution Order

```
Phase 1 (Setup) → Phase 2 (Foundation) → Phase 3+ (Stories) → Phase N (Polish)

Parallel opportunities:
  Phase 3 tasks marked [P] can run concurrently
  Phase 3 and Phase 4 can run in parallel if no shared files
```

## Implementation Strategy

- **MVP-first**: Implement P1 stories before P2/P3
- **Schema consolidation**: All schema tasks can be pulled to Phase 2 for `/dk-swarm`
- **Independent testability**: Each user story phase should produce a testable increment
