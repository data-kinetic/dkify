# Final local proof (T012), 2026-10-19

- **Gate**: `pytest -n auto -m "not timing" -x` at two workers passed in every row's verify run (T001-T011, T017); T012's own run is the last.
- **Timing tests**, serially and alone (`pytest -m timing -p no:xdist` through solo-run): all pass.
- **Core lines** (SC-006): `src/dkify` is **13,462** non-blank Python lines against **13,399** at the base: **+63** (per-area table in `trim-pass.md`; the trim pass removed 2). `CORE_LINES` = 13,500 is untouched. With #739 (+16) and #749 (+11) under this branch, 13,399 + 16 + 11 + 63 = **13,489**, within the budget by 11 lines.
- **Quickstart** by hand in a scratch repo (bare origin, throwaway `DKIFY_HOME`, this checkout's dkify), the `both` gate that fails only when `from_main.txt` and `from_feature.txt` both exist:
  1. After `task verify T001` (green): `dkify tasks` prints no NOT VERIFIED.
  2. After `git merge origin/main`: `NOT VERIFIED: HEAD took in origin/main at 8aaa76376fe8 (a merge or a rebase) after the last run of every gate; run them on the committed head: \`dkify gates run\` on a clean tree`.
  3. `dkify gates run`: `gate both FAIL … both: exit 1`, `gates: fail …; recorded as the full-gates run on db9bc485ebc5`, exit 1. Then `dkify tasks`: `NOT VERIFIED: gate both failed on db9bc485ebc5 (both: exit 1); fix it, commit, then \`dkify gates run\``.
  4. After `git rm from_feature.txt` and a commit: `gates: pass; recorded as the full-gates run on 4033d880ccba`, exit 0, and `dkify tasks` prints no NOT VERIFIED.
  5. On the red head: `dkify --json tasks` has `merged_head` set; `data.json` of `dkify dashboard` has `merged_head` and `index.html` contains NOT VERIFIED; `dkify report log --md` prints `**NOT VERIFIED**: gate both failed on db9bc485ebc5 (both: exit 1); fix it, commit, then \`dkify gates run\``.
- **Hooks stay out** (FR-010): `merged_head` is called from `tasks_cli.py`, `stage.py` and `report.py` only; `hooks.py` and `nudge.py` name it nowhere. `nudge.py` imports `report` but calls neither `build_dashboard_data` nor `log_digest`, the two `report.py` functions that read it, and `hooks.py` imports none of the three modules.
- **Skill passages** read against FR-011: `/dk-build` step 6 merges the default branch in (a conflict stops and is reported, never resolved), runs `dkify gates run` in the foreground with `verify_timeout_ms`, and requires `merged_head` null before `stage close` or `gh pr create`; `/dk-implement` step 1 runs `dkify gates run` first when `merged_head` is set. `dk-stage.md` is unchanged.
