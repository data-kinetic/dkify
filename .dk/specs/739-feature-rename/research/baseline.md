# Baseline: 739-feature-rename

Measured 2026-10-20, non-blank lines of `*.py` under `src/dkify` (the count `test_core_line_budget` makes).

| Where | Non-blank lines | `CORE_LINES` |
|---|---|---|
| this branch's base, 07e8476b (`678-merged-head-gates`) | 13,489 | 13,500 |
| `origin/main` (f6212585, v3.8.1) | 13,399 | 13,500 |
| `origin/738-s1-legacy-purge` (#743, draft) | not counted here | 15,000 |

Merge state of the stack and #743: #739, #749, #750 and #743 are all open; #743 is a draft. Nothing has merged.

This feature's estimate (plan, Core lines): about +100 (85 to 115), taking `src/dkify` to about 13,590.

`test_core_line_budget` passes at the base (13,489 <= 13,500). After this feature it is expected to fail until #743 raises `CORE_LINES` to 15,000; Philipp accepted that on 2026-10-20. The budget test is never edited here.
