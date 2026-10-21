---
id: "013"
title: "Refuse malformed sync ownership records (#799)"
version: "1.0.0"
created: "2026-10-20"
updated: "2026-10-21"
status: "imported"
owner: "Nick King"
repository: "data-kinetic/dkify"
legacy_path: ".dk/plans/2026-10-20-sync-record-shape.md"
---

# Refuse malformed sync ownership records (#799)

Owner request: resolve the backlog; reproduce and fix the sync AttributeError without losing file ownership.

1. Reproduce null/incorrectly shaped .dk/.sync.json data through sync in an isolated project. Cover root, files, per-file entries and blocks; assert existing managed and edited files survive.
2. Validate the parsed ownership record before rendering, raising the existing ConfigError so sync reports a clear precondition error instead of an AttributeError. Preserve missing/legacy optional fields and existing valid records; never reset ownership to force an overwrite.
3. Run the reproduction and surrounding sync/transaction tests, then the required non-timing gate and dkify check. Commit an isolated fix and open a review PR; no merge or release.

Evidence: 14 malformed-record cases failed on v3.10.0, including the reported NoneType AttributeError. All cases pass after validation, preserving the corrupt record and existing files. Surrounding checks: 127 passed. Full non-timing gate: 3,155 passed in 83.98 seconds. `dkify --json check` passed with an isolated DKIFY_HOME. Core budget remains 15,350; no dependency or version change.
