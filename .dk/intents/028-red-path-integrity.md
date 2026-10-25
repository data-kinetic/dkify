---
id: "028"
title: "The red path keeps all of an attempt, and green clears what red recorded"
kind: "bugfix"
status: "in-progress"
owner: "Nick King"
created: "2026-10-25"
updated: "2026-10-25"
version: "1.0.0"
appetite: "one PR"
issues: [872, 796, 888]
features: []
---

# Intent: a failed attempt can be restored whole, and a later success closes it out

## Outcome

`task verify` stops losing or contradicting work around a failure:
- A red verify's `diff-at-failure.patch` carries the task's new files with their content, so applying the patch
  restores the whole attempt.
- A green verify archives the environment blockers that verify itself recorded for that task.
- A task that deletes a tracked file under an ignored directory commits on green instead of failing at `git add`.

## Users and situation

When a task goes red and the agent re-applies the saved patch, it wants every file back. When the environment is
fixed and the task goes green, it wants the board to stop saying the task is blocked.

## Current state (verified)

All on main 3b659de0, in `src/dkify/taskrun.py`:

- **#872.** `diff_text` writes `git diff <pre_sha> -- <tracked>` plus the new files' names only (`#   calc.py`).
  The red path saves the full attempt to `refs/dkify/attempts/<run>/<task>` (`save_attempt`) before rolling back,
  but the patch never includes the new files' content. The reporter applied the patch, and T008 landed without its
  new test file. `tests/acceptance/test_task_loop.py:167` pins the name-only line.
- **#796.** `_env_failed` appends `## <T>-B<n> — environment failure (<category>) — …` with `**Status**: Active` to
  `memory/blockers.md`. Nothing on the green path touches it, so the blocker stays Active after the task lands.
  `report.blockers` and the board count it as active. Resolution means moving the entry verbatim to
  `memory/archive/blockers-resolved.md`, leaving a `>` pointer line (`dk-implement.md`, MEMHY).
- **#888.** Reproduced in a plain repo: with `__pycache__/` ignored, `git add -A -- pkg/__pycache__/m.pyc` (a
  tracked file the task deleted) stages the deletion but exits 1 with "paths are ignored". The commit step's
  `git add -A -- <chunk>` treats that as a commit failure, and the task goes red after green gates. `save_attempt`
  stages the same way.

## Workstreams

### W1. The failure patch is the whole attempt (P1, #872)

- **Do:** when the attempt is saved, the recorded patch is the diff from `pre_sha` to the attempt ref, so new files
  carry their content. With no attempt ref (a refused rollback, or nothing saveable), it is today's diff.
  Redaction and the size cap still apply.
- **Done when:** a test goes red with a new declared file, applies the recorded patch to the rolled-back tree with
  `git apply`, and gets the new file back with its content. It fails on main.

### W2. Green archives the environment blockers verify recorded (P2, #796)

- **Do:** on a green verify, each of the task's own `environment failure (…)` blockers that is still Active moves
  verbatim to `memory/archive/blockers-resolved.md`, with a line naming the green run. `memory/blockers.md` keeps a
  `> <id> resolved: see memory/archive/blockers-resolved.md` pointer. Both files land in the task's commit.
- **Don't:** touch blockers that people or agents wrote (any other title), or another task's.
- **Done when:** a test runs env_failed then green, and asserts the archive and pointer, a commit containing both,
  and `report.blockers` no longer listing it as active. A hand-written blocker on the same task stays. It fails
  on main.

### W3. A deleted tracked file under an ignored directory commits (P2, #888)

- **Do:** stage deletions of tracked paths that are gone from the tree with `git rm --cached` (or an equivalent that
  does not consult ignore rules), in the commit step and in `save_attempt`.
- **Done when:** a test deletes a tracked `pkg/__pycache__/m.pyc` under an ignored `__pycache__/` and the verify is
  green, with the deletion in the commit. It fails on main.

## Behaviour (kind: bugfix)

- **Unchanged:**
  - the attempt ref and the rollback;
  - `git checkout <ref> -- .` in the red message;
  - task-attempt.v1 field names (add fields, never rename);
  - foreign and kept-new handling from #881;
  - blockers other than verify's own environment ones.

## Constraints

- Python ≥ 3.12, stdlib only; writes through write-temp-then-`os.replace`.
- Gates:
  - `uv run pytest -n auto -m "not timing"`;
  - `uv run pytest -m timing`, serially;
  - the `dkify --version` budget;
  - `dkify check`;
  - the attribution job.
- No change to `.dk/config.toml`, `.github/`, gates or versions. Commits use the AGENTS.md author and trailer.

## Verification

- Each test fails on 3b659de0 and passes on the branch, with both runs recorded in the PR.
