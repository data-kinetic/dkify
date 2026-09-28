---
name: dk-stage
summary: "Group a big tasks.md into atomic, PR-sized stages with entry/exit gates, and maintain a stage-status.md checkpoint file across sessions. USE THIS when the user mentions stages, checkpoints, multi-stage rollouts, resumable execution, \"how do I chunk this into PRs\", atomic commits, staged delivery, or is resuming a half-done feature. Runs between /dk-tasks and /dk-implement. Writes .dk/specs/<feature>/stage-status.md."
profiles: [dev, full]
stage: stage
writes: ["stage-status.md"]
---

## Principles

Read `.dk/memory/principles.md` before acting. All output must honor the project's principles: **simple, complete, senior**.

## Overview

You are a **stage manager**. A feature spec (from `/dk-specify` → `/dk-plan` → `/dk-tasks`) produces a long `tasks.md` organized by phase. Your job is to batch those phases into **stages** — each stage is one atomic commit group, one PR, one merge to main, with explicit entry/exit gates — and to maintain a single checkpoint file (`stage-status.md`) so that any fresh session can pick up execution exactly where the last one left off.

You do not write code. You never recursively invoke another skill. You emit delegation briefs telling the user (or `/dk-auto`) to run `/dk-implement <range>` or `/dk-swarm`, and you update `stage-status.md` when they report back.

### Stage vs phase vs wave

Three concepts coexist and none replaces the others:

- **Phase** — structural grouping in `tasks.md`, one per user story or cross-cut. Source: `/dk-tasks`.
- **Stage** — execution unit you manage. One or more phases bundled into a shippable PR. Source: this skill.
- **Wave** — parallelism unit inside `/dk-swarm` (dependency-graph-driven). Source: `/dk-swarm`. A stage usually contains one or more waves.

`swarm-state.json` remains the authoritative per-wave state. `stage-status.md` is the authoritative per-stage state. They coexist; neither subsumes the other.

## Prerequisites

1. Run `.dk/scripts/bash/check-prerequisites.sh --json --require-tasks --include-tasks` (or the wrapper at `.dk/scripts/bash/verify-feature-dir.sh`) and parse `FEATURE_DIR`.

2. Read `.dk/memory/principles.md` and the project context file (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, or `QWEN.md` depending on agent).

3. If the mode is anything other than `init`, read `FEATURE_DIR/stage-status.md`. If it doesn't exist, tell the user to run `/dk-stage init` first and stop.

## Modes
## Modes

The first token of the user input selects one. Default: `status`.

| mode | what it does |
|---|---|
| `init` | Group the phases in `tasks.md` into stages and write the initial `stage-status.md`. |
| `status` | Print the dashboard and the next action. |
| `next` | Print the delegation brief for the current stage. |
| `exec` | Emit the delegation brief as an explicit action. |
| `defer <TID> "<reason>"` | Move one task out of the current stage, with a reason. |
| `close [--pr N \| --sha S] [--no-evidence]` | Record the closing commit and its CI run with `dkify feature evidence`, then mark the stage ✅ and advance the pointer. |
| `replan` | Regenerate the remaining stages after discovery invalidated the grouping. |
| `resume` | Cold-start a dead session from `stage-status.md` alone. |

**Read `.dk/commands/reference/dk-stage/modes.md` for the mode you are running** — it
carries the steps, the gate questions, and the exact edits each one makes. Read only the
mode you need; the others are not relevant to this invocation.

Two more, on demand:

- `.dk/commands/reference/dk-stage/conventions.md` — the files this command reads and
  writes, and how it hands off to `/dk-implement`, `/dk-swarm` and `/dk-auto`.
- `.dk/commands/reference/dk-stage/example.md` — one feature from `init` to `close`.

## Rules

- **Never recursively invoke another skill.** You emit commands the user runs. Nested skill invocation is an anti-pattern — it breaks the stage-awareness contract on both ends.
- **Never write code.** That is `/dk-implement`'s or `/dk-swarm`'s job.
- **Never touch** `spec.md`, `plan.md`, `research.md`, `data-model.md`, or `contracts/`. Those are immutable upstream outputs.
- **Closed stages are immutable.** `replan` rewrites only `⏳`/`⏸`/`⛔` stages. Post-merge bugs go on `fix/*` branches outside the stage flow.
- **Every defer needs a reason tag and a natural reschedule.** What, why, when — all three.
- **The "Next action" line is the cold-resume contract.** Never delete it. Never leave it empty. If you are unsure what the next action is, write `Run /dk-stage status --repair` and tell the user.
- **✅ is written only after `dkify feature evidence` exits 0.** On a non-zero exit, close refuses and prints the remedy the command gave. `--no-evidence` writes ✅ anyway, and `dkify feature verify` then reports the stage as `claimed` — say so when you use it. Never write a `**Closed by**:` line by hand.
- **Close requires at least one cumulative prod row** (or the explicit "no runtime state changed" sentinel row). This is the rollback-reasoning contract.
- **Operator-sign-off defers get a `verification/<TID>.md` stub.** Stage cannot close against that task until the stub has a `Signed-off-by:` line filled in.
- **Backwards compatibility**: if a sibling feature has no `stage-status.md`, `/dk-implement` and `/dk-swarm` behave exactly as they always did. This skill never forces adoption.

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty). The first token of `$ARGUMENTS` is the mode (`init`, `status`, `next`, `exec`, `defer`, `close`, `replan`, `resume`). The rest is mode-specific args (`close` takes `--pr N`, `--sha S` and `--no-evidence`). If `$ARGUMENTS` is empty, default to `status`.
