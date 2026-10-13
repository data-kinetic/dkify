# Changelog: 002-plane-plugin-home

- 2026-10-10: spec written from the owner's brief (the plane plugin's home moved to dk-harnesses; dkify still points at dkify-marketplace-private). Each named reference was read on `origin/main` (`d7a6205b`); two more living pointers were found (the stage contract test's description, feature 001's context and its active blocker T006-B001) and one load-bearing mention (the leak rule).
- 2026-10-10: clarified from the brief and the repository's rules (five answers, in `spec.md`).
- 2026-10-10: plan written: text for the living pointers, one test that holds them, D006, and the leak rule gains the new home on its one line.
- 2026-10-10: tasks written: T001 (US1), T002 (US2), T003 (US3), one per phase.
- 2026-10-10: T001 (`85f365dc`), T002 (`386bf3d0`) and T003 (`22911764`) landed, each through `dkify task verify`. Each new test was run first against the unchanged tree and failed there: 7 for T001, 3 for T002, 2 for T003. The local pytest gate's 180 s ran out once on this busy host (the suite was at 72%, nothing had failed); the attempt was restored and verified with a local-only limit of 600 s (`.dk/config.local.toml`, not committed).
