# Core trim, 23 Oct

Not a feature: a pure refactor that frees core lines before features 824, 825, 826 and 743 land, so none of them needs a budget raise (re-baseline of 2026-10-23, trim candidates TA-1 and TA-2).

## Change

- TA-1: the try / `json.loads` / except-return-default pattern for "a JSON object or nothing" is one helper, `paths.json_doc(path, schema=None)` (moved from `report._json_doc`, which had five callers). It replaces the hand-written copies in `install._record_files`, `lock.owners_record`, `leak.classify`, `report._invocation`, the swarm board in `report`, `features` (swarm manifest lookup), `hooks.ops_brief` and `heal.recipe`. It lives in `paths.py`, after `data()`, because `paths` is already imported by the plan-gate and session hooks (80 ms budget); `runlog` would add an import to that path.
- TA-2: `paths.git()` replaces two hand-rolled `subprocess.run(["git", ...])` calls (`watch._progress_marker`, `report._old_attempt_refs`).

## Constraints

- No behaviour change, no test edited or weakened. The only difference: a `.sync.json`, `swarm.json` or recipes file whose JSON root is not an object used to raise `AttributeError` at three call sites (`install`, `lock`, `leak`); it now reads as absent, like malformed JSON already did.
- None of these files is touched by 743, 824, 825 or 826 (`paths.py` only gains a function at its end).
- Measure `src/dkify` non-blank lines the way `tests/acceptance/test_budgets.py::test_core_line_budget` does: 18,324 before.

## Proof

`test_core_line_budget`, the unit tests for each touched module, and the full configured gate once through `solo-run`.
