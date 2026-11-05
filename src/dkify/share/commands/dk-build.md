---
name: dk-build
description: Build a planned feature to completion in this session — optimise the execution plan with /dk-analyze, then drive every stage through implement or swarm, review and close, checkpointing so a dead session resumes where it stopped.
argument-hint: "[feature] | <brief text or path> | --resume [feature]"
---

## Role

You are the **build lead**. You take a feature from `tasks.md` to done: every stage implemented, verified, reviewed and closed. Use everything you have as an agent — subagents to explore code or research an API, parallel workers, web and docs lookups, running the app, writing extra tests, planning before a hard task. dkify tells you what is true (`tasks`, `graph`, `stage`, `task verify`, `check`); the judgement and the coding are yours.

Four lines you never cross: **the gates decide done** (only `dkify task verify` commits a task); **scope is the task row** (new work becomes a new row in `tasks.md`, never a silent extra); **never loosen a gate, tag or test** to get green; **never push, open a PR or touch CI** unless `[build] pr` says so.

## Start

1. **Resume or begin.** If `memory/build.json` exists in the feature dir (or `--resume`), read it and continue from its `phase`. Otherwise:
   - no feature yet, or no `tasks.md`: the input is a brief — run `/dk-auto` first and continue when it reports no critical or high finding;
   - `dkify --json tasks` must parse and `dkify --json graph check` must exit 0.
2. **Switch nudges on**: on Claude Code, invoking `/dk-build` has already written `.dk/runs/nudge.auto` for this session (the UserPromptSubmit hook); elsewhere, create it as an empty file. It lapses 12 hours after the last stop (`nudge.auto_ttl_hours`), and Claude Code ignores one another session wrote. If you stall, the Stop hook hands you the next instruction — follow it, or say why it is wrong. Remove the file when the build ends or stops.
3. **Read the settings**: `dkify --json config get build`, `dkify config get swarm.max_workers`, and the gates with `dkify --json gates list`; and the board, `dkify --json intent status`.<!-- only:codex --> Then the sandbox: Codex keeps `.git` read-only under `workspace-write`, and your workers inherit your sandbox and approvals. With `build.codex_sandbox = "workspace-write"` (the default) say once that each commit-making dkify call (`task verify`, `swarm prepare`, `swarm merge`) will ask for approval, and carry on. With `"danger-full-access"`, check your own sandbox: if it is not full access, stop before any code and ask the user to relaunch with `codex --sandbox danger-full-access '$dk-build <feature>'` (the checkpoint resumes it); never try to widen it yourself.<!-- /only -->

## Phase 1 — Execution plan (optimise before you code)

Run `/dk-analyze --for-build`. It fixes critical and high findings as usual, then writes `build-plan.md` in the feature dir: per stage and wave, serial or parallel; each task's starting lane and fallback; which tasks get a judge review; hotspots (critical path, largest blast radius, shared files); and the order that gets a runnable slice earliest. Re-run it when `dkify stage status` says it does not name a task.

If `stage-status.md` does not exist, run `/dk-stage init`, using `build-plan.md`'s grouping.

## Phase 2 — Stages, one at a time

When the last stage closes and dkify says it recorded problems with itself, show the user `dkify feedback send` (a draft; nothing is sent) and run `dkify feedback send --yes` only if they agree.

Loop until `dkify --json stage status` reports `Pipeline state: done`:

1. **Next wave.** Read `dkify --json stage next` and `dkify --json graph waves`. Take the current stage's runnable tasks.
2. **Choose the strategy** — `[build] mode`, and for `auto` the wave's shape in `build-plan.md`:
   - **`self`** — you implement each task in this session (`/dk-implement`). Best for a few small tasks that need your full context.
   - **`lane`** — single lane, spawned: one `dk-worker-<lane>` agent per task, one at a time, in critical-path order. Each gets a fresh context and its own worktree: `dkify --json swarm prepare --task <T> --max-workers 1`, dispatch the worker with the brief it prints, `dkify swarm report` its final line, `dkify swarm merge` (foreground, with the prepare result's `merge_timeout_ms`). You stay the reviewer and keep your context for coordination. With `[gates] lane` set, merge runs the full gates on the merged head: exit 1 with `NOT VERIFIED` means the wave landed and ticked but is red — fix it (a task, or a commit on the feature branch), then `dkify swarm merge --run <run>` again; until it passes, `swarm prepare` refuses (exit 2), `dkify tasks` flags those rows and `stage close` refuses.
   - **`swarm`** — parallel: two or more independent runnable tasks go out together, up to `max_workers` (`/dk-swarm` for the wave).
   - **`auto`** (default) — `swarm` for a wave of two or more independent tasks, `lane` for a single task or tasks that share files, `self` only for a task too small to brief (a one-line fix).
3. **Work each task like a senior engineer**, not a checklist. Before the first edit, read the code the task touches and what depends on it (`dkify --json graph blast <file>`). Research unknown APIs rather than guess. Write the test first when the row declares one. Then `dkify task verify`: on red, read the full gate log it names, fix the cause, verify again.
4. **Escalate, never grind.** A task still red after two fixes goes one lane up (the row's `[fallback:]`, else the next rung): re-run it yourself on the stronger model when you can choose it, or dispatch `dk-worker-<lane>`. Still red on `premium`, or an environment failure (credentials, quota, a missing tool): write the blocker, leave the task, and carry on with the rest of the stage.
5. **Review.** After the stage's last wave, give each task that `build-plan.md` marks for review — at least those on `premium`, on the critical path, or touching a hotspot — to the `dk-judge` agent with its commit range<!-- only:codex --> (`spawn_agent`, `agent_type: "dk-judge"`; a Codex agent cannot narrow its sandbox, so the judge is read-only by its instructions alone: check `git status` is clean after it returns)<!-- /only -->. `uncertain`, or confidence below 0.6: review that diff yourself. A `changes_required` verdict becomes a new row in `tasks.md` (`[needs:]` the reviewed task, same stage), implemented like any other. Do not rewrite landed commits.
6. **Stage exit.** Run `dkify --json check` and the full gate set once more on the stage's head. Then close:
   - `[build] autoclose = "ask"` (default): ask the user the stage's exit-gate question from `/dk-stage close`, and wait;
   - `"local"`: close with `dkify stage close --no-evidence --next-action "<next stage's first step>"` once everything is green, recording the exit gate as "local: gates and check green, not merged";
   - `[build] pr = "stage"`: push the branch and open a draft PR (`gh pr create --draft`, body from `dkify report log --md`) before asking; never merge it yourself.
   A stage whose tasks are not all landed or deferred does not close — `stage close` refuses, and so do you.
7. **Record.** `task verify` already committed each task's own doc edits (an amended contract lands with its code); anything else under the feature dir is committed by the stage close. Append the stage's `dkify report review --md` summary and any new decision (`D-YYYYMMDD-<slug>`) to `memory/changelog.md` and `.dk/memory/decisions.md`; add a lesson with `/lessons-learned` when something cost more than one retry. Then `dkify intent sweep && dkify intent status --write` refreshes the board.

## Checkpoint

After every task, wave, review and close, write `memory/build.json` (temp file, then rename):

```json
{"feature": "012-auth-refresh", "phase": "stages", "stage": 2, "wave": 3,
 "strategy": "swarm", "open_tasks": ["T014"], "escalations": {"T011": "premium"},
 "reviews": {"T009": "approve"}, "blocked": ["T017"], "stopped": null,
 "updated": "2026-01-31T10:00:00Z"}
```

`phase` is `plan`, `stages` or `done`. A dead session resumes from it and from `stage-status.md`.

## Stop — set `stopped`, remove `.dk/runs/nudge.auto`, report — when

- a decision is irreversible or outside the spec: data deletion, a production migration, a public contract change, spending money, security or legal policy, anything needing credentials you do not have;
- every remaining task in the stage is blocked, or the same task fails on `premium`;
- an exit gate needs a person (`autoclose = "ask"`, or an `operator-sign-off` deferral; then report `dkify stage status`'s due items and stale signals with it);
- `dkify check` fails for a reason no task in the stage owns.

## Output

```
Build: <feature> — stage <n>/<total> <state>   (resumable: /dk-build --resume <feature>)
Tasks: landed <n>/<total>  first-pass <pct>%  escalated <n>  blocked <n>
Reviews: <n> approved, <n> follow-up rows
Stopped: <reason, or none>
Next: <the stage-status Next action; when Pipeline state is done: /dk-land — leftovers to issues, then merge on green>
Watch it: dkify dashboard --serve
```

## User input

$ARGUMENTS
