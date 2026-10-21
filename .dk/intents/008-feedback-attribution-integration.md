---
id: "008"
title: "Integrate the unshipped #798 fix on v3.10.0"
version: "1.0.0"
created: "2026-10-20"
updated: "2026-10-21"
status: "imported"
owner: "Nick King"
repository: "data-kinetic/dkify"
legacy_path: ".dk/plans/2026-10-20-feedback-attribution-integration.md"
---

# Integrate the unshipped #798 fix on v3.10.0

The owner requested backlog resolution. Incident #798 was marked fixed by local commit 4afc54ab, but neither that commit nor its 3.9.1 port b8775b54 is in main or a release. Preserve the original implementation/evidence plans as historical records.

1. Apply the existing b8775b54 port onto exact v3.10.0 (3dc362b78a5e8f095b53d2104fb4691c4a22bf78) in an isolated worktree, keeping all intervening app, doctor, hook and version changes.
2. Validate feedback capture/privacy, unchanged frozen v1 output, opt-in v2, nudge precedence and the unchanged core-line budget. Run the full non-timing gate, then serial timing checks.
3. Publish a review PR. Keep #798 open until the fix lands; no global install, setup, release or historical incident rewriting.

Validation so far: focused feedback/contracts/nudge/budget tests passed; full non-timing gate passed, 3,162 tests in 82.34 seconds. No dependency, version or budget changed. The pre-existing aggregate store's lack of cross-process locking remains outside this change.

Final validation: `dkify --json check` passed with an isolated DKIFY_HOME. All 46 serial timing tests passed (3,162 deselected) in 65.90 seconds. Review PR: #812. No installed tool or real incident history was changed.
