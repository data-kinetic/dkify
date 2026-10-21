---
id: "015"
title: "Keep dkify's maintainer principles local and small"
version: "1.0.0"
created: "2026-10-21"
updated: "2026-10-21"
status: "imported"
owner: "Nick King"
repository: "data-kinetic/dkify"
legacy_path: ".dk/plans/2026-10-21-maintainer-principles.md"
---

# Keep dkify's maintainer principles local and small

Nick asked to separate the broadly reusable scaffolding baseline from the rules needed to maintain dkify itself, without adding process burden.

1. Confirm constitution selection and init seeding: constitution files replace one another; init seeds shared memory templates and preserves existing project memory. Keep the machine constitution and shipped consumer templates unchanged.
2. Replace this repo's generic principles with a short maintainer guide: agent-native portable core, predictable scaffolding, stable consumer contracts, optional integrations, scoped work and truthful full verification. Keep detailed conventions/budgets in AGENTS.md and owner rulings in decisions.md. Record this split as a decision.
3. Run sync and existing focused constitution/scaffold/dogfood checks; inspect the diff and confirm only local documentation changed. No new tag, gate, dependency, runtime feature or rollout. Prepare the isolated branch for review; leave the main checkout unchanged.

Files: .dk/memory/principles.md, .dk/memory/decisions.md, this plan. Generated tracked changes from sync must be inspected; unrelated changes are outside scope.

## Delivery

Nick's subsequent “Continue” authorizes completing delivery of this reviewed maintainer split: publish the branch, obtain review and final-head CI/image checks, merge with a merge commit, then fast-forward the main checkout. Preserve the machine constitution, consumer seeds and existing untracked root files. No release or new enforcement is part of this change.

Local validation completed: 11 constitution tests, one dogfood gate test and 81 init/sync tests pass (93 total); sync --check and dkify check pass. Tag check exits3 because no active tags are configured; no tag enforcement is claimed. Only the three declared documentation files changed.
