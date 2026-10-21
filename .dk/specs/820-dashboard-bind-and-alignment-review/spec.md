# Dashboard bind failure and ecosystem alignment review

**Feature**: `820-dashboard-bind-and-alignment-review`
**Date**: 2026-10-21
**Source**: Owner's request to review `dkos-intent-sync.md` and `strategic-proposition.md` against dk-os and dkav3, and reported dashboard traceback (feedback `7e98bff85e294dd1`).

- FR-001: An occupied dashboard port returns exit 2 with an actionable diagnostic, without a traceback, bug incident or browser launch. Retain explicit port selection and `--port 0` behavior.
- FR-002: Produce a source-backed comparison distinguishing implemented, deferred and unproven launch claims, with owners and concrete closure evidence across dkify, dk-os and dk-alchemy-v3.
- FR-003: Preserve the owner's untracked drafts and make no changes to the sibling repositories or live deployment state.
- FR-004: Follow-up requested by the owner: the dashboard uses the full browser viewport width and at least its height, retaining responsive stacking and normal vertical scrolling when content is taller.

Acceptance: reproduce the bind failure with a real held socket; prove human and NDJSON diagnostics, no browser launch, and serving on an OS-selected free port. Run surrounding dashboard/report tests, the configured gate, and `dkify --json check`.
