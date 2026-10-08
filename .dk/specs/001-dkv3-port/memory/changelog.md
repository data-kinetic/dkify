# Changelog: 001-dkv3-port

- 2026-09-29 — spec.md created by /dk-auto from briefs/00-dkv3-port-to-3.5.md (6 stories, 24 FRs).
- 2026-09-29 — /dk-clarify --auto: 4 assumed, 1 pending (B1 budget ruling).
- 2026-09-29 — /dk-plan: plan.md, research.md (R1–R5), contracts/cli.md, contracts/stage-view.md; decisions D001–D003.
- 2026-09-29 — /dk-tasks: 18 tasks, graph clean, 7 waves (widest 4).
- 2026-09-29 — /dk-analyze --fix: 1 round; critical 0, high 0, medium 2 (A1 fixed, A5 = B1 budget), low 1.
- 2026-09-29 — Stage 3 (DKOSPLAT-75): T008 cdecc63, T009 6f9a188, T010 21da0b3 landed via task verify; core lines 10,964 (+8, within budget). Stage not closed: a close needs a person.
- 2026-09-29 — Stage 4 (DKOSPLAT-61) reworked for the budget (D004): finalizer = share/hooks/commit-msg.sh; core 10,993 after S3+S4 (+20 net, with 13 lines of proven-dead or duplicated core removed).
- 2026-09-29 — #509 review fixes: packaged-only hook (sync + `dkify path --packaged`), CI reads mode and rule from the base commit, whole-message range check, T244 template moved here from #512.
- 2026-09-29 — Stage 1 (DKOSPLAT-77): T001–T005 landed on 001-dkv3-port-s1-dkosplat-77 (stage evidence + closure, dk.stage-status v1/v2, branch plan gate). Core +275 non-blank lines (11,231 vs CORE_LINES 11,000: B1).
- 2026-09-29 — Stage 1 (DKOSPLAT-77) reworked for option (d) (D005): core keeps the Closed-by field + branch plan gate; data tables to share/data. Core 10,934 after S3+S4+S1.
- 2026-09-29 — #510 review fixes: plan gate counts plans committed on main (upstream, else last commit) in 3 git calls; `stage close` refuses without a CI-success Closed-by line (--no-evidence = claim); share/scripts/stage-evidence.sh (first non-passing run decides; no runs = refusal); data read from the packaged layer only; the loose `basic` pattern is log-only.
- 2026-09-29 — Stage 2 (DKOSPLAT-60): T006–T007 landed on 001-dkv3-port-s2-dkosplat-60 (stage-view consumer contract; plane plugin acceptance list). No core lines added.
- 2026-09-29 — Stage 5 (DKOSPLAT-64) rebuilt at its smallest (+55 core; the claims check dropped as redundant with the drift check). Stacked total 10,990 of 11,000 after option (d) (D005).
- 2026-09-29 — #512 review fixes: an AGENTS block under a record from before block hashes is backed up and warned, never overwritten silently; T244 moved to #509. Core at 11,000 of 11,000.
- 2026-10-08 — Stage 1 (DKOSPLAT-77) closed: #510 merged 2026-10-05 as d01862df; CI run 37388731580 on the merge commit is green.
- 2026-10-08 — Stage 2 (DKOSPLAT-60) closed: #511 merged 2026-10-05 as 364c96b8; CI run 37389000684 on the merge commit is green.
- 2026-10-08 — Stage 3 (DKOSPLAT-75) closed: #508 merged 2026-10-05 as 2e6fcf77. CI run 37386799837 on the merge commit failed attempt 1 on `test_plan_gate_p95_latency` alone (Python 3.11: p95 215 ms from one 223 ms sample among nineteen of 50–54 ms; budget 80 ms × 2.0). Attempt 2, the failed job re-run on 2026-10-08, passed (667 passed, 4 skipped).
- 2026-10-08 — Stage 4 (DKOSPLAT-61) closed: #509 merged 2026-10-05 as 24db3d79; CI run 37388476809 on the merge commit is green.
