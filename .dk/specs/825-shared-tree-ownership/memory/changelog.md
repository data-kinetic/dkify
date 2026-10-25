# Changelog: 825-shared-tree-ownership

- 2026-10-23 — Re-baselined and renumbered 822 → 825 against origin/main 427a8b4e (working with dk/dkify-architecture/2026-10-23-friction-features-rebaseline.md): all anchors verified unchanged, budget figures updated, upgrade-activation consequence added.
- 2026-10-21 — Created by `dkify feature new` from origin/main 1ea45a55 for #754, #752 and #756 (Philipp took the unowned feedback incidents into the dkify lane). Reproduced all three on a clean DKIFY_HOME; found that a red verify also reverts a foreign edit.
- 2026-10-21 — spec.md written (4 stories, 13 FRs, 5 SCs); clarified with 6 recorded assumptions (ownership rule, undeclared changes, legacy rows, no stash, dirty full gates, older stashes).
- 2026-10-21 — plan.md and research.md (R0–R4); decisions D-20261021-task-owns-declared-paths and D-20261021-swarm-never-stashes appended to `.dk/memory/decisions.md`.
- 2026-10-21 — tasks.md: 9 tasks in 4 phases (2 premium code rows); `dkify graph check` clean.
- 2026-10-21 — /dk-analyze: critical 0, high 0, medium 2, low 1, info 4 (A5, A6 applied to T002) (analysis.json); planning committed.
- 2026-10-21 — /dk-analyze round 2: A8 (high: the ownership row would break the core budget before the stash removal lands) fixed by putting the swarm stage first (phases and stages reordered, ids renumbered before any work); A5 and A6 now sit in T005. Open: critical 0, high 0, medium 2, low 1.
