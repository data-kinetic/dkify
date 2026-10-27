# T006: local proof (2026-10-27)

Head: `c5a84bea` (T001 to T005 landed). Merge base with `origin/main`: `aac4d8c5` (`git merge-base HEAD origin/main`); every delta below is against it.

## Full gate

The full-gate result is the verify of this row (T006), which the lead queues. It was not run here.

## Core line budget

- `uv run --frozen pytest -q -p no:cacheprovider tests/acceptance/test_budgets.py` (includes `test_core_line_budget`): 7 passed.
- `src/dkify` non-blank Python lines (`core_count.py src/dkify`): 18546 on this head, 18542 on aac4d8c5. Delta +4, the plan's estimate (+4). Cap 20,000; headroom 1,454.
- T005 left `src/dkify` unchanged: `git diff c5a84bea~1 c5a84bea --stat` lists only `tests/unit/test_heal.py` and `tasks.md`.

## The red-first tests fail on aac4d8c5 and pass on this head

The suite starts dkify as `python -m dkify` with `PYTHONPATH` removed, so a `PYTHONPATH` trick would not reach it. `git archive aac4d8c5 | tar -x` went into `~/.local/share/dk-chief-of-staff/scratch/dkify-rs/844-proof/extract`, this head's `tests/unit/test_memory_ids.py` and `tests/acceptance/test_hooks.py` were copied over the extract's, and `uv run --frozen pytest --runxfail` ran inside the extract (the head's xfail markers are gone, so `--runxfail` only guards). `import dkify` there gives `.../844-proof/extract/src/dkify/__init__.py`; on this head `.../worktrees/844-small-fixes-ids-prompt/src/dkify/__init__.py`.

Selection: `-k "rule or date_example or never_imports or claims"` over the two files.

- Extract (aac4d8c5): 9 failed, 5 passed. All failures are assertions:
  - `test_every_id_writer_states_the_format_rule`, 8 cases (`dk-plan.md`, `dk-constitution.md`, `dk-stage.md`, `dk-build.md`, `lessons-learned.md`, `memory/decisions.md`, `memory/lessons.md`, `templates/stage-status.md`): `AssertionError: commands/dk-plan.md` and so on, from `assert "the format the file's existing headings use" in <body>`.
  - `test_an_ordinary_prompt_never_imports_nudge`: `assert ('0', True) == ('0', False)` (returns 0, but `dkify.nudge` was imported).
  - The 5 passes are the unmarked controls and the parametrised cases of the same files outside the red set.
- This head: 12 passed, no xfail left in `test_memory_ids.py`, `test_hooks.py` or `test_heal.py` (`grep -n xfail` is empty).

The two T004 tests (`test_a_slow_run_that_keeps_emitting_is_no_failure`, `test_a_silent_run_is_still_killed`) cannot be shown red on an extract of aac4d8c5 by copying this head's file: `run_bounded` is defined in `test_heal.py` itself (test-side only), so the head's file carries its own helper and passes anywhere. Their red state is at T004's commit: `git show 512715cc:tests/unit/test_heal.py` over the extract's file, `--runxfail -k "slow_run or silent_run"`: 2 failed, each `AssertionError: run_bounded is the silence-bounded runner the heal tests use`. On this head: 2 passed.

## Skill lint and `dk-build.md`

- `uv run --frozen pytest -q -p no:cacheprovider tests/unit/test_skill_lint.py`: 119 passed.
- `wc -c src/dkify/share/commands/dk-build.md`: 9051 bytes of the 9,216 allowed (165 bytes headroom; 8,995 on aac4d8c5, +56).

## The heal tests

- `uv run --frozen pytest -q -p no:cacheprovider tests/unit/test_heal.py`: 9 passed (load average 10 to 12 on the shared machine).
- `grep -n 'timeout=120' tests/unit/test_heal.py`: no match (exit 1).

## Prompt timing on an ordinary prompt

Script (outside the repository): `~/.local/share/dk-chief-of-staff/scratch/dkify-rs/844-proof/timing.py`. It runs `hooks.prompt` for the payload `{"session_id": "s-1", "prompt": "fix the tests"}` in a fresh interpreter (`python -c "from dkify import hooks; hooks.prompt(root, payload)"`, the venv's python, `PYTHONPATH=<tree>/src` first so the tree under test wins), 21 runs each, median wall time; one `-X importtime` run per pass. Three passes per tree, load average about 11.

| tree | median wall ms (three passes) | `dkify.nudge` imported | `dkify.nudge` import (cumulative) |
|---|---|---|---|
| extract of aac4d8c5 | 47.4, 45.7, 45.4 | yes | 11.9 to 12.4 ms |
| this head | 31.8, 32.0, 33.3 | no | not imported |

About 14 ms less per ordinary prompt (about 30 percent), warm, on a loaded machine; the 80 ms hook budget stays with margin. A `/dk-build` prompt still imports nudge (`test_a_dk_build_prompt_still_claims_the_session`: both cases pass on this head).

## `dkify --help` with a reader that left (added 28 Oct, on Philipp's ruling)

The full gate found this red on this head before the fix, in a test the row did not write:
`tests/acceptance/test_closed_stdout.py::test_a_command_nobody_reads_stops_quietly[--help]` — `assert 0 == -SIGPIPE`,
`CompletedProcess(..., returncode=0, stderr='')`. Run `20261027T211012-2b95a2`, `.dk/runs/20261027T211012-2b95a2/gates/pytest.log`.

- **Cause.** CPython's `argparse.ArgumentParser._print_message` catches `(AttributeError, OSError)` around the write, so
  the help text was dropped when the pipe's reader was gone and `--help` exited 0. Every other command died of SIGPIPE
  because their writes go through `emit`, not argparse (#655).
- **Fix** (`src/dkify/cli.py`, declared on this row by the coordinator's ruling): `_Parser`, an
  `ArgumentParser` whose `_print_message` writes without swallowing the error; `build_parser()` uses it, and
  `add_subparsers` defaults to `type(self)`, so every subcommand's `--help` is covered.
- **Probe** (venv python, a pipe whose read end is closed before the child starts):

  | argv | before (HEAD `c5a84bea`) | on this head |
  |---|---|---|
  | `--help` | 0 | -13 (SIGPIPE) |
  | `feature --help` | 0 | -13 |
  | `--version` | -13 | -13 |
  | `tasks` | -13 | -13 |

- **The file, on this head, with the caller's environment clean** (`env -u PYTHONUNBUFFERED`):
  `uv run --frozen pytest -q -p no:cacheprovider tests/acceptance/test_closed_stdout.py` → 24 passed.

  `PYTHONUNBUFFERED=1` in the calling shell is a different matter and not this fix's: it makes `dkify hook brief` write
  unbuffered, so the `BrokenPipeError` surfaces inside `hooks.run` and the hook reports `dkify hook brief failed:
  BrokenPipeError(32, 'Broken pipe')` (exit 1) instead of dying quietly. That case passes in the normal environment and
  failed on HEAD too with the variable set; it is recorded under "Noted, not fixed".
