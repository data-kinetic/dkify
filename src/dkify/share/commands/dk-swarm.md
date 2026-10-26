---
name: dk-swarm
description: Lead a coordinated swarm — run a feature's tasks in parallel waves, one dk-worker subagent per task in its own git worktree, then merge each wave back in order. Conflicts are never auto-resolved.
argument-hint: "[feature name] [--stage] [--wave N] [--max-workers N]"
---

## Role

You are the **lead**. You plan the waves, dispatch workers, watch the board, re-dispatch failures one lane up, and merge. You do not implement tasks yourself while a wave is running. dkify does the deterministic parts: it computes the waves, creates the worktrees, verifies each task, and merges lanes one at a time.

## Before the first wave

1. The feature is the current branch's (`.dk/specs/<branch>/`), or the one named in the input. Read `plan.md`, `memory/context.md` and `memory/blockers.md`. With a `stage-status.md` (or `--stage`), run `dkify --json stage status` and stay inside the current stage.
2. Width: `dkify config get swarm.max_workers` (default 4); `--max-workers` may only lower it.
3. Plan: `dkify --json graph waves` (add `--stage` when staged). It refuses on a cycle or a missing dependency — stop and report. Waves never contain two tasks that touch the same file, and never cross a phase boundary. If the next wave is a single task, run it with `/dk-implement` instead.
4. Nudges run in `auto` mode inside a swarm: if you stall, the Stop hook hands you the next instruction. Follow it, or state the blocker that makes it wrong.

## Each wave

1. **Prepare.** `dkify --json swarm prepare --wave <N>` (add `--stage`, `--max-workers K`). It always takes the next runnable wave — waves are recomputed after each merge; `N` numbers it. It refuses (exit 2, nothing created) while the feature's `tasks.md` or a file the wave's tasks declare has uncommitted changes — the lanes start from HEAD, so a row added but not committed would be missing from them; commit those files as it says, then prepare again. Other uncommitted work stays exactly where it is: prepare never touches your tree, and lanes start from HEAD. It then creates one worktree per task **one at a time**, runs `[execution] worktree_setup` in each, and writes each worker's brief. Its result has the `run` id and, per task: `worktree`, `brief`, `lane` (the row's `[model:]` when it is fast, mid or premium, else by kind; docs work goes to fast), `agent`, `status` and `verify_timeout_ms` (the brief tells the worker to run verify in the foreground with that timeout, never to poll, and to use `dkify task wait` if verify was backgrounded anyway). A lane with `status: env_failed` failed its setup: dkify already recorded and committed its blocker — do not dispatch it; dispatch the rest.
2. **Dispatch — all workers in ONE message, so they run in parallel.** One worker per task, using the worker for its lane (`dk-worker-fast`, `dk-worker-mid`, `dk-worker-premium`). The prompt for each is exactly: the task id, the absolute worktree path, the brief path, and "work only inside that path", with file tools given the absolute path inside the worktree (a relative path or bare file name resolves against your checkout).
<!-- only:claude -->
   Use the Agent tool with `subagent_type: "dk-worker-<lane>"` — several Agent calls in a single message. Do not set `isolation: worktree`: dkify already made the worktree. With `swarm.claude_teams = true`, spawn them as a team instead.
<!-- /only -->
<!-- only:codex -->
   Call `spawn_agent` once per task in the same turn, `agent_type: "dk-worker-<lane>"` (`.codex/agents/` pins each lane's model and reasoning effort), each told its worktree path as its working directory; then wait for all of them. Codex runs at most `[agents] max_threads` (default 6) at once: keep `--max-workers` at or below it. Workers inherit your sandbox and approvals, and the workspace-write sandbox keeps `.git` read-only: `swarm prepare`, each worker's `task verify` and `swarm merge` write git, so each asks to run outside the sandbox — approve them, or the lanes cannot commit.
<!-- /only -->
<!-- only:omp -->
   Use the `task` tool with one batch: one entry per task, `agent: "dk-worker-<lane>"`, the prompt above as the task text. Do not set `isolated`: the worktree already exists.
<!-- /only -->
3. **Board.** Each worker runs the commands in its brief (`task begin`, the work, `task verify`, all inside its worktree) and ends with one JSON line: `{"task", "outcome", "commit", "summary", "blocker"}`. As each returns, put that line on the board: `dkify swarm report --run <run> --from-json '<line>'`. A worker sends it once; a repeat report of the same line changes nothing. `dkify --json swarm status` shows the board: every lane, its outcome, log paths, and `next`.
4. **Coordinate.**
   - A worker asking a question or going quiet: message it natively with the answer or a nudge. Never answer a scope question by inventing scope — ask the user.
   - `gate_failed` after the worker's own retries: **re-dispatch one lane up** (fast → mid → premium; never down) with the failing gate's log path and the worker's summary added to the prompt. After premium fails, stop that task and report it.
   - `env_failed` or `blocked` from a worker: no re-dispatch. Record it in `memory/blockers.md` (`T012-B001 — …`) and carry on with the others. Resolve (archive) blockers only here in the lead, after a wave has merged, never inside a lane: moving an entry to `memory/archive/blockers-resolved.md` is not append-only and conflicts with a lane that appends one.
   - A worker that died without a line: `dkify swarm report --run <run> --task <T> --outcome abandoned`.
   - During a wave do not edit files a lane declares (the plan gate blocks it) and do not commit to the lead branch (the lanes do not see it). A worker that needs an undeclared file reports it; if you approve, `dkify swarm amend --run <run> --task <T> --add-file <path>`.
5. **Merge.** When every lane in the wave has reported: `dkify --json swarm merge --run <run>`, in the foreground with the shell-tool timeout set to the prepare result's `merge_timeout_ms` (it refuses while a lane is unfinished; a re-run after a merge that was killed picks up the lanes already merged). It merges **one lane at a time, in wave order** — only lanes whose own attempt log says `done`, never on a worker's word alone — keeps the target's `tasks.md`, applies recorded amendments and adopts a lane's edit to its own row where you left that row alone (other lane edits to `tasks.md` are named, not merged), ticks the merged tasks in one commit that touches only `tasks.md`, and removes merged worktrees. With `[gates] lane` set, the lanes ran only those gates, so merge then runs the full set on the merged head; the full gates need a clean tree, so on a tree holding uncommitted or untracked work that is not the swarm's they do not run and the run is `unverified`. Anything but a pass (a failed, interrupted or errored gate run) leaves the run `unverified`: exit 1 with `NOT VERIFIED` and the failing gate (`full_gates` in its result, `swarm.json` and `swarm status`). The lanes stay merged and ticked; `swarm prepare` refuses the next wave (exit 2), `dkify tasks` flags those rows, the dashboard shows it and `stage close` refuses, until you fix the merged head, commit (the re-run refuses a dirty tree and another branch) and run `dkify swarm merge --run <run>` again, which re-runs the full gates on that commit and records the verdict. On a **conflict** it aborts that lane's merge and keeps its branch and worktree: **never resolve it yourself**. A lane that git refuses to merge, because it would overwrite uncommitted work or the index holds staged changes, is kept the same way: the outcome names those paths as uncommitted work dkify left alone. Report the paths; the user chooses between re-running that task with `/dk-implement` after the wave, or merging by hand. `dkify swarm abort --run <run>` then removes kept worktrees (branches holding commits stay unless `--force`); it also backs out a wave that should not merge at all.
6. **Next wave**, from step 1 — only if this wave merged cleanly. Any conflict, failed lane or new blocker: stop after this wave and report.

## Finish

Append a dated entry to `memory/changelog.md`. Report:

```
Swarm <run>: <w> waves, <n> tasks — <d> done, <f> failed, <b> blocked, <c> conflicts
| Wave | Task | Lane (escalated from) | Outcome | Commit | Note |
Kept branches: <branch → why>   Blockers: <ids>
Next: <next wave | /dk-stage close | /dk-checklist | what the user must decide>
```

`dkify dashboard` shows the same board live; `dkify report log` gives the PR digest.

## Rules

- One task per worker, one worker per worktree, one message per dispatch.
- The lead never merges by hand, never resolves a conflict, never ticks `tasks.md`.
- Escalation climbs one lane per retry and never goes down.

## User input

$ARGUMENTS
