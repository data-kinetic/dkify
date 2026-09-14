# dkify 2.2 reconciliation [NOLOG]

User-approved implementation plan, 2026-09-14.

Baselines: dkify 232dfa6f102388707621d9ccafbb9ca5612e7552; Carbon 512c8c63bbde1ff0e9edbe38bbaf329db72ff23e. Original dirty worktrees are preserved.

1. Reconcile routing/distributor/updater as complete units; defer voice; fix Goose rendering; inventory branches/issues.
2. Bind hosted mesh enrollment to repository/project/workspace and automatically observe local harness runs; preserve standalone without Carbon. Add runs submit/status/cancel.
3. Add explicitly enabled local workers and org/actor/repo-scoped leased pull execution; isolated pinned worktrees, 30s renewal/120s expiry, cancellation, fencing, no automatic reassignment. Extend Fleet and dispatch UI.
4. Verify installed wheel, contracts, concurrency/failure/tenancy, frontend and real local/E2B/ARC acceptance. Publish immutable prerelease artifacts, then exact stable 2.2.0 artifacts only after acceptance. Preserve optional telemetry consent and existing refinement/publication semantics.

## Progress
- [x] Isolate current remote-main sources and preserve existing work.
- [x] Coherent routing/updater changes and Goose fix.
- [x] Enrollment and workflow CLI.
- [x] Local worker API, client, and frontend.
- [ ] Required verification, pilot artifacts, live acceptance and stable certification.

Never mark skipped or blocked acceptance as passing; never certify old source evidence as the current release.

## Verification checkpoint
Source tests: broad dkify2281 passed/11 optional skips with outdated Goose assertion corrected by focused rerun; distributor174 passed/10 optional skips. Final affected174 passed/5 optional skips. New worker14 tests and actual Goose25 tests passed. Carbon76 backend/live PostgreSQL tests,11 UI component tests,3 browser scenarios and Python-to-Nest HTTP acceptance passed. All source claims remain distinct from packaged/live-provider acceptance.
