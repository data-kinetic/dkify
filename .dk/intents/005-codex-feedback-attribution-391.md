---
id: "005"
title: "Port durable feedback attribution to installed 3.9.1 base"
version: "1.0.0"
created: "2026-10-20"
updated: "2026-10-21"
status: "imported"
owner: "Nick King"
repository: "data-kinetic/dkify"
legacy_path: ".dk/plans/2026-10-20-codex-feedback-attribution-391.md"
---

# Port durable feedback attribution to installed 3.9.1 base

Owner: Codex. Due: 2026-10-20. Base: `4eb049eea05ab045348b84dea8b16c449632455a`.

## Plan

1. Reapply the reviewed attribution change from `4afc54aba9e4ae530aeb84cf392baa477097efd8` to an isolated 3.9.1 worktree, preserving release version and every newer change.
2. Check default frozen v1 contracts, opt-in attributed v2 contracts, existing privacy, source line budgets and explicit hook/environment precedence. Run full configured non-timing gate followed by serial timing suite.
3. Run isolated manual Codex, CLI crash, hook error/slow, v1/v2 and privacy probes. Commit the tested port with repo attribution. Report exact SHA to lead for integration.

## Boundaries

Do not install globally, run setup/sync, modify the original checkout or research feature branch, send feedback, mark incident status, or overwrite historical incident provenance. Existing aggregate concurrency limitation remains as documented in the original implementation plan. This port does not claim an installed fix until the lead verifies its integrated build.

## Port adjustment

3.9.1 adds five core lines outside the feedback module. Preserve those fixes and the existing 15,100-line limit by reusing feedback's existing atomic `_save` helper, removing two unused feedback-only constants, and checking legacy attribution dictionary shape at lookup. No gate or newer source change is weakened.

## Verification

- Focused feedback/contracts/nudge/source-budget tests: 222 passed, 3 timing deselected.
- Required full non-timing gate: `uv run pytest -n auto -m 'not timing' -x --verbosity=-1` — 3,129 passed in 82.80 seconds.
- Serial timing suite: `uv run pytest -m timing` — 46 passed, 3,129 deselected in 58.09 seconds.
- Isolated 3.9.1 local executable probes: manual Codex capture, CLI crash, explicit Codex hook error and slow hook overriding Claude environment, occurrence attribution, frozen canonical v1 vectors, v2 schema/counts and malicious-agent/privacy checks all passed in a temporary feedback store.
- Version remains 3.9.1. Release metadata/lock, newer hooks/features/swarm fixes, existing frozen v1 contracts, CI and source-line budget are unchanged. The port fits 15,100 core lines.
- No global installation, setup/sync, original-checkout edit, real-feedback mutation, external send, push or publication was performed by this port task. Lead owns integrated installation and installed-commit verification.
