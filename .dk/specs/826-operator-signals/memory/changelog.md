# Changelog: 826-operator-signals

- 2026-10-23 — Re-baselined and renumbered 823 → 826 against origin/main 427a8b4e (working with dk/dkify-architecture/2026-10-23-friction-features-rebaseline.md): split into a #757 stage and a #758 stage, doctor code `doctor.tags-unenforced`, payback row T002 deleted, funding per N2.
- 2026-10-21 — Created by `dkify feature new` from origin/main 1ea45a55 for #757 and #758 (Philipp took the unowned feedback incidents into the dkify lane). Reproduced both on a clean DKIFY_HOME (research/repro-757.sh, repro-758.sh); found a row outside every stage range invisible to status and close, and an empty tag table when every tag is inactive.
- 2026-10-21 — spec.md written (4 stories, 13 FRs, 4 SCs); clarified with 7 recorded assumptions (due grammar, notes read, stale by ids, exit code unchanged, check unchanged, doctor warns, init line unchanged).
- 2026-10-21 — plan.md, research.md (R0–R6) and contracts/operator-signals.md; decisions D-20261021-due-lines-in-verification, D-20261021-stale-plan-by-ids and D-20261021-zero-tags-told-early appended to `.dk/memory/decisions.md`.
- 2026-10-21 — tasks.md: 9 tasks in 6 phases (1 premium row); payback row first so the core budget holds per task; `dkify graph check` clean.
- 2026-10-21 — /dk-analyze: critical 0, high 0; medium 3, low 1, info 3 (analysis.json); planning committed.
