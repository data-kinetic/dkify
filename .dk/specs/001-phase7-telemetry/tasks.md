# Task Breakdown — phase7-telemetry

**Branch**: `feature/001-phase7-telemetry`
**Spec**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md) · **Data model**: [data-model.md](data-model.md)
**Milestones**: M0 (goose ride-along) · M1 (scaffold repairs) · M2 (pure core) · M3 (exporter) · M4 (consent+doctor) · M5 (harness events, probe-gated)

## Task Format

- `[ID]` — sequential, zero-padded (commit messages and the run ledger match on it)
- `[P]` — parallelizable (different files, no dependencies)
- `[needs:T00X]` — declared ordering signal read by `dkify graph`; same-file edits are scheduled through it
- `[USn]` — user story label

> **Ordering note (one deliberate refinement of the plan's milestone listing):** the
> plan's milestones read M3 before M4, but its own gates require the reverse for the
> export path — M3's exit gate asserts SC-009 and the flush must filter sinks by the
> three-key gate, both of which need `consent.py` (M4's first module). So consent
> (Phase 4) precedes the exporter (Phase 5); everything else follows the plan verbatim.

## Phase 1 — Setup (M0: goose result-channel ride-along — US-9 foundation)

*The #27 fix is already in the working tree; land it first so every later
`result_channel` test runs against a world where goose runs can write `dk.result.v1`.*

- [x] T001 [needs:] Verify the baseline: full suite green (1376 passed / 11 skipped / 1 known environment-only failure) and the working tree contains the uncommitted goose fix — `pyproject.toml`, `tests/` — *done 2026-09-03*
- [x] T002 [needs:T001] [US9] Commit the goose #27 ride-along (`REPORTING_BLOCK`, `RESULT_PATH_PARAM` + regression test) as the first change, with the Dkify author identity and trailer; commit **only** the #27 change, not the untracked scaffold output — `src/dkify/agents/goose.py`, `tests/test_goose.py`, `.dk/memory/attribution.md` — *done 2026-09-03: landed on main as f348aae*

## Phase 2 — Foundational (M2: pure projection core, network-free — US-4/5/8)

*The whitelist projection everything downstream consumes. Pure functions, zero network,
zero new runtime deps. Blocks Phases 4–6.*

- [x] T003 [P] Create the `telemetry` package skeleton — `src/dkify/telemetry/__init__.py` — *done 2026-09-05: package skeleton, gates green*
- [x] T004 [needs:T003] [US4][US9] Implement `scrub_run()` — the **total whitelist** projection per `contracts/dk.run.v1-telemetry.md`; `files_touched` → `[]`, gate tails → `""`, `worktree`/`session_token`/`error` → `null`, `result` rebuilt `{ok, outcome}`; all four `result_channel` values project cleanly (FR-006, SC-010); test built from a **real** record containing a client path + credential-shaped string (SC-004) — `src/dkify/telemetry/project.py`, `tests/test_telemetry_projection.py` — *done 2026-09-05: scrub_run + real-record test, gates green*
- [x] T005 [P] [needs:T003] [US4] Implement `remote_hash(url)` — sha256 of the git remote; pure, git-read only; the raw URL never appears in a payload (only in the outbox meta sidecar) — `src/dkify/telemetry/remote.py` (cases in `tests/test_telemetry_projection.py`) — *done 2026-09-05: remote_hash, gates green*
- [x] T006 [P] [needs:T003] Implement hand-rolled `validate_payload()` — required keys, no key outside the projected surface, type checks; no runtime `jsonschema` import; dual validation test proves `validate_payload == jsonschema(dk.run.v1.json)` on real records (SC-008) — `src/dkify/telemetry/validate.py`, `tests/test_telemetry_schema.py`, `schemas/dk.run.v1.json` — *done 2026-09-05: validate_payload — work recovered inside T009 (B001), dual-validation test green*
- [x] T007 [P] [needs:T003] [US8] Implement `spans_from_run()` — root `dk.run` span + one `dk.gate` span per `Run.gates` entry, **never** from transcript events (FR-007); fixture test: run_start-only transcript still yields gate spans (SC-005); no `tool_call`/`gate_end` vocabulary — `src/dkify/telemetry/spans.py`, `tests/test_telemetry_spans.py` — *done 2026-09-05: spans_from_run, gates green*
- [x] T008 [P] [US8] Fix `docs/telemetry.md`: correct the event→span mapping table to the core ledger's actual vocabulary (`run_start | run_end | exception | timeout`; remove `tool_call`/`gate_end` claims — SC-013) and make the status table honest — `docs/telemetry.md` — *done 2026-09-05: docs/telemetry.md mapping + status table*
- [x] T009 [needs:T004,T006] [US5] Implement `telemetry preview <run_id>` — renders the exact outbound payload **offline, pre-enable**, via scrub + validate; register `telemetry_app` in the root app (existing one-line pattern); offline asserted by monkeypatched network calls (SC-006) — `src/dkify/telemetry/cli.py`, `src/dkify/cli.py`, `tests/test_telemetry_cli.py` — *done 2026-09-05: telemetry preview + telemetry_app; included T006 recovery (B001)*

## Phase 3 — User Story: Scaffold Repairs (M1: upgrade/init/doctor — US-1/2/3, P1)

*Independent of Phase 2 (zero shared files) — parallel wave with it. Unblocks real repos today.*

- [x] T010 [P] [US1] `upgrade --adopt` on a `.dk/` with no `config.yaml`: seed a **minimal** config (`name`, `ai: [default]`, `version`) + manifest and continue, writing nothing else; **or** exit non-zero with a diagnosis naming the files `.dk/` actually contains and the next command; never route this state to `init --force` (FR-001, SC-001); rocksteady-shaped fixture (docs-only `.dk/`, root `CLAUDE.md`, no root `AGENTS.md`) — `src/dkify/scaffold/upgrade.py`, `tests/test_upgrade.py` — *done 2026-09-05: upgrade --adopt seed-or-diagnose, worker 3b6b836*
- [x] T011 [P] [US2] `init --force` over a foreign `.dk/`: before any write, list every non-scaffold file, back them up under `.dk/.upgrade-backup/NNN/` (existing `--force` contract/numbering), and print what will be overwritten; no non-scaffold file is replaced before its backup exists (FR-002, SC-002) — `src/dkify/scaffold/init.py`, `tests/test_init.py` — *done 2026-09-05: init --force backup-before-write, worker ee49844*
- [x] T012 [P] [US3] Doctor adopt guidance: never suggest `upgrade --adopt` when the manifest is absent **unless** `config.yaml` is present; distinguish "pre-manifest dkify project" from "`.dk/` is not a dkify project" (FR-003, SC-003) — `src/dkify/doctor.py`, `tests/test_doctor.py` — *done 2026-09-05: doctor adopt guidance branches on config.yaml, worker d7d5746*
- [x] T013 [P] [US1] Restore-doc honesty: replace the documented `git checkout AGENTS.md CLAUDE.md` restore with the marker-aware `dkify context refresh` path; whatever restore remains operates only on files that exist and never fails the sequence when one is absent (FR-004) — `docs/migrating.md`, `README.md`, `src/dkify/scaffold/refresh.py`, `tests/test_context_refresh.py` — *done 2026-09-05: restore-doc honesty + marker-aware refresh, worker 43cf871*
- [x] T014 [needs:T010] Add `_ensure_telemetry_block` backfill in `upgrade.py` — merge-not-clobber, same rule as `mesh:`/`plane:`/`distributor:`; writes the documented default block (`enabled: false`, `org_id: null`, `otlp:`/`events:` with `enabled: false`) — `src/dkify/scaffold/upgrade.py`, `tests/test_upgrade.py` — *done 2026-09-05: _ensure_telemetry_block backfill, worker 1671a78*

## Phase 4 — User Story: Consent Gate, Enable, Doctor Finding (M4 — US-7, P1)

*Consent lands **before** the exporter (refinement above) because the flush filters
sinks by the three-key gate and SC-009's kill switch lives here. Needs Phase 2 only.*

- [x] T015 [P] [needs:T003] [US7] Implement `consent.py` — three-key gate (`telemetry.enabled` + `telemetry.org_id` + per-sink `enabled`), config-block defaults via `dkify.config.read_config`, and the `DK_TELEMETRY=0` hard kill switch that always wins (FR-011/012); test: kill switch produces zero side effects end-to-end (SC-009) — `src/dkify/telemetry/consent.py`, `tests/test_telemetry_consent.py`, `src/dkify/config.py` — *done 2026-09-06: consent.py three-key gate + DK_TELEMETRY=0, worker 8cd8139*
- [x] T016 [needs:T009,T015] [US7] Implement `telemetry enable` — refuses when `org_id` is unset (FR-011); renders the exact payload from a real local run (from `.dk/runs/`) and requires typed confirmation; writes the three keys; exercised end-to-end in a fixture project without network — `src/dkify/telemetry/cli.py`, `tests/test_telemetry_cli.py` — *done 2026-09-06: telemetry enable (recovered as 42205c8, B002)*
- [x] T017 [needs:T012,T015,T005] [US7] Doctor finding **DK045** beside DK027: telemetry state; states plainly why `telemetry.otlp.enabled` is `false` while dk-alchemy#1597 is open (FR-013); **warn**-level (not refuse) when enabled for a repo whose git remote is outside the known orgs (US-7 open question — resolved: warn, per plan Phase 0) — `src/dkify/doctor.py`, `tests/test_doctor.py` — *done 2026-09-06: doctor DK045 beside DK027, worker 6ba812f*
- [x] T018 [P] [needs:T015] [US7] Credentials: `auth.py` gains a reader for the second key namespace — the OTLP basic-auth pair in `~/.dk/credentials.json` (mode stays 0600, never under `.dk/`; FR-015) — `src/dkify/auth.py`, case in `tests/test_telemetry_consent.py` — *done 2026-09-06: auth second key namespace OTLP basic-auth, worker 80efd24*

## Phase 5 — User Story: Exporter, Outbox, Journal, Audit (M3 — US-6/10, P1)

*The durable, non-blocking export path. Egress is always in the detached flush, never
on the command's critical path. Needs Phases 2 + 4.*

- [x] T019 [needs:T003] [US6] Implement `outbox.py` — `OutboxItem` + `<run_id>.meta.json` sidecar (`remote_hash`, endpoint, kind), backoff schedule `1m → 5m → 30m → 2h → 12h`, **eight attempts total**, dead-letter under `outbox/dead/` with one log line (FR-009); transport-agnostic storage only — `src/dkify/telemetry/outbox.py`, `tests/test_telemetry_exporter.py` — *done 2026-09-06: outbox + meta sidecar + backoff 8 attempts, worker 9536aef*
- [x] T020 [needs:T019,T004,T006,T015] [US6] Implement `export_run()` — scrub → validate → write outbox → spawn `dkify telemetry flush --quiet` **detached** (`start_new_session=True`, stdio devnulled); `DK_TELEMETRY=0` short-circuits before any write (SC-009); hung-endpoint test asserts the command costs no more than the spawn (SC-007); wire the hook where every run record is finalized — `src/dkify/telemetry/exporter.py`, `src/dkify/ledger/store.py`, `tests/test_telemetry_exporter.py` — *done 2026-09-06: export_run scrub→validate→outbox→detached flush, worker 2659ffe*
- [x] T021 [needs:T020,T007,T018] [US6] Implement `flush.py` — per due item: re-validate (nothing unvalidated egresses, SC-008) → derive spans via `spans_from_run` → POST / sink → 2xx: journal + delete; failure: backoff; exhausted: `outbox/dead/` + one log line; 4xx validation error dead-letters immediately; honors the current consent gate — `src/dkify/telemetry/flush.py`, `tests/test_telemetry_exporter.py` — *done 2026-09-06: flush re-validate→spans→POST→journal+backoff, worker f36c01a*
- [x] T022 [needs:T020,T004,T019] [US10] Implement `journal.py` — `sent.jsonl` **append-only** append (`[IMMUT]`; fields per `data-model.md`: ts, kind, run_id, `payload_sha256`, bytes, endpoint, http_status) and the deterministic audit re-render against the recorded sha — `src/dkify/telemetry/journal.py`, audit cases in `tests/test_telemetry_cli.py` — *done 2026-09-06: sent.jsonl append-only + sha256 audit re-render, worker db6390c*
- [x] T023 [needs:T021,T022] [US10] CLI wiring: `telemetry flush --quiet`, `telemetry status`, `telemetry audit <run_id>` (reproduces exactly what `sent.jsonl` recorded — SC-011) — `src/dkify/telemetry/cli.py`, `tests/test_telemetry_cli.py` — *done 2026-09-06: flush/status/audit CLI wiring, worker bb5a52a*
- [x] T024 [P] [US6] Ignore the local artifacts: add `.dk/telemetry/` to `GITIGNORE_ENTRIES` and the committed root `.gitignore` so outbox + journal can never be staged (migration note in `data-model.md`) — `src/dkify/scaffold/init.py`, `.gitignore`, `tests/test_gitignore.py` — *done 2026-09-06: .dk/telemetry/ gitignored (GITIGNORE_ENTRIES + root), worker 9192350*

## Phase 6 — User Story: Harness Events, Probe-Gated (M5 — FR-017/SC-012)

*Ships dead-code-behind-gate. Merges only when a live probe shows
`POST /orgs/:orgId/harness/runs` returns 401, never 404. Nothing is built against a
sink that is not there.*

- [x] T025 [needs:T021] [US6] Implement `events.py` — harness delivery behind `probe_harness_runs()` returning not-ready (404); `Idempotency-Key: run_id` (409 counts as delivered); SC-012 asserted with a stubbed probe: no harness events on 404, emit on 401; wire the gate into the flush path so the exporter continues on the outbox/OTLP path until the probe flips — `src/dkify/telemetry/events.py`, `src/dkify/telemetry/flush.py`, `tests/test_telemetry_events.py` — *done 2026-09-06: events.py probe-gated harness delivery, worker 6bb2a7e*

## Phase 7 — Polish & Cross-Cutting

*Documentation, decisions, and the final prove-it gate.*

- [x] T026 [needs:T025] Verify the whole feature: full suite green; invoke preview/status/enable/audit against a real ledger run in a fixture project; confirm no new runtime dependencies and the wheel ships `telemetry/` (hatchling auto-include) — `pyproject.toml`, `tests/` — *done 2026-09-06: whole-feature verify — suite green, wheel ships telemetry/, worker 6ffcc8f*
- [x] T027 [needs:T009,T023] Commands doc: add `dkify telemetry enable|preview|audit|flush|status` to the command reference and cross-link `docs/telemetry.md` / quickstart usage — `docs/commands.md`, `README.md`, `docs/telemetry.md` — *done 2026-09-06: commands doc + cross-links, worker e29a39e*
- [x] T028 [needs:] Close the two `[NEEDS CLARIFICATION]` items in the spec (spans: shallow accepted per A-3; doctor: warn per plan Phase 0) and record both decisions with the open-question note for flipping to refuse — `spec.md`, `.dk/memory/decisions.md` — *done 2026-09-06: spec NEEDS CLARIFICATION closed; decisions recorded, worker ad15c50*

---

## Dependencies & Execution Order

```
T001 → T002 (M0 commit)
        │
        ├── Phase 2 (M2, pure core) ── T003 → {T004,T005,T006,T007,T008 ∥} → T009
        │                                              │
        ├── Phase 3 (M1, scaffold) ── {T010,T011,T012,T013 ∥} → T014   (parallel wave with Phase 2)
        │                                              │
        └── Phase 4 (M4, consent) ── T015 → {T016, T018}, T017
                                             │
        Phase 5 (M3, exporter) ── T019 → T020 → T021 → {T022,T023}, T024
                                             │
        Phase 6 (M5, events) ──── T025
                                             │
        Phase 7 (polish) ───────── T026 ─ T027, T028

Critical path: T001 → T002 → T003 → T004/T006 → T009 → T015 → T016 → T020 → T021 → T025 → T026
(Core-readers may substitute T004 for T006 on the path; both feed T009.)

Parallel opportunities:
  - Wave A: Phase 2 and Phase 3 run concurrently (zero shared files) — T003→T004..T009 ∥ T010..T014
  - Wave B (within Phase 2): T005, T006, T007, T008 run concurrently after T003
  - Wave C (within Phase 4/5): T016 ∥ T018 after T015; T022 ∥ T023 after T021; T024 anytime in Phase 5
  - M0 (T001–T002) is a prerequisite only for T004's SC-010 matrix; it can land first on its own
```

## Implementation Strategy

- **Execution order**: M0 → (M2 ∥ M1) → M4 → M3 → M5 → polish. The first three streams
  (M0/M1/M2) are independent and unblock the P1 stories; consent (M4) precedes the
  exporter (M3) because the flush needs the three-key gate and SC-009's kill switch —
  the plan's own M3 exit gate asserts them.
- **Parallelizable phases**: Phase 2 (M2) and Phase 3 (M1) share no files — run as one
  `/dk.swarm` wave. Within Phase 2, four pure modules (remote/validate/spans + the doc
  fix) fan out after the package skeleton.
- **Schema consolidation**: `validate.py` + `tests/test_telemetry_schema.py` are the
  schema tasks — they can be pulled forward with Phase 2 for `/dk.swarm`; no database
  migration exists (feature is new, `.dk/telemetry/` is fresh).
- **Complexity per phase**: Setup (T001–T002) trivial; Foundational (T003–T009) low
  (pure functions, well-contracted); Scaffold repairs (T010–T014) medium (existing
  flows, careful edge cases); Consent (T015–T018) low; Exporter (T019–T024) medium-high
  (detached process, backoff, journal — the riskiest sequencing); Events (T025) low
  (dead code behind a gate); Polish (T026–T028) low.
- **Verification discipline**: every phase ends at its exit gate (`plan.md`
  Milestones); tests validate **real constructor output** (`Run(...).to_dict()`), never
  hand-written fixtures; all network seams monkeypatched at the transport layer.
- **Attribution**: every commit uses the Dkify identity + trailer
  (`.dk/memory/attribution.md`).