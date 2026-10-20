# Changelog: 739-feature-rename

- 2026-10-20 — Spec written by /dk-auto (specify) from dkify#705. The input was relayed by Philipp's chief-of-staff for planning (Plane DKOSPLAT-122), stacked on PR #750 (07e8476b). It has 5 stories, 12 FRs and 6 SCs.
- 2026-10-20 — Clarify (--auto): 5 questions, all answered with recorded assumptions, none pending. They cover the commit, what "quoted" means, which text is a match, other checkouts' records, and the optional new name.
- 2026-10-20 — Plan written: plan.md, research.md (R1–R10, with git spikes on `git mv` and pathspec commits, and the quote rule run on the issue's three cases), data-model.md, contracts/cli.md and quickstart.md. Decisions D-2026-10-20-rename-rewrites-structural-refs and D-2026-10-20-rename-carries-records were recorded as files. Estimated core cost: about +100 lines.
- 2026-10-20 — Tasks: 13 rows in 5 phases, none held. The four red-first test rows share one phase; each behaviour change has a strict-xfail test row with `raises=`. `graph check` is clean (13 rows, 0 errors, 0 warnings) and gives 9 waves, at most 4 wide.
- 2026-10-20 — Analyze (--fix), 2 rounds. Round 1 found one high (A2: a re-run after an interrupted rename skipped the dirty-tree check) and fixed it by applying the check on both paths. It also fixed three mediums: the active feature set when none was recorded (A3), no test for untracked files in the folder (A4), and a never-committed folder breaking `git mv` (A5). Round 2 fixed two lows and left no critical or high. Open: the core budget, which Philipp accepted until #743 (A9), other checkouts (A10), the quote heuristic (A11), and sibling-lane text conflicts (A12).
- 2026-10-20 — Merged origin/main (36690320, v3.9.0) in at fe07f95e. v3.9 ships `feature rename` (7446f0e5). The merge carried main's tree plus this feature's spec folder, its two decision files and T003–T005's tests; main's `tests/unit/test_feature_rename.py` replaced T002's. T006 was abandoned (two `gate_failed` attempts and a third begun) and is forgotten.
- 2026-10-20 — Re-scoped against v3.9 (research R11, R12). I reproduced on v3.9:
  - a `blocked` task and an `awaiting_merge` task show `runnable` after a rename;
  - the attempt count restarts;
  - the old branch names no feature;
  - the templates' backticked `**Feature**:` value is missed;
  - `rename 003 004` makes `003-004`;
  - a `task verify` before the move is committed splits it.

  Changes to the rows:
  - dropped T006–T010, with citations in tasks.md;
  - added T014 (realign the tests), T015 (trim, −7), T016 (headers, +1), T017 (carried attempts, +11), T018 (matches and commands, +12) and T019 (numbers, +5);
  - kept T011–T013, revised.

  The two decision files became D-20261020-rename-lists-matches and D-20261020-rename-carries-latest-attempts in `.dk/memory/decisions.md`. Net core cost is about +22, against 25 free lines shared with 740–743 and #792. The example names in these docs are neutral now.
