# Changelog

## 2026-10-25

- spec.md written by /dk-auto from intent 029 (v1.0.0); US3 reuses `dkify upgrade` rather than adding a separate register (see Assumptions).
- clarify (auto): 3 assumptions (pin forms, held pinned repos, trusted sources); 1 pending (install consent).
- plan: plan.md + research.md (R1–R4); decisions D-20261025-pin-dispatch-in-cli, D-20261025-install-impact-reuses-upgrade; 3 stages.
- tasks: 11 tasks in 3 phases; graph check clean; 6 waves (widest 3).
- analyze (--fix, 1 round): A1 [high] FR-008 vs the plan fallback fixed in spec.md; open: medium 2 (pending consent, offline add), low 2, info 1.
- /dk-stage init: 4 stages (T001-T004, T005-T008, T009-T010, T011); Stage 3 entry waits on the consent answer.
- Owner answered consent on 2026-10-25: warn, then proceed (FR-008 and docs updated; A2 resolved). PRs must state potential overlap.
- T001 landed (ffd7b288). Replan: T012 added to Stage 2 (setup adds pinned builds; existing CI pins).
- Stage 1 implemented: T001 ffd7b288, T002 e8704e2e, T004 ce01e161, T003 e647d214 (2nd verify; the 1st failed on an existing prose assertion in test_codex_guards). FR-011 narrowed to the upgrade schemas' existing codes.
