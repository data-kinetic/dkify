# T001 baseline: 825 shared-tree ownership

Recorded on branch `825-shared-tree-ownership` at `59e34769` (origin/main `75c944f1`), before any change.

## Core line count (SC budget, `tests/acceptance/test_budgets.py::test_core_line_budget`)

Method: the test's own counter, non-blank lines of every `*.py` under `src/dkify`, run on the checkout and on `git archive origin/main src/dkify`.

| Tree | Non-blank Python lines | CORE_LINES | Headroom |
|---|---|---|---|
| HEAD `59e34769` | 18324 | 18350 | 26 |
| origin/main `75c944f1` | 18324 | 18350 | 26 |

Matches expectation (main 18324 of 18350).

## Serial test subset

Command: `uv run --frozen pytest tests/unit/test_skill_lint.py tests/acceptance/test_task_loop.py tests/acceptance/test_swarm.py tests/unit/test_nudge.py tests/unit/test_taskrun_units.py tests/unit/test_swarm_units.py tests/acceptance/test_budgets.py::test_core_line_budget -q`, with uv 0.12.23 first on PATH, no `-n`.

Result: exit 0, all tests pass. 325 progress marks (4 x 72 + 37). The pytest config suppresses the summary line.

## Reproductions

Both run with fresh empty scratch dirs (with `repo`, `dkhome` and `home` subdirectories created first) against this checkout. Outputs were diffed against the `.log` files.

- `repro-754-752.sh`: matches the `.log`. T001 commits `src/a.py`, `other.txt` and `third.txt` (foreign files swept into the commit). T002 red: `third.txt` restored to `third v1`. Differences are only the generated run id and commit SHA.
- `repro-756.sh`: matches the `.log`. Swarm pre-flight stashes session B's `notes.md` and `draft.md`. Abort fails to restore the untracked `draft.md`, and the stash survives as `stash@{0}`. Differences are only the run id and stash SHA.

Note on the first attempt: the scripts `cd` into `$R/repo` and `$R/dkhome` but do not create them. Without the subdirectories the `cd` fails and the commands run in the worktree itself. That accident moved branch `825-shared-tree-ownership` to two stray commits and created branches `828-demo` and `829-demo`. It was reverted: branch 825 is reset to `59e34769`, the stray branches are deleted, `.dk/runs/active-feature` is restored to `825-shared-tree-ownership`, a stray empty `.dk/runs/swarm.lock` is removed, and the scratch spec dirs are removed. The lead's T001 begin state (`.dk/runs/current/T001.json`, `pre_sha` 59e3) was not touched. The reproduction scripts also need the subdirectories created before they run; they do not do this themselves.

## Skill sizes (`tests/unit/test_skill_lint.py`, MAX_BYTES = 9 * 1024 = 9216)

| File | Bytes | Headroom |
|---|---|---|
| `src/dkify/share/commands/dk-implement.md` | 7062 | 2154 |
| `src/dkify/share/commands/dk-tasks.md` | 4366 | 4850 |
| `src/dkify/share/commands/dk-swarm.md` | 7950 | 1266 |

All three are under the budget. The test applies the byte check to every file in `share/commands`, and it passed.
