# Feature 001-phase7-telemetry — Stage Status (as of 2026-09-05)

**Branch**: feature/001-phase7-telemetry
**Feature dir**: .dk/specs/001-phase7-telemetry/
**Pipeline state**: done
**Current stage pointer**: done (all stages closed)
**Last updated by**: /dk.stage close 2026-09-06T18:00Z (Stage 5 closed: PR #36 merged 16bfd48 — feature complete)

## Dashboard

Stage 1 ✅  Stage 2 ✅  Stage 3 ✅  Stage 4 ✅  Stage 5 ✅

Legend: ✅ closed · ⏳ in progress or next up · ⏸ deferred · ⛔ blocked

---

## Stage 1 — Pure projection core + #27 ride-along ✅

**Entry gate**: feature branch created and tasks.md generated (M0 already landed on `main` as f348aae, 2026-09-03)
**Exit gate type**: code-only-safe
**Exit gate**: code compiles + unit tests pass + fallback-safe (telemetry disabled by default) + PR merged
**Task range**: T001-T009
**Delegated via**: /dk.swarm (Wave B: T004-T008 fan out after T003)
**PR**: #29 merged → `main` as e08fa99 (2026-09-05)

- ✅ T001 — Verify the baseline: full suite green (1376 passed / 11 skipped / 1 known environment-only failure) and working tree contains the goose fix — *done 2026-09-03: baseline per plan.md §Verified Baseline; goose/agent-runtime suites re-verified 63 passed (same 1 env-only failure)*
- ✅ T002 — Commit the goose #27 ride-along (REPORTING_BLOCK, RESULT_PATH_PARAM + regression test) with Dkify identity; commit only the #27 change — *done 2026-09-03: landed on `main` as f348aae, pushed; `src/dkify/agents/goose.py`, `tests/test_goose.py` only*
- ✅ T003 — Create the `telemetry` package skeleton — `src/dkify/telemetry/__init__.py` — *done 2026-09-05: worker 5490657, gates green (1431 passed / 11 skipped in full-suite verification)*
- ✅ T004 — Implement `scrub_run()` — the **total whitelist** projection; all four `result_channel` values project cleanly; test from a real record with client path + credential-shaped string — `project.py` — *done 2026-09-05: worker ece4064*
- ✅ T005 — Implement `remote_hash(url)` — sha256 of the git remote; raw URL never in payload — `remote.py` — *done 2026-09-05: worker 003d054*
- ✅ T006 — Implement hand-rolled `validate_payload()` — no runtime `jsonschema`; dual-validation test vs `dk.run.v1.json` — `validate.py` — *done 2026-09-05: work recovered inside T009 (B001); see caveat below*
- ✅ T007 — Implement `spans_from_run()` — root `dk.run` + one `dk.gate` per `Run.gates`, never from transcript events — `spans.py` — *done 2026-09-05: worker f1535c2*
- ✅ T008 — Fix `docs/telemetry.md` event→span mapping table to core-ledger vocabulary; make status table honest — `docs/telemetry.md` — *done 2026-09-05: worker 0a75e31*
- ✅ T009 — Implement `telemetry preview <run_id>` — exact outbound payload offline, pre-enable; register `telemetry_app` — `cli.py` — *done 2026-09-05: worker 71f6ac2, included T006 recovery (B001)*

> **Stage 1 caveat (B001)**: T006's swarm worker (run 2026-09-05T16-21-04Z) was recorded `done` with zero artifacts — no commit, no files. The `validate_payload()` work T006 owns was recovered inside T009's worker (commit 71f6ac2), which found its `[needs:T004,T006]` unmet. All Stage 1 code is present and the full suite passes (1431 passed / 11 skipped, verified 2026-09-05); the ledger attribution for `validate.py`/`test_telemetry_schema.py` lands in T009 rather than T006.

**Deferred from Stage 1** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 2 — Scaffold repairs (dkify#26) ✅

**Entry gate**: Stage 1 merged + post-merge validation passed *(independent parallel wave with Stage 1 — zero shared files; can be PR'd alongside)*
**Exit gate type**: code-only-safe
**Exit gate**: code compiles + unit tests pass + fallback-safe (adopt/doctor guidance never destructive) + PR merged
**Task range**: T010-T014
**Delegated via**: /dk.swarm (T010-T013 parallel; T014 needs T010)
**PR**: #30 merged → `main` as b54fd10 (2026-09-05)

- ✅ T010 — `upgrade --adopt` on a `.dk/` with no `config.yaml`: seed minimal config + manifest, or exit non-zero with a diagnosis; never route to `init --force` — `upgrade.py` — *done 2026-09-05: worker 3b6b836*
- ✅ T011 — `init --force` over a foreign `.dk/`: list + back up non-scaffold files under `.dk/.upgrade-backup/NNN/` before any write — `init.py` — *done 2026-09-05: worker ee49844*
- ✅ T012 — Doctor adopt guidance: never suggest `--adopt` without `config.yaml`; distinguish "pre-manifest dkify project" from "not a dkify project" — `doctor.py` — *done 2026-09-05: worker d7d5746*
- ✅ T013 — Restore-doc honesty: replace `git checkout AGENTS.md CLAUDE.md` with marker-aware `dkify context refresh`; non-fatal per missing file — `docs/migrating.md`, `README.md`, `refresh.py` — *done 2026-09-05: worker 43cf871*
- ✅ T014 — Add `_ensure_telemetry_block` backfill in `upgrade.py` — merge-not-clobber, same rule as `mesh:`/`plane:`/`distributor:` — `upgrade.py` — *done 2026-09-05: worker 1671a78*

**Deferred from Stage 2** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 3 — Consent gate + credentials ✅

**Entry gate**: Stage 2 merged + post-merge validation passed
**Exit gate type**: code-only-safe
**Exit gate**: code compiles + unit tests pass + fallback-safe (telemetry enabled: false by default; nothing egresses until three keys + kill switch permit) + PR merged
**Task range**: T015-T018
**Delegated via**: /dk.implement (sequential chain T015 → T016/T017/T018)
**PR**: #34 merged → `main` as e4a8c82 (2026-09-06)

- ✅ T015 — Implement `consent.py` — three-key gate (`telemetry.enabled` + `telemetry.org_id` + per-sink `enabled`), config defaults, `DK_TELEMETRY=0` hard kill switch — `consent.py`, `config.py`
- ✅ T016 — Implement `telemetry enable` — refuses when `org_id` unset; renders exact payload from a real local run; typed confirmation; writes the three keys — `cli.py`
- ✅ T017 — Doctor finding **DK045** beside DK027 — telemetry state; why `telemetry.otlp.enabled` is `false` while dk-alchemy#1597 open; **warn** (not refuse) for out-of-org remote — `doctor.py`
- ✅ T018 — Credentials: `auth.py` gains the second key namespace — OTLP basic-auth pair in `~/.dk/credentials.json` (0600, never under `.dk/`) — `auth.py`

**Deferred from Stage 3** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 4 — Exporter, outbox, journal, audit ✅

**Entry gate**: Stage 3 merged + post-merge validation passed *(consent MUST precede the exporter: the flush filters sinks by the three-key gate and SC-009's kill switch lives in consent — tasks.md ordering refinement, reflected in the critical path)*
**Exit gate type**: code-only-safe
**Exit gate**: code compiles + unit tests pass + fallback-safe (egress dormant — exports only run when consent enables a sink; OTLP stays off until #1597) + PR merged
**Task range**: T019-T024
**Delegated via**: /dk.implement (sequential chain T019 → T020 → T021 → T022/T023; T024 rides along)
**PR**: #35 merged → `main` as 2e505fa (2026-09-06)

- ✅ T019 — Implement `outbox.py` — `OutboxItem` + `<run_id>.meta.json` sidecar; backoff `1m → 5m → 30m → 2h → 12h`, eight attempts, dead-letter with one log line — `outbox.py`
- ✅ T020 — Implement `export_run()` — scrub → validate → outbox → detached `dkify telemetry flush --quiet`; `DK_TELEMETRY=0` short-circuits; hung-endpoint ≤ one spawn; wire where run records finalize — `exporter.py`, `ledger/store.py`
- ✅ T021 — Implement `flush.py` — re-validate → derive spans via `spans_from_run` → POST → journal; backoff; 4xx dead-letters immediately; honours current consent gate — `flush.py`
- ✅ T022 — Implement `journal.py` — `sent.jsonl` append-only + `payload_sha256`; deterministic audit re-render — `journal.py`
- ✅ T023 — CLI wiring: `telemetry flush --quiet`, `telemetry status`, `telemetry audit <run_id>` — `cli.py`
- ✅ T024 — Ignore the local artifacts: `.dk/telemetry/` → `GITIGNORE_ENTRIES` + root `.gitignore` — `init.py`, `.gitignore`

**Deferred from Stage 4** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 5 — Harness events (probe-gated) + polish ✅

**Entry gate**: Stage 4 merged + post-merge validation passed
**Exit gate type**: code-only-safe
**Exit gate**: code compiles + unit tests pass + fallback-safe (harness delivery is dead code while `POST /orgs/:orgId/harness/runs` returns 404; final runtime-green acceptance — trace in Grafana under the right tenant — is post-#1597 and tracked in the plan, outside stage flow) + PR merged
**Task range**: T025-T028
**Delegated via**: /dk.implement (sequential T025 → T026, then T027/T028)
**PR**: #36 merged → `main` as 16bfd48 (2026-09-06)

- ✅ T025 — Implement `events.py` — harness delivery behind `probe_harness_runs()` (404 → inert); `Idempotency-Key: run_id`; wire gate into flush path — `events.py`, `flush.py`
- ✅ T026 — Verify the whole feature — full suite green; preview/status/enable/audit against a real ledger run in a fixture project; no new runtime deps; wheel ships `telemetry/` — `pyproject.toml`, `tests/`
- ✅ T027 — Commands doc: add `dkify telemetry enable|preview|audit|flush|status` + cross-link `docs/telemetry.md` / quickstart — `docs/commands.md`, `README.md`, `docs/telemetry.md`
- ✅ T028 — Close the two `[NEEDS CLARIFICATION]` spec items (spans: shallow accepted per A-3; doctor: warn per plan Phase 0) and record both decisions with the open-question note — `spec.md`, `.dk/memory/decisions.md`

**Deferred from Stage 5** (with explicit reason + natural reschedule):
- (none yet)

---

## Cumulative production state

| Change | Where | Reversal |
|---|---|---|
| no runtime state changed | — | — |
| no runtime state changed (scaffold-only: telemetry config backfill lands disabled) | — | — |
| no runtime state changed (consent keys written only on explicit `telemetry enable`; OTLP remains disabled until dk-alchemy#1597) | — | — |
| no runtime state changed (outbox/journal written only after consent enables a sink; `.dk/telemetry/` gitignored) | — | — |
| no runtime state changed (harness events dead code while POST /orgs/:orgId/harness/runs returns 404; OTLP off until dk-alchemy#1597 — tracked post-stage) | — | — |

---

## New decisions by stage

- **Stage 1** — D011 (track operating `.dk/` state; stop blanket-ignoring it), D012 (T006 no-op worker recovered inside T009 — B001)
- **Stage 2** — none (scaffold repairs; implementations specified by plan)
- **Stage 3** — none new (consent design specified by plan; B002 recorded as blocker/lesson)
- **Stage 4** — none new (exporter/outbox per plan; exit gate met with OTLP dormant)
- **Stage 5** — D013 (spans shallow per A-3) + D014 (doctor warn per plan Phase 0), recorded by T028

---

## Recommended pre-merge actions

(Populated during execution. These are human-in-the-loop gates before
the user un-drafts the PR for the current stage — NOT the stage exit
gate itself.)

1. (none yet)

---

## Next action

Feature complete — all five stages closed, all 28 tasks ✅. Post-stage (tracked in plan): flip on OTLP after dk-alchemy#1597; harness delivery active after the runs route returns non-404; live Grafana acceptance. `dkify doctor` reports telemetry state.