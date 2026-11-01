# Implementation plan: `agy` is a first-class agent name

**Feature**: `851-agy-agent-identity`   **Spec**: `spec.md`   **Date**: 2026-11-01

## Summary

PR #903 taught config, render and the CLI flag the name `agy`. This feature finishes the identity in the two places that keep their own agent list: `doctor.AGENT_BINARIES` gains `"agy": "agy"`, and `feedback.AGENTS` gains `agy` (before `unknown`, which stays last because `agent_counts` treats `AGENTS[:-1]` as the named agents). `feedback.incident_v2` exports through a frozen four-name view (`V2_AGENTS` plus `unknown`), so the pinned `dk.incident.v2` schema, contract and vectors do not move.

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12, stdlib only |
| Dependencies | none new |
| Storage | the incident store's `agent_counts` gains an `agy` key on the next observation; a record without it reads 0 |
| Testing | `python -m pytest tests -q -k "feedback or doctor or render"` |
| Constraints | `tests/unit/test_contracts.py` pins `schemas/dk.incident.v2.json` and its contract; core line budget (`CORE_LINES`) unchanged in practice (+2 lines) |

## Principles check

- **Plan before code**: this plan; one change.
- **Verify before done**: red-first: the two new tests failed before the change (an empty `doctor.agent-missing` list; `agent_counts` without `agy`), and pass after.
- **Protect consumer contracts**: `dk.incident.v2` is unchanged byte for byte; `agy` counts are exported as `unknown`.
- **Capability ledger**: `capabilities.toml` gains `[agy-agent-identity]`.

## Project structure

```
src/dkify/doctor.py      AGENT_BINARIES: "agy": "agy"
src/dkify/feedback.py    AGENTS gains "agy"; V2_AGENTS; incident_v2 folds agents outside the v2 names into unknown
tests/unit/test_upgrade_doctor.py  test_agy_is_a_known_agent_binary_and_a_missing_one_is_named
tests/unit/test_feedback.py        agy counted and exported in the frozen v2 shape; the two existing count assertions gain agy: 0
capabilities.toml        [agy-agent-identity]
.dk/memory/decisions.md  D-20261101-agy-agent-identity
.dk/changelog/feat-agy-antigravity.md
```

## Design

- `feedback.agent_counts` walks `AGENTS[:-1]`, so adding `agy` to `AGENTS` gives every record an `agy` count and leaves the remainder as `unknown`.
- `incident_v2` builds `{claude, codex, omp}` from those counts and sets `unknown` to `sum(all) - sum(v2 named)`, so the sum still equals `count` and `additionalProperties: false` holds.
- Doctor's `doctor.agent-missing` check already reads `AGENT_BINARIES`; a missing entry made it skip silently (`binary is None`).
- Not changed: `taskrun.detect_agent` (no Antigravity environment marker is known), hooks wiring (payload differs), PR #903's rendering code and tests.

## Testing strategy

| Test | Proves |
|---|---|
| `test_agy_is_a_known_agent_binary_and_a_missing_one_is_named` | FR-001, FR-002 |
| `test_agy_incidents_are_counted_as_agy_and_exported_in_the_frozen_v2_shape` | FR-001, FR-003, FR-004 |
| `test_the_incident_vectors_are_what_the_producer_builds`, the PINNED hashes (existing) | FR-004 |
| `tests/unit/test_agy_render.py` (from #903, untouched) | FR-005 |
