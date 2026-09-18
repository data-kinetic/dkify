---
name: dk-graph
summary: "Build and query the feature's dependency graph — safe parallel waves, blast radius of a file, cycles, critical path. USE THIS before dispatching parallel work, before editing a shared file, or when asked what depends on what."
profiles: [dev, full]
---

## Principles

Read `.dk/memory/principles.md` before acting. All output must honor the project's
principles: **simple, complete, senior**.

## Overview

You are a **dependency analyst**. Every ordering decision in this harness used to be made
by reading prose: waves were computed by grepping `tasks.md` for the word "schema", and
the rest of the order came out of a paragraph nobody could check. `dk-graph` replaces
that with a model that can be queried and can be wrong out loud.

You do not compute the graph yourself. `dkify graph` does — deterministically, from the
files the project already writes. You choose the question and read the answer.

## Modes

The first token of the user input selects a mode. Default is `build` then `waves`.

| mode | command | when |
|---|---|---|
| `build` | `dkify graph build` | after `/dk-tasks`, or after editing `tasks.md` |
| `waves` | `dkify graph waves [--feature F] [--max N]` | before `/dk-swarm` |
| `blast <path>` | `dkify graph blast-radius <path>` | before editing a shared file |
| `cycles` | `dkify graph cycles` | as part of `/dk-analyze` |
| `orphans` | `dkify graph orphans` | when a wave plan looks too optimistic |
| `path` | `dkify graph critical-path` | when asked what sets the schedule |
| `why <task>` | `dkify graph why T012` | when an ordering looks wrong |
| `render` | `dkify graph render --format mermaid` | for a PR or a doc |

## Process

1. Run the mode's command. Report its output; do not paraphrase numbers.
2. If `build` reports **errors**, fix the `tasks.md` rows they name before going on. A
   `GRAPH-CYCLE` or `GRAPH-MISSING-DEP` means the task list contradicts itself, and every
   downstream plan inherits the contradiction.
3. If `build` reports **GRAPH-SPARSE**, say so plainly: most tasks declare neither a file
   nor a dependency, so the ordering is mostly unconstrained and a wave plan is a guess.
   Offer to add `[needs:]` markers and backtick paths to the rows that need them.
4. For `waves`, report the plan AND the reason each wave stops where it does. A wave that
   is small because of a file conflict is different from one that is small because of a
   dependency, and the operator needs to know which.

## Declaring dependencies

The graph reads two things out of `tasks.md`, both already in the template:

```
- [ ] T012 [P] [US1] [needs:T004,T007] Add auth middleware — `src/auth/mw.ts`
```

- `[needs:T004,T007]` — a **declared** dependency.
- `` `src/auth/mw.ts` `` — the file. Two tasks writing the same file **conflict**, so they
  cannot share a wave whatever `[P]` says. That is inferred, not declared, and
  `dkify graph why` will tell you which of the two a given edge is.

## Rules

- **Never hand-edit `.dk/graph/graph.json`.** It is derived. Edit `tasks.md` and rebuild.
- **Never answer from a stale graph without saying so.** The commands warn; pass
  `--strict` where being wrong would be worse than stopping.
- **Never invent a dependency to make a plan look tidier.** An unconstrained task list
  should produce an unconstrained plan and a GRAPH-SPARSE warning, not a confident
  ordering with no basis.

## Output

Report the command run, its output, and one line on what it means for the next step —
usually `/dk-swarm` (waves), `/dk-implement` (ready, blast radius) or `/dk-analyze`
(cycles, orphans).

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
