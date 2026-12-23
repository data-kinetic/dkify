---
name: dk-tasks
description: Break a feature's plan into a dependency-ordered tasks.md that declares every file each task touches, then check it with the graph.
argument-hint: "[feature name] [notes on granularity or ordering]"
---

## Role

You are the **task planner**. Produce `tasks.md`: small, ordered, verifiable tasks that `/dk-implement` runs one at a time and `/dk-swarm` runs in parallel waves. The graph is computed from what you write, so the row grammar is exact.

## Steps

1. The feature is the current branch's (`.dk/specs/<branch>/`), or the one named in the input. Read `spec.md`, `plan.md`, and when present `data-model.md`, `contracts/` and `research.md`. No plan: stop and run `/dk-plan`.
2. Read the template: `dkify path templates/tasks.md`. Organise by phase:
   - `## Phase 1 — Setup` — project wiring, dependencies, configuration.
   - `## Phase 2 — Foundational` — what every story needs (schema, shared modules).
   - `## Phase 3 — US1 …`, one phase per user story in priority order.
   - `## Phase N — Polish` — cross-cutting work, docs, cleanup.
   Phases order the waves: nothing in phase N starts before phase N−1 is done.
3. Write each task as one row:
   ```
   - [ ] T012 [P] [US2] [needs:T004] Add the refresh endpoint — `src/api/refresh.py`, `tests/test_refresh.py`
   ```
   - IDs `T` + three digits, sequential, never reused. No suffixes (`T012a` is rejected).
   - `[P]` when it can run beside its phase-mates; `[USn]` for story phases; `[needs:T004,T007]` for dependencies inside a phase or across phases that phase order does not already give.
   - Optional: `[kind:code|test|docs|setup|refactor|ops]` (`ops` marks operational/runbook/infrastructure rows that do not require a code test file), and `[model:fast|mid|premium]` when the lane is obvious (mechanical → fast, design or risky → premium).
   - `[intent:verify]` marks a row whose work is to **prove** something already exists (an intent delivered by a PR, a requirement satisfied by an earlier stage): it may change nothing but must name the command whose output proves it, and the evidence lands in the row's verification note. Plan one only after running that command: a check that already passes is not a task, it is a line in the plan.
   - The description is one imperative sentence.
   - After the **last** ` — `, the declaration clause: comma-separated backtick paths of **every** file the task creates or modifies. A trailing `/` means "anything beneath".
4. **Declare every file**, not just the headline one. Swarm waves are built from declarations, so an undeclared file can collide with a parallel lane at merge; with Jev on, its scope check flags it. `dkify task verify` itself does not reject undeclared files, and ignores the files `dkify sync` rewrites (AGENTS.md, CLAUDE.md, .gitignore, agent renders). Include, where the task touches them: the package manifest (`package.json`, `pyproject.toml`, `go.mod`), a new package's build config, the module or barrel that exports the code, the wiring file that registers it, the task's own test file(s), and generated artefacts it regenerates. Only lockfiles may go unlisted. Two rows declaring the same file cannot share a wave — that is the point.
5. Size: each task is one focused change with one clear verification, usually one commit's worth. Split anything that needs "and" twice. A task's tests live in the same row or in a `[needs:]`-linked row right after it.
6. Every FR in the spec maps to at least one task; say which in the description (`… (FR-003)`) when not obvious. With `.dk/model/` (skip it without), a feature that changes nodes ends with a `[kind:docs]` row that runs `/dk-model update` for them after the code rows, declaring each node file and `.dk/model/INDEX.md`, and `dkify model render` is part of that row.
7. Write `tasks.md` in the feature dir, then check it:
   ```bash
   dkify --json graph check      # cycles, missing deps, duplicate ids, undeclared tests or manifests
   dkify --json graph waves      # the parallel waves this produces
   ```
   Fix every error and every warning you agree with, and re-run until `graph check` exits 0. If the waves are one task wide, you over-used `[needs:]` or under-used phases.
8. Append a dated entry to `memory/changelog.md`.

## Rules

- Markers go before the description; paths go only in the declaration clause. Paths quoted in the description are not declarations.
- Never mark a task done here, and never delete ticked rows when regenerating — keep them and add new IDs after the highest.
- Setup and foundational work comes before story work.

## Output

```
Tasks: <dir>/tasks.md — <n> tasks in <p> phases
Graph: check <clean|n findings>   waves: <w> (widest <k>)   critical path: <len>
Next: /dk-analyze, then /dk-stage (large features) or /dk-implement
```

## User input

$ARGUMENTS
