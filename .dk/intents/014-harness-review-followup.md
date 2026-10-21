---
id: "014"
title: "Landed harness review corrections"
version: "1.0.0"
created: "2026-10-21"
updated: "2026-10-21"
status: "imported"
owner: "Nick King"
repository: "data-kinetic/dkify"
legacy_path: ".dk/plans/2026-10-21-harness-review-followup.md"
---

# Landed harness review corrections

The #815 merge retains two P2 findings and raises CORE_LINES without a recorded owner ruling. Restore the recorded 15,350 limit, remove source manifests from runtime dependency resolution, and validate the raw commands/verbs list before adapting its entries. Keep the supported harnesses/ layout and OMP delivery fixes.

1. Reproduce malformed descriptions and source-only/shadowing dependency acceptance with focused tests.
2. Fix the validation paths, remove the unused source-version helper, and trim redundant comments in the touched code as needed to fit the existing budget alongside pending #702/#809. Add the already-proven mixed-agent locking regression.
3. Run focused tests, the unchanged budget, full non-timing gate and dkify check; integrate the latest reviewed #702/#809 heads in a disposable trial for interactions. Open a reviewable correction PR, wait for green head CI, then merge with the owner's merge authorization.

No version, dependency, host, release policy or owner budget change. Preserve #812 incident v1/v2 and attribution semantics.

The first full run exposed three dogfood failures: #815 changed the generated guide template without refreshing this repo's AGENTS.md. Regenerate that block with this checkout and an isolated DKIFY_HOME, then prove the dogfood cases and final combined tree. Initial focused suite passed; raw-field/source-dependency reproductions failed in 14 of 16 cases on main.
