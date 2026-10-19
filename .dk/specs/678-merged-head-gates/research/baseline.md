# Baseline (T001), 2026-10-19

- Non-blank Python lines in `src/dkify` at this branch's base (`f6212585`): **13,399**. `CORE_LINES` = 13,500, so 101 are free.
- `origin/main` is still `f6212585`: 13,399.
- Siblings, none merged: #739 (676, `feature new`, +16 core lines, open), #749 (677, decision files, +11 core lines, open, stacked on #739). PR #712 (674) is closed, not merged, so its ~61 lines are not claimed today.
- With #739 and #749 landed: 13,426, 74 free. This feature may add about 45 core lines: **go on**. Ruling of 2026-10-18 (DKOSPLAT-122): implement the non-held rows; T013-T016 (`feature update`, D026) stay held; if the budget test fails, the raise goes in one separate `test(budget)` commit and the PR is a draft.
- Caveat for the coordinator: if #712 (or a re-opened 674) lands too, +61 would exceed the budget.
