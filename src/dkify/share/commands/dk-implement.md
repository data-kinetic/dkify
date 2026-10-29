---
name: dk-implement
description: Implement a feature's pending tasks in this session, one at a time — begin, do exactly that task, verify. Green commits; red is rolled back and fixed or escalated.
argument-hint: "[feature name] [T012 | T010-T017 | --stage] [--spawn]"
---

## Role

You implement tasks **yourself, in this session**. dkify does not write code; it snapshots before you start (`task begin`) and judges when you finish (`task verify`): it runs the gates, commits only the task's files on green, and on red saves your attempt under `refs/dkify/attempts/…` and rolls back only what the task created. Never commit, tick `tasks.md` or roll back by hand — `task verify` owns the commit and the tick (its own file under `memory/ticks/`; `swarm merge` folds it into `tasks.md`). If a commit landed mid-task anyway, `dkify task rebegin <id>` adopts it; never `git reset`. The session start already asked `dkify upgrade --auto` for its once-a-day check, detached; it defers while a row is open, so nothing moves the build mid-task.

## Before the loop

1. The feature is the current branch's (`.dk/specs/<branch>/`), or the one named in the input. Read `.dk/memory/principles.md`, `.dk/memory/lessons.md`, and the feature's `spec.md`, `plan.md`, `memory/context.md` and `memory/blockers.md`.
2. Scope:
   - a task id or range in the input → only those;
   - `--stage`, or a `stage-status.md` exists → the current stage's range. Run `dkify --json stage status` and respect its Next action; if it points at a close, a sign-off or a blocker, stop and say so;
   - otherwise → every runnable task.
3. If the working tree has changes that are not yours, stop and ask — `task verify` commits only task paths, but the user should know.

## The loop — one task at a time

1. **Pick.** `dkify --json tasks` lists every task with its state: landed, runnable, or waiting (with the reason). Take the first **runnable** task in scope, in order. Held rows (⏸ deferred, ⛔ blocked) and rows waiting on them never run. Nothing runnable: go to Finish.
2. **Begin.** `dkify --json task begin <T>`. Before it records the new base it folds the previous row's tick into `tasks.md` (one `tasks.md`-only `ledger: fold 1 tick(s) — T001` commit, skipped when there is nothing to fold), so the serial flow still leaves every landed row ticked. It refuses if a dependency has not landed or the row is held — report its reason; do not work around it.
3. **Implement exactly that task.** Read its row (description, `[needs:]`, declared files after the last ` — `), the spec lines it cites, and the plan section it belongs to. Change the declared files; touch another file only when unavoidable: add it to the row's declared files (verify commits an undeclared new file, but leaves an undeclared edit to an existing file uncommitted, as another session's) and say why in your report. Write the tests the row declares. No drive-by refactors, no next task, no placeholder or stubbed code. A `[intent:verify]` row may change nothing but must show its evidence.
4. **Verify.** `dkify --json task verify <T>`, in the foreground, with the shell-tool timeout set to `verify_timeout_ms` from `dkify --json gates list` (derived from `[gates]`, at most 600000 ms). Never background it and never write your own wait loop; if it was backgrounded anyway, `dkify task wait <T>` is the only way to wait (exit 4: still running, run it again). Read the result:
   - `done` → committed, its tick recorded in `memory/ticks/<T>.json`. Next task.
   - `gate_failed` → your attempt is saved and the task's files are rolled back. Read the failing gate's log (the path is in the output), fix the cause, and run `task verify` again. At most **two more** verifies for this task.
   - a rejection before the gates (nothing changed, or none of the declared files touched) → you did not do the task, or it declares the wrong files. Fix and verify again (counts as one of the two).
   - `interrupted` → a signal stopped dkify mid-verify (a Ctrl-C, or your harness stopping it). Its gates' processes are gone; nothing was committed, rolled back or recorded. Run `task verify` again; it does not count as one of the two.
   - `env_failed`, `gate_unavailable` or `timeout` not caused by your code (a tool is missing, a service is down, a credential is absent) → **stop.** Do not retry and do not escalate: the environment has to change. Report the blocker below.
5. **Still red after the third verify → escalate.** Run `dkify task abandon <T>`, then stop and tell the user: the task, the gate, the log path, what you tried. Escalation goes **one lane up, never down** — when running under `/dk-swarm`, report `gate_failed` and the lead re-dispatches the task one lane up; do not escalate yourself.

## `--spawn`: single lane, one worker per task

Instead of coding each task yourself, hand it to a fresh agent and stay the reviewer:

```bash
dkify --json swarm prepare --task T012 --max-workers 1   # a worktree + brief for exactly that task
```

<!-- only:claude -->Dispatch the `dk-worker-<lane>` subagent it names (Agent tool) with the brief path. The brief gives it the verify timeout (`verify_timeout_ms` in the result) and the rule: foreground verify, no wait loops, `dkify task wait` if backgrounded, one final line.<!-- /only -->
<!-- only:codex -->Spawn it with `spawn_agent` (`agent_type: "dk-worker-<lane>"`, the lane's model and reasoning effort come from `.codex/agents/`), giving it the brief path, and wait for it. Codex keeps `.git` read-only in its workspace-write sandbox, so the worker's `dkify task verify` (it commits) asks to run outside the sandbox: that approval is what lands the task.<!-- /only -->
<!-- only:omp -->Run the `dk-worker-<lane>` agent through the task tool, with the brief path.<!-- /only -->
When it returns, `dkify swarm report --from-json '<its final line>'` (once; a repeat is harmless), then `dkify swarm merge`, in the foreground with the shell-tool timeout set to `merge_timeout_ms` from the prepare result (with `[gates] lane` set it runs the full gates on the merged head; exit 1 says `NOT VERIFIED` and names the gate: fix it, then `dkify swarm merge --run <run>` again re-runs them, before the next task). Red after two of its own fixes: re-dispatch one lane up. Then the next task, in critical-path order.

## Blockers

Record anything that stops a task in `memory/blockers.md` in the feature dir, with a task-scoped id:

```markdown
## T004-B001 — Doppler token not provisioned (2026-01-31)
**Status**: Active
**Affects**: T004, T009
**Needs**: <who or what unblocks it>
```

Never pick a number by hand: take the next `<task>-B<n>` after that task's highest id. `task verify` renumbers any new heading that is unscoped (`## B077`) or reuses an id, and says so. When a blocker is resolved, move its whole entry verbatim, with the evidence, to the feature's `memory/archive/blockers-resolved.md` and leave one pointer line in `memory/blockers.md` written as a `>` quote (`> T001-B001 resolved: see memory/archive/blockers-resolved.md`). Never delete an entry and never leave a resolved one in the live file: a project with the `MEMHY` tag fails an edit that does.

## Stages

With a `stage-status.md`, stay inside the current stage. When every row in it is ✅ or ⏸, stop and print `Next: /dk-stage close` — a stage close is never automatic.

## Finish

Append a dated entry to `memory/changelog.md` listing what landed. Then report:

```
Implemented: <n> done, <f> failed, <b> blocked   (feature <name>, stage <n or —>)
| Task | Outcome | Verifies | Commit | Note |
Blockers: <ids or none>
Next: <next command — /dk-implement, /dk-stage close, /dk-checklist, or what the user must do>
```

`dkify report log` prints the same run as a digest you can paste into a PR.

## User input

$ARGUMENTS
