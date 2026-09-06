# Blockers & Workarounds

<!-- Append blockers encountered during implementation -->

## External blockers (from plan §1–§4, verified 2026-09-03)

- **dk-alchemy#1597 (OTLP tenancy partition)** — still OPEN, no work started.
  Gates `telemetry.otlp.enabled` (FR-013) and closing dkify#13. Does NOT gate the pure
  projection/exporter work (US-4…US-8).
- **Carbon `HarnessRun` route** — live `POST /orgs/:orgId/harness/runs` returns **404**
  (both 2026-09-02 and 2026-09-03 probes). A separate carbon plan exists but nothing has
  been executed. Gates FR-017 (`events.py` merge). Workaround: ship the projection,
  exporter, CLI preview/audit, consent/doctor first; keep `events.py` behind the 401-not-404 probe.
- **No live credentials on this machine** — `~/.dk/credentials.json` absent, no
  `DK_API_TOKEN`. Blocks end-to-end verification gates (auth round-trip, live harness
  probe as authenticated, post-#1597 Grafana acceptance). Workaround: all dkify-side
  verification is offline/fixture-based; live gates recorded as env prerequisites in the checklist.

## Risks to watch

- **dkify#27 (goose result channel)** — a goose run that never wrote `dk.result.v1`
  must still project cleanly (US-9 / FR-006); do not treat `result_channel: none` as a
  skip or a failure in the projection. Fix is **already implemented in the working tree**
  (`goose.py` REPORTING_BLOCK + `dk_result_path`, regression test in `test_goose.py`) —
  commit as plan M0.
- **Span-mapping doc drift** — `docs/telemetry.md` was written against the vendored
  distributor vocabulary; the core ledger emits only
  `run_start | run_end | exception | timeout`. Fix the doc in the same change as the
  projection (US-8 / SC-013).

## B001 — T006 ledgered "done" but `validate.py` never landed (2026-09-05)
**Workaround**: T006's implement run (2026-09-05T16-21-04Z-dk.implement-c2d37dfd9fb7)
recorded `outcome: done` with zero artifacts — no `files_touched`, no commit, no
result.json; `src/dkify/telemetry/validate.py` and `tests/test_telemetry_schema.py`
existed in NO branch or commit at T009's dispatch, so T009's declared dependency
`[needs:T004,T006]` was unmet on the "scrub + validate" path. Recovered inside T009's
run: `validate_payload()` implemented per the pinned contract
(`contracts/dk.run.v1-telemetry.md` §Validation rules — `-> list[str]`, closed
projected surface, type checks, `files_touched == []`, gate tails == `""`) and the
dual-validation proof written as `tests/test_telemetry_schema.py`
(`test_validate_payload_matches_jsonschema` is the `[ZVAL]` tag test). The ledger
will therefore show T006's files arriving in T009's diff — that is this recovery,
not scope creep.
**Status**: Active
**Affects**: T009 (resolved by recovery), T015, T016, T019, T020 (all consume
`validate_payload` and now find it present)
## B002 — T016 swarm worker recorded "done" with commit_sha null (2026-09-06)
**Workaround**: The T016 worker's run (2026-09-06T12-16-38Z-dk.implement-c2d37d6558f7)
recorded `outcome: done` and `result_channel: file` with **`commit_sha: null`** — no
commit, no merge, and the wave table showed ✓. The `telemetry enable` work survived only
as uncommitted changes in the orchestrator's working tree. Recovery: committed as
`42205c8` (`T016: swarm worker (recovery)`) with tests green (91 passed across
consent/cli/doctor), and the run record updated to point at the recovery commit.
This is the same failure class as B001 (a no-op worker treated as merged).
**Status**: Active (root cause in swarm worker commit/merge path — see lessons.md)
**Affects**: T016 (recovered), future swarm runs until the root cause is fixed
