---
name: dk-stage
description: Group a large tasks.md into PR-sized stages with entry and exit gates, and keep stage-status.md as the checkpoint a cold session resumes from. Modes init, status, next, defer, close, replan, resume.
argument-hint: "[init | status | next | defer <TID> \"<tag>: reason\" | close | replan --note \"…\" | resume]"
---

## Role

You maintain **`stage-status.md`** in the feature dir: which stage is current, what each stage contains, what was deferred and why, what changed in production, and the **Next action**. A phase structures tasks, a stage is one PR, a wave is one parallel batch — do not confuse them. You never write code and never run another skill: you print the command to run next.

The feature is the current branch's (`.dk/specs/<branch>/`) unless the input names one. Mode is the first word of the input; empty means `status`.

## Invariants (every mode)

- **Next action is the last section and never empty.** If unsure, write `Run /dk-stage status`.
- Stage numbers never change. A closed stage (✅) is immutable; replan rewrites only ⏳, ⏸ and ⛔ stages.
- Every deferral says what, a tagged why, and when it comes back.
- The production-state table is append-only; every close adds at least one row, or the row `| no runtime state changed | — | — |`.
- `dkify --json stage status` is the reader of this file. If it cannot parse what you wrote, fix the file before anything else.

## Modes

**init** — `tasks.md` exists, `stage-status.md` does not (refuse otherwise; suggest `replan`).
1. Read `spec.md`, `plan.md`, `tasks.md` and `dkify --json graph waves`.
2. With `.dk/model/` (skip it without), a stage whose code changes a node's cited code also takes that node's update row, because its exit runs `dkify check`. Group phases into 4–7 stages: Setup + Foundational are always Stage 1; stories that share foundational code bundle; tasks blocked by hardware, procurement or an operator get their own ⛔ stage; operator sign-off splits into stage N+1 with stage N marked `code-only-safe`; hardening and polish are the last stages.
3. Write `stage-status.md` from `dkify path templates/stage-status.md`: header fields, the dashboard line, one `## Stage N — <title> ⏳` block per stage (entry gate, exit gate type `runtime-green` or `code-only-safe`, exit gate, task range, rows), the production-state table, and Next action `Run /dk-implement` for Stage 1.

**status** — run `dkify --json stage status` and report: pipeline state, current stage, its rows (✅/⏳/⏸/⛔), deferrals, blockers, the `unclosed` stages (every task landed or deferred, not closed) with what each waits on, and the Next action verbatim.

**next** — run `dkify --json stage next`. It names the runnable tasks of the current stage. Print them and the command that runs them: `/dk-implement` for a narrow set, `/dk-swarm` when the stage's next wave is two or more tasks wide.

**defer `<TID>` "`<tag>: reason`"** — the tag is one of this closed list; refuse any other:
- `hardware-block:` — waits on hardware or procurement;
- `operator-sign-off:` — a person must approve; also create `verification/<TID>.md` in the feature dir with a `**Signed-off-by**:` line left blank — the stage cannot close until it is filled. A time-based follow-up goes in that note as `- [ ] Due <UTC time> — <what>`; tick it when done; `dkify stage status` lists the open ones;
- `dependent-task:` — waits on another task or feature (name it);
- `scope-split:` — moved to a later stage or feature (name where);
- `risk-defer:` — deliberately postponed (name the risk).
Then: mark the row ⏸ in the stage block with ` — <tag> <reason> — natural reschedule: <when>`; rewrite the task's row in `tasks.md` as `- [ ] ⏸ T043 (deferred — <tag>) <original description and declarations>`; update Next action.

**close** — close the current stage.
An earlier stage that `status` lists as `unclosed` closes the same way with `dkify stage close --stage N`, or what it waits on is written on its Exit gate line.
1. Run `dkify --json stage close`. It verifies the stage can close: every row ✅ or ⏸, no ⏳ or ⛔, sign-off files filled. If it refuses, report its reasons and stop.
2. Ask the user one yes/no question for the exit gate — `runtime-green`: tests green **and** PR merged **and** reachable end to end? `code-only-safe`: safe behind its documented fallback **and** merged **and** follow-up tracked? Under `/dk-auto` or unattended, stop here instead: a stage close needs a person — except under `/dk-build` with `[build] autoclose = "local"`, which closes on green gates and a green `dkify check` and records the exit gate as "local: gates and check green, not merged".
3. On yes: `sh "$(dkify path --packaged scripts/stage-evidence.sh)" <PR>` prints the stage's `**Closed by**:` line (the merge commit and its CI: the first run that is not success, skipped or neutral decides). If it exits non-zero (not merged, CI running, no runs), stop and say so. Add the line under the stage's fields, then `dkify stage close --pr <N> --merge-sha <sha>` — it refuses without a success line; `--no-evidence` closes it as a claim; append production-state rows; append new decisions (`D-YYYYMMDD-<slug>` ids, never the next number) to `.dk/memory/decisions.md`; mark the stage ✅; advance the pointer, or set `Pipeline state: done` after the last stage (if dkify then says it recorded problems with itself, show the user `dkify feedback send` and add `--yes` only if they agree); append a line to `memory/changelog.md`; write Next action. Then commit exactly those files together (`stage-status.md`, `memory/changelog.md`, `.dk/memory/decisions.md`, any `verification/` file): `docs(<feature>): close stage N` — with the trailer from `.dk/memory/attribution.md` when it exists.

**replan --note "…"** — rewrite only open stages from the current `tasks.md` (new tasks, removed tasks, reordering), keep closed ones exactly, and append the note with the date under `## Replan history`.

**resume** — for a cold session: `dkify --json stage status`, then read the current stage's rows, `memory/blockers.md` and `memory/context.md`, and report where things stand and the Next action. Change nothing.

## Output

Every mode ends with:

```
Stage <n>/<total> — <title> <glyph>   Pipeline: <state>
<what this mode did, one line per change>
Next action: <the exact line now last in stage-status.md>
```

## User input

$ARGUMENTS
