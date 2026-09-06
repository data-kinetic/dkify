# Lessons Learned

> Mistakes, surprises, and non-obvious fixes worth remembering.
> Consulted before starting similar work. Managed by the `lessons-learned` skill.

<!-- Append entries below using the format:

## YYYY-MM-DD — Short Title

**Context**: What were you trying to do?
**What happened**: What went wrong or was surprising?
**Root cause**: Why did it happen?
**Lesson**: What should be done differently next time?
**Tags**: comma-separated keywords

-->

## 2026-09-05 — Swarm worker can ledger "done" with zero artifacts; a `.dk/` blanket gitignore starves worktrees

**Context**: Running `/dk.swarm` for Stage 1 (T003–T009) of feature 001-phase7-telemetry, goose workers in git worktrees.

**What happened**: Two surprises. (1) The first swarm run died instantly: every worker failed because the fresh worktree had no `.dk/commands/dk.implement.md` — the whole `.dk/` tree was excluded by a blanket `.gitignore` entry and nothing under it was tracked, so a worktree (a clean checkout of HEAD) had no command files, no specs, no memory, no scripts. (2) On the successful re-run, T006's worker was recorded `outcome: done` with zero artifacts — no files touched, no commit, no result — and the wave table showed it ✓. The `validate_payload()` file T006 owned was then recovered inside T009's worker (which declared `[needs:T004,T006]` and found the dependency unmet), recorded as blocker B001.

**Root cause**: (1) `git worktree add` materializes tracked files only; `.dk/` operating state (commands, specs, memory, scripts, templates, config/gates/models/tags) was gitignored and therefore absent from HEAD, while `build()` resolves the command body at `<worktree>/.dk/commands/<cmd>.md`. (2) In `src/dkify/pipeline/swarm.py`, a worker with no changes commits nothing, then merges cleanly (no-op), which is recorded as `merged` — success. There is no gate on "did the worker actually produce a commit / result file?" A `no_result` outcome inside the worker's run.json was not propagated to the swarm's decision.

**Lesson**: 
- Track the operating `.dk/` state (commands, specs, memory, scripts, templates, gating config) and keep only genuinely local state (`.dk/runs/`, `.dk/graph/`, `.dk/telemetry/`, venvs, caches) ignored — the scaffold's own `GITIGNORE_ENTRIES` already encodes this split. This also makes `stage-status.md`/`tasks.md` mergeable, which the stage contract requires.
- Treat a swarm worker with `files_touched == []` (or no commit sha) as failed/`no_result`, not merged — either in `run_swarm` or in the downstream stage check. A wave table ✓ is only trustworthy when the worker actually committed work.
- Verify the merged tree yourself (full suite) rather than trusting worker summaries; worker ledger records on this path carried `gates: []` even for tasks whose summaries claimed green.

**Tags**: swarm, worktree, gitignore, b001, no_result, verify-before-done

## 2026-09-06 — B001 failure class recurred: a worker can record "done" with commit_sha null (T016)

**Context**: Stage 3 swarm (T015-T018). T016's worker (run 12-16-38Z) implemented
`telemetry enable` but recorded `outcome: done` with `commit_sha: null` and a
`result_channel: file` — the same "no-op worker treated as merged" failure as B001 in
Stage 1.

**What happened**: The wave table showed T016 ✓ and no note, but there was no T016
commit, no merge, and the work survived only as uncommitted changes in the working tree
(post-stash-restore). Recovered by committing as `42205c8` with tests green.

**Root cause**: Same as B001 — the swarm's success decision does not require that a
worker actually produced a commit. `result_channel: file` can be recorded even when the
commit step found nothing to commit (the agent wrote files but the runner's commit
produced no sha). A worker whose work was NOT merged is indistinguishable from a merged
one at the wave-table level.

**Lesson**: B001's guidance was advisory, not enforced — it recurred one stage later.
This needs a HARD check, not a post-hoc audit: the orchestrator must refuse to mark a
stage close / advance when any worker in the wave has `commit_sha is null` (or
`files_touched == []`). Recommend a guard in `run_swarm`/`close` that fails the wave if
any `done` worker lacks a commit sha, so a stranded worker is caught at the source, not
recovered by hand. Also: the T016 recovery demonstrates the correct response (verify the
stranded diff, run its tests, commit with Dkify identity + trailer, update the run record)
— but that should be the exception, not the normal path.

**Tags**: swarm, b001, b002, commit_sha, no_result, verify-before-done, guard
