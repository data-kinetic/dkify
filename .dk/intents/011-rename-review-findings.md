---
id: "011"
title: "Fix rename review findings before merge"
version: "1.0.0"
created: "2026-10-20"
updated: "2026-10-21"
status: "imported"
owner: "Nick King"
repository: "data-kinetic/dkify"
legacy_path: ".dk/plans/2026-10-20-rename-review-findings.md"
---

# Fix rename review findings before merge

Owner authorized clearing dkify merges. Review of the combined #806 head surfaced two findings in the inherited #809 implementation; they apply to #809 itself.

1. Reproduce the already-moved shortcut accepting an open task/swarm and the printed command failing to commit an untracked feature.
2. Share the idle-feature checks between normal and already-moved rename paths, and print an explicit scoped staging command with only valid commit pathspecs for untracked features. Preserve history, existing moved-checkout behavior and unrelated files.
3. Run focused regressions and the full gate; push the verified descendant to #809 for fresh CI before merging. Keep #806's private-repository acceptance hold intact.

Evidence: all three new acceptance cases failed before the fix. Focused rename/feature-number/budget checks: 30 passed. Full non-timing gate: 3,206 passed in 79.89 seconds. Both already-moved open-work cases now refuse before carrying records, and the printed untracked-feature commands commit successfully. The existing tracked-feature command sequence is unchanged.
