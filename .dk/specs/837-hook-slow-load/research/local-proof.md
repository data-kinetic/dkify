# Local proof (T005), 27 Oct 2026, on branch 837-hook-slow-load at 1bd7d833 (T001-T004)

## 1. Gate run
The row's gate is its own verify: `uv run --frozen dkify task verify T005`, which runs `dkify gates run` (the pytest gate in `.dk/config.toml`). It runs once, alone, through the solo-run queue. Its result is the commit that lands this file; this file does not state one.

## 2. Core lines
| Measure | Value |
|---|---|
| Command | `find src/dkify -name '*.py' -exec cat {} + \| grep -c '[^[:space:]]'` |
| Baseline (f87126ed, `baseline.md`) | 18397 |
| Now (1bd7d833) | **18403** |
| Delta | **+6** (plan estimated +4) |
| Cap | `CORE_LINES = 20000` (`tests/acceptance/test_budgets.py`, line 16) |
| `uv run --frozen pytest tests/acceptance/test_budgets.py -q -k test_core_line_budget` | 1 passed |

Breakdown from `git diff f87126ed HEAD -- src/dkify/hooks.py` (only `hooks.py` changes under `src/`):

| Part | Lines |
|---|---|
| `import os` | +1 |
| `try:` / `load = ...` / `except (...)` / `load = ""` | +4 |
| `feedback.record(...)` call with `budget_ms`, `load1` and the new message (call line, 2 continuation lines, message line + its `+` line) | +4 |
| Old `feedback.record(...)` call (3 lines) | -3 |
| Net | **+6** |

T003's commit message does not carry this delta (`dkify task verify` wrote that message), so this file records it. Headroom under the cap: 1597 lines.

## 3. No doctor code, no config key
`git rev-parse --short origin/main` = `aac4d8c5`. The base of this branch is f87126ed; origin/main has since moved on (the lead fetched it).

| Command | Result |
|---|---|
| `git diff --stat origin/main -- src/dkify/doctor.py src/dkify/config.py` | **not empty**: `doctor.py` 14 insertions, 41 deletions (1 file changed) |
| `git diff --stat origin/main...HEAD -- src/dkify/doctor.py src/dkify/config.py` (the branch's own change) | empty |
| `git diff --stat f87126ed HEAD -- src/dkify/doctor.py src/dkify/config.py` | empty |

Why the first is not empty: #908 (849-project-dkify-pins, merged into main via e647d214 "Make doctor's CI pin check use the resolver") rewrote `doctor.py` after this branch forked. That is main's change, not this branch's; the two other rows show the branch touches neither file. Merging main into this branch would make the first row empty (`git merge-tree` of the branch with aac4d8c5 is clean).

## 4. Contract fixtures
`uv run --frozen pytest tests/unit/test_contracts.py -q`: **82 passed, 0 failed** (`-rA` count).

Tests that read `tests/fixtures/contracts/incident.v1.json` and `incident.v2.json` (via `VECTORS`):
- `test_each_vector_is_accepted_or_rejected[...]` (parametrized over every valid and invalid vector of both files)
- `test_the_incident_vectors_are_what_the_producer_builds[dk.incident.v1]` and `[dk.incident.v2]`
- `test_every_vector_file_is_pinned` and `test_each_contract_file_is_its_pinned_bytes[tests/fixtures/contracts/incident.v1.json]` / `[...incident.v2.json]` (the files are byte-identical to their pins)
- `test_the_incident_redaction_vector_holds`
- `test_each_pull_is_its_frozen_output` / `test_each_pull_prints_only_records_of_its_schema` for `feedback-incidents`

## 5. Red on main, green here
Extract: `git archive f87126ed | tar -x -C /Users/pschloz/.local/share/dk-chief-of-staff/scratch/dkify/extract-f87126ed-T005`, then the branch's `tests/unit/test_feedback.py` copied over it (no xfail markers at HEAD). No `uv run` in the extract. Environment: the worktree's `.venv/bin/python` with `PYTHONPATH=<extract>/src`.

Import check: `import dkify; print(dkify.__file__)` printed `/Users/pschloz/.local/share/dk-chief-of-staff/scratch/dkify/extract-f87126ed-T005/src/dkify/__init__.py`, inside the extract, so `PYTHONPATH` alone was enough.

Command in both places: `pytest tests/unit/test_feedback.py -q -k hook_slow` (`-p no:cacheprovider` in the extract). The selection also matches `test_explicit_hook_agent_overrides_environment[hook_slow]`, an existing test, so four tests run.

| Test | f87126ed extract | Worktree (1bd7d833) | Failing point on main |
|---|---|---|---|
| `test_hook_slow_message_and_detail_carry_ms_budget_and_load` | FAILED, AssertionError | passed | summary is `hook brief took over -1 ms`; `re.search('took \d+ ms \(budget -1 ms\), 1-minute load 3\.1$', ...)` is `None` |
| `test_hook_slow_without_a_load_average_says_unknown` | FAILED, AssertionError | passed | `'load unknown' in 'hook brief took over -1 ms'` is False |
| `test_hook_slow_fingerprint_is_unchanged` (control) | passed | passed | none |
| `test_explicit_hook_agent_overrides_environment[hook_slow]` (existing) | passed | passed | none |

Totals: extract 2 failed, 2 passed; worktree 4 passed.

Cleanup: `rm -rf /Users/pschloz/.local/share/dk-chief-of-staff/scratch/dkify/extract-f87126ed-T005`; `ls -d` on it afterwards: No such file or directory. Gone.
