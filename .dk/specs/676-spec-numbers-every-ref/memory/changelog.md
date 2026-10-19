# Changelog: 676-spec-numbers-every-ref

- 2026-10-18 — Spec created from dkify#704 by /dk-auto: 3 stories, 10 FRs, 6 SCs. Defect reproduced on v3.8.1 in a scratch repo (research R1).
- 2026-10-18 — Clarify (auto): 5 questions answered as assumptions (local branches, other worktrees as P3, one warning naming all, warn not refuse, no automatic fetch).
- 2026-10-18 — Plan: research R1–R8 (repro, batch cost, partial clones, width, red-first under the gate), contract `contracts/feature-new.md`, quickstart; decisions D020–D021 appended to `.dk/memory/decisions.md`, 5 more in plan.md.
- 2026-10-18 — Tasks: 11 rows in 6 phases, 0 held; graph check clean; 8 waves (widest 4: the red-first rows T002–T005); critical path T001→T002→T006→T007→T009→T010→T011.
- 2026-10-18 — Analyze: 1 round, 0 critical, 0 high; fixed 2 medium (FR-002 test, FR-006 test discriminates width) and 1 low; analysis.json written.
- 2026-10-18 — Implemented T001-T011: `taken_numbers` reads `.dk/specs` at every local, remote-tracking and held live tip (one cat-file, one show), names unfetched live branches in one warning, counts other worktrees; `paths.git` gains `input`; `/dk-specify` fetches first; UPGRADING bullet. Core +16 (13,399 → 13,415). Closes #704.
