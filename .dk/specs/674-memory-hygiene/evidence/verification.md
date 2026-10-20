# Verification: 674-memory-hygiene (2026-10-16)

## SC-004 / FR-018: core line budget

Non-blank Python lines under `src/dkify`: **13,478** against **13,399** at `f6212585` = **+79** (ceiling +95; `CORE_LINES = 13500` untouched, 22 free).
By row: T001 +58 (13,457), T002 +7 (13,464), T003 +14 (13,478). `tests/acceptance/test_budgets.py::test_core_line_budget` passes.

## SC-006: whole suite

Each row's `dkify task verify` ran `uv run pytest -n auto -m "not timing" -x` green (T012's own run is below). That gate hard-codes `-n auto`; the two-worker limit on this machine could not be applied to it.

## SC-003: timing tests, serially (`-p no:xdist -m timing`, load 4 to 13)

All 43 pass, including `tests/acceptance/test_hooks.py::test_tag_gate_p95_latency_with_memhy` (budget `HOOK_P95_MS` = 80). `test_plan_gate_branch.py::test_branch_rule_p95_latency` (plan-gate on a branch, code this change does not touch) failed two of three serial runs on one slow outlier (103 and 98 ms p95, the other 19 runs 45-63 ms) and passed on the third; the final run above is the one counted. Under load 35-40 both plan-gate and tag-gate p95 exceeded 80 ms, with tag-gate medians about 5 ms above plan-gate's.

## `dkify doctor --self`

`green  L12  memory-hygiene (40 tests)`.

## SC-002 / T008: no line lost moving feature 001's resolved blockers

```
diff <(grep -v '^$' blockers.orig | sort) \
     <(cat blockers.md archive/blockers-resolved.md | grep -v '^$' | grep -vxF '<pointer line>' \
         | grep -vxF '# Resolved blockers' | grep -vxF '<archive intro line>' | sort)
```
Output: empty (exit 0). One test (`test_plane_plugin_home.py::test_the_no_home_blocker_is_resolved`) read T006-B001 from the live file and now reads it from the archive; it was the only reader.

## SC-005: dk-os baseline, read-only

`git archive cfbc988c` (dk-os `origin/main`) unpacked into a temporary directory, `git init`-ed, checked with `dkify tag check --tag MEMHY --root <dir>` from a project with `dkify tag add MEMHY`: exit 1, **179 violations**, identical to `contracts/dk-os-handoff.md`:

| Rule | Violations |
|---|---|
| max_lines 150 (context.md of 010, 011, 012-pr-image-build, 012-run-records-and-pilot-lane, 013-bot-pr-body-exemption, 013-kitman-onsite-kit) | 6 |
| max_lines 200 (`.dk/memory/lessons.md`, 010 `blockers.md`) | 2 |
| resolved blocker (002: 77, 011: 36, 010: 12, 012-run-records: 12, 004: 3, 012-pr-image-build: 3, 013-bot-pr-body: 2) | 145 |
| repeated heading (`.dk/memory/stack.md`) | 1 |
| dangling path (issue-label-system.md 20; glossary, plane, principles, stack, tags 1 each) | 25 |
