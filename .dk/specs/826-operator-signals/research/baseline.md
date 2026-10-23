# Baseline (T001)

Branch head 6ccf39af, `origin/main` 427a8b4e (fetched 2026-10-23; main has not moved since the re-baseline).

| Measure | Value |
|---|---|
| `src/dkify` non-blank Python lines, branch head | 18,324 |
| same, `origin/main` | 18,324 |
| same, `origin/chore/core-trim-oct23` (#860) | 18,288 (-36) |
| `CORE_LINES` | 18,350 (26 free on main; at least 30 needed was the stop rule for the planned base: this base is the trim-free main, Stage 1 adds about +17, so it fits without #860) |
| `dk-build.md` bytes | 8,918 |
| `dk-stage.md` bytes | 6,084 |
| `dk-constitution.md` bytes | 4,591 |

Focused suite (`test_stage`, `test_stage_contract`, `test_check`, `test_skill_lint`, `test_doctor_hygiene`, `test_upgrade_doctor`, `test_upgrade_contracts`, `test_tasks_graph_stage`, `test_core_line_budget`) passes with uv 0.12.23 (the repository pin) first on PATH.

`research/repro-757.sh` and `research/repro-758.sh` re-run on this checkout in empty scratch dirs. Output matches the committed logs apart from the date lines and one count: `repo ready for claude` reports 34 files where the 758 log has 31 (main added files since the log was recorded). Neither output mentions the due re-check or the stale plan (757) or the tags leg (758), as in the logs.
