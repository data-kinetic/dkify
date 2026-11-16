---
id: "046"
title: Remove the Context Mode integration and its Elastic-2.0 dependency
kind: "refactor"
status: "ready"
owner: "Nick"
created: "2026-11-15"
updated: "2026-11-15"
version: "1.0.0"
appetite: "one PR"
features: []
repository: "https://github.com/data-kinetic/dk.git"
---

# Intent: delete the optional Context Mode lane and keep the usage wire honest

## Outcome

The optional Context Mode lane is gone from the dkify subtree: no wrapper, pin, lockfile, fixtures, tests,
capability rows or notices that exist only for it. The tree's only Elastic-2.0 dependency disappears with it.
Usage capture still writes a valid `dk.task-usage.v1` record, `dk.run.v3` is unchanged, and historical records
that carry `context_mode` or a Context Mode `extensions` stamp keep reading.

## Users and situation

When a reviewer audits dkify's dependencies or licenses, they want no Elastic-2.0 package left in the tree, so the
unresolved license question cannot block publication of an optional lane nobody wired in.

## Current state (verified)

- `packages/py/dkify/scripts/context_mode/` holds the wrapper, runtime, launch, replay and wiring modules with a
  `package.json`/`package-lock.json` pinning **context-mode 1.0.169** as Elastic-2.0 (`scripts/context_mode/package-lock.json`).
- Seven `tests/unit/test_context_mode_*.py` files, `tests/fixtures/context-mode/hooks-structure.json` and the
  `[context-mode-opt-in]`, `[context-mode-guards]`, `[context-mode-replay]` rows in `capabilities.toml` prove it
  (`capabilities.toml`).
- `src/dkify/usage.py` defines `CONTEXT_MODE_PREFIX`, `CONTEXT_MODE_SERVER`, `load_state`, `read_request` and
  `cohort`, and emits `context_mode` on every `dk.task-usage.v1` record (`src/dkify/usage.py`).
- The shipped `dk.run.v3` schema has no `context_mode` property: the field lives only on the `dk.task-usage.v1`
  log record, and the projection reads past it (`schemas/dk.run.v3.json`; `usage.project_run`).
- `tests/fixtures/transcripts/expected.json` carries a `cohort` key and `tests/fixtures/run-v3/*.json` carry
  `context_mode`, so removing detection moves those fixtures too (`grep -rn context_mode tests`).

## Workstreams

### W1. Delete the integration; keep the record shape valid (P1)

- **Problem:** the Elastic-2.0 pin and everything that exists only to install, launch, replay or describe it is the
  one unresolved license question, and `usage.py` emits a field nothing else consumes.
- **Do:** delete `scripts/context_mode/`, the seven `tests/unit/test_context_mode_*.py`, `tests/fixtures/context-mode/`,
  the `[context-mode-*]` blocks in `capabilities.toml`, the Context Mode section and Elastic-2.0 text in
  `THIRD_PARTY_NOTICES.md`, the Context Mode/Elastic-2.0-only rows and links in `docs/licensing-review.md`, and
  `test_context_mode_wrapper_does_not_relicense_its_dependency` in `tests/unit/test_licensing.py`; drop
  `CONTEXT_MODE_PREFIX`, `CONTEXT_MODE_SERVER`, `load_state`, `read_request`, `cohort` and the `context_mode`
  emission from `src/dkify/usage.py`, keeping `extensions: []`; update the run-usage tests and fixtures so every
  projection stays valid.
- **Don't:** do not bump `dk.run.v3`, do not change the workflow executor, and do not touch historical CHANGELOG
  entries.
- **Done when:** `uv run --package dkify pytest -q tests/unit/test_licensing.py tests/unit/test_run_usage_capture.py
  tests/unit/test_run_usage_transcript.py tests/test_capabilities.py` passes and `grep -rn Elastic packages/py/dkify`
  names only dated history.
- **Risk:** medium — the field sits on records already written; a reader that requires `context_mode` would break, so
  the field stays optional and historical records keep theirs.

## Constraints

- `packages/py/dkify` is the project the plan gate judges this branch against; the intent lives there.
- Green is the five narrow targets above plus `dkify check`; the full suite is not required by this intent.

## Out of scope

- Re-adding any context-compaction integration, or a replacement plugin lane.
- Rewriting historical specs, decisions or CHANGELOG entries that record the lane.

## Known answers

- Is `context_mode` in `dk.run.v3`? No — it is a `dk.task-usage.v1` field, so the wire contract does not move.
- What happens to a historical record with `context_mode`? Readers ignore it; the field is optional.

## Verification

The five narrow pytest targets and `dkify check` green; a `grep` shows no Elastic-2.0 reference outside dated
history. Nick reviews the PR.

## Unchanged behaviour (kind: refactor)

- `dk.task-usage.v1` records keep `extensions` (`[]` when no plugin is stamped) and every measured field; the
  `dk.run.v3` export stays valid, withholding only a historical record whose `extensions` is null, as today.
- Historical `task.usage` records that carry `context_mode` or a Context Mode `extensions` stamp keep reading and
  exporting, proved by `tests/unit/test_run_usage_export.py`.
