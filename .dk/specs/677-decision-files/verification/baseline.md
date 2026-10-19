# Baseline (T001), 2026-10-18

- Non-blank Python lines in `src/dkify` at this branch's base (`f6212585`): **13,399**. `CORE_LINES` = 13,500, so 101 are free.
- Current `origin/main` is still `f6212585`: 13,399. Pending against it: PR #712 (open, about +61), PR #739 (676, +16, open), and 678 (about +45).
- Ruling of 2026-10-18 (D022): this feature takes research R3's packaged script. Estimate: **0** core lines for the command; **about +8** for the
  `.gitattributes` block (T011). Core lines are recorded again in T011's commit and in T016.
- The gate (`pytest -n auto -m "not timing" -x`) passes at two workers before any change: this row's own verify run is that proof (SC-005).
