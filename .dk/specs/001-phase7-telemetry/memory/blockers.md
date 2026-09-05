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