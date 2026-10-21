---
id: "006"
title: "Durable agent attribution for local feedback"
version: "1.0.0"
created: "2026-10-20"
updated: "2026-10-21"
status: "imported"
owner: "Nick King"
repository: "data-kinetic/dkify"
legacy_path: ".dk/plans/2026-10-20-codex-feedback-attribution.md"
---

# Durable agent attribution for local feedback

## Scope and owner

Owner: Codex. Due: 2026-10-20. User authorized fixing feedback capture and ensuring Codex issues are retained. Isolated branch `fix/codex-feedback-attribution`; no publishing or installed-tool changes.

## Plan

1. Preserve the current incident fingerprint and frozen default v1 export. Add durable last-agent and per-agent occurrence counts to local incident records and an allowlisted agent field to occurrence lines. Prefer explicit hook agent, then existing environment detection. Attribute old counts to unknown; never infer historical counts from overwritable detail.
2. Add opt-in `feedback incidents --schema dk.incident.v2` with the existing safe projection plus fixed allowlisted agent counts, its schema and documented cross-agent semantics. Keep private summary, traceback, project/path and detail outside export.
3. Test manual Codex feedback, CLI exceptions, explicit hooks, cross-agent aggregation, old-record upgrades, malicious agent values, privacy and both export contracts. Run focused tests, the full non-timing gate and serial timing checks before an attributed commit.

## Acceptance

- One bug fingerprint still aggregates reports across agents. Counts retain earlier agents after later occurrences; new occurrence lines identify their agent.
- Codex environment is detected for manual feedback and CLI exceptions. Explicit hook identity overrides environment.
- Frozen v1 contracts and output remain unchanged. V2 accepts only claude/codex/omp/unknown keys; counts sum to total. Legacy observations remain unknown.
- No real feedback store writes, network sends, dependency additions, gate changes, version bump, push, PR, or install.

## Verification and remaining boundary

- Implemented: durable last-agent and fixed per-agent counts, explicit-hook precedence, environment detection for manual feedback and exceptions, safe opt-in v2 and unchanged frozen default v1.
- Final-head focused feedback/contracts/nudge checks: 218 passed.
- Full repository gate: `uv run pytest -n auto -m 'not timing' -x --verbosity=-1` — 3,121 passed.
- Serial timing checks: `uv run pytest -m timing` — 46 passed. An earlier overlapping timing attempt was not used as verification evidence.
- Source-line budget remains unchanged and passes at 15,100; no gates, existing contract pins, CI, dependency, or version settings were loosened.
- Existing aggregate storage uses atomic replace without cross-process locking; this change preserves that behavior. Occurrence lines remain append-only. Counts are verified for serial cross-agent observations; exact concurrent aggregate counts are not claimed.
- The fix is committed source only. The installed executable and original machine feedback incident remain unchanged until the lead installs and verifies the stamped commit.
