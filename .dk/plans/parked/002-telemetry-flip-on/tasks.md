> **PARKED 2026-09-22 — see the banner at the top of [`spec.md`](spec.md).** Historical;
> these tasks are not live work, and the code they describe is not on `main`.

# Task Breakdown — telemetry-flip-on (dkify#42)

**Branch**: `feature/002-telemetry-flip-on`
**Spec**: [spec.md](spec.md)
**Plan**: [plan.md](plan.md) — milestones M0..M4 are the sequencing authority below
**Gate-state source of truth**: `docs/telemetry-rollout-coordination.md`

Task markers: `[US1..US5]` label the user story a task serves (US-5 — *nothing egresses
until its gate is proven* — is embedded across M0/M1/M2/M3). Phase 5 (M3) is **gated on
G2** (dk-alchemy#1705 acceptance → decision D013) and Phase 6 (M4) on M3 + SC-001/SC-003
evidence — the `[needs:]` rows encode the plan's merge rule (FR-011).

## Phase 1 — Setup

*Baseline verification. Run first; everything else assumes these facts hold.*

- [x] T001 [P] Verify the flip baseline: telemetry suite green (`.dk/.venv` pytest
      `tests/test_telemetry_*.py`, expect 153 passed); G1 re-probed 404 (bogus bearer +
      `{}` → `POST /orgs/:orgId/harness/runs`), G2 no partition, G3 no credentials —
      per `docs/telemetry-rollout-coordination.md`; confirm `.gitignore:29`
      `.dk/telemetry/` already covers the new `probes.jsonl` (no ignore change needed).
      — `docs/telemetry-rollout-coordination.md`, `.gitignore`

## Phase 2 — Foundational (M0): Probe journal + gate readout

*Blocking prerequisite for every later phase. Makes deferral observable (FR-001/US-5)
and gives `status`/doctor a gate readout.* **Exit gate**: telemetry suite green; `status`
shows a real probe record after a flush against the live 404 route; a handwritten bad
line fails validation.

- [x] T002 [US1] [US5] Create `probes.py` — the append-only `dk.probe.v1` journal:
      `record()` (append-with-flush, atomic-rename — mirror `journal.py`), `recent(n)`,
      `last_status()`, `validate_record()` hand-rolled checker (fixed `schema`, `status`
      int in 0..599, `ready == status not in (404, 0)`, ISO-8601 UTC `ts`, no
      authorization/token/password keys, non-negative counts); no delete/rewrite API.
      — `src/dkify/telemetry/probes.py`
- [x] T003 [needs:T002] [US1] [US5] Extend `events.py` — `probe_harness_runs` /
      `harness_ready` accept a recorder seam; every probe appends a `dk.probe.v1`
      record (status, ready, endpoint, org_id); gate logic stays fail-closed on 404/0.
      — `src/dkify/telemetry/events.py`
- [x] T004 [needs:T003] [US1] [US5] Extend `flush.py` — the harness-events pass records
      its probe with the pass scope and the delivered/deferred counts of that pass (FR-001:
      "the probe result is recorded with the run that consumed it"). — `src/dkify/telemetry/flush.py`
- [x] T005 [P] [needs:T002] [US1] [US5] New `tests/test_telemetry_probes.py` —
      `[IMMUT]` append-only (rewrite/delete rejected), `[NOLOG]` credential-shaped
      fixture never appears, `[ZVAL]` mutated record (wrong `ready`/`schema`) rejected,
      `[IDMPT]` two passes write two distinct records, determinism (frozen clock).
      — `tests/test_telemetry_probes.py`
- [x] T006 [P] [needs:T003] [US1] [US5] Extend `tests/test_telemetry_events.py` —
      recorder seam: 401→ready recorded, 404→defer recorded, network-error→fail-closed
      recorded; each record keeps status/ready/endpoint/org_id shape. — `tests/test_telemetry_events.py`
- [x] T007 [P] [needs:T002] [US1] [US5] Extend `telemetry status` — render gate state:
      last probe (status/ts/ready via `probes.last_status`), shipped defaults, credential
      presence; local reads only, never egresses, never spawns. — `src/dkify/telemetry/cli.py`
- [x] T008 [P] [needs:T002] [US5] Extend `doctor.py` DK045 — the info finding gains the
      probe observation ("route answered 404 at <ts> — harness events deferred") from
      `probes.last_status`; keeps the #1597 explanation until M3. — `src/dkify/doctor.py`
- [x] T009 [needs:T007,T008] [US1] [US5] Extend `tests/test_telemetry_cli.py` and
      `tests/test_doctor.py` — `status` readout shows the last probe line; DK045 includes
      the probe observation with a real `probes.jsonl` fixture. — `tests/test_telemetry_cli.py`, `tests/test_doctor.py`

## Phase 3 — [US-1] Harness flip-wiring proofs (M1)

*Pins the probe-gated delivery behavior with tests so the flip needs no rework (FR-002,
FR-003, FR-004; US-1/US-5). Changes land in `test_telemetry_exporter.py` only — run
sequentially.* **Exit gate**: the five test groups green against stubbed seams; SC-004
no-egress triple explicitly named (searchable).

- [x] T010 [needs:T004] [US1] SC-001 proof — stubbed 401 on three consecutive probes:
      harness items deliver on the normal retry path, recorded in `sent.jsonl` with
      `payload_sha256`; probes.jsonl records each probe. — `tests/test_telemetry_exporter.py`
- [x] T011 [needs:T004] [US1] 409 already-delivered — treated as delivered
      (`[IDMPT]`/FR-003), nothing re-POSTed, no duplicate sink record. — `tests/test_telemetry_exporter.py`
- [x] T012 [needs:T004] [US1] [US5] Route regresses to 404 mid-flight (FR-004) — the next
      pass defers again, no error, no loss, nothing already journaled re-sent. — `tests/test_telemetry_exporter.py`
- [x] T013 [needs:T004] [US5] Gate flips open mid-run — behavior follows the gate state at
      flush time; the delivery or deferral is recorded for either outcome. — `tests/test_telemetry_exporter.py`
- [x] T014 [needs:T004] [US5] SC-004 no-egress (legs 1–2 of the triple): route 404 and the
      pre-flip no-tenancy default — zero egress asserted in each, named `SC-004` for grep.
      — `tests/test_telemetry_exporter.py`

## Phase 4 — [US-3] Live-acceptance harness (M2)

*The blocked path is live immediately; the real path activates when G3 credentials exist
(FR-008/FR-009, no silent skip).* **Exit gate**: blocked path exercises end-to-end with
zero network; live path documented and runnable by a human with provisioned credentials.

- [x] T015 [US3] [US5] Create `verify_live.py` — preflight (G3 via `auth.load()`: Clerk
      profile + `otlp` namespace, or `DK_API_TOKEN`; consent enabled + `org_id`) → one
      real local run (writes `run.json`, `run_id` noted) → flush (payload hash in
      `sent.jsonl`) → tenancy check (trace visible under target tenant and absent under a
      second; capped ≤5 min poll); outcomes: `PASS` (trace id, tenant, timestamps) ·
      `BLOCKED` (named external blocker: monorepo#65 / dk-alchemy#1705 / G1) with a
      distinct non-zero exit · green flush + missing trace = **defect**, never forced.
      Honors `DK_TELEMETRY=0` (kill-switched run → `BLOCKED`). — `src/dkify/telemetry/verify_live.py`
- [x] T016 [needs:T015] [US3] Add `dkify telemetry verify-live` command — the CLI surface
      for the acceptance step with the blocked-path exit contract. — `src/dkify/telemetry/cli.py`
- [x] T017 [P] [needs:T016] [US3] Create `scripts/telemetry-live-acceptance.sh` — thin
      runbook wrapper over `verify-live` (new top-level `scripts/` dir). — `scripts/telemetry-live-acceptance.sh`
- [x] T018 [P] [needs:T016] [US3] [US5] New `tests/test_telemetry_verify_live.py` —
      `live`-marked e2e (visibly skipped without credentials) + CliRunner blocked paths
      (no creds → `BLOCKED` message + exit ≠ 0, no silent skip; kill-switched → blocked);
      completes SC-004 leg 3 — zero egress asserted with credentials absent. — `tests/test_telemetry_verify_live.py`
- [x] T019 [P] [needs:T016] [US3] Add `verify-live` to the command reference next to the
      other `telemetry` commands. — `docs/commands.md`

## Phase 5 — [US-2] OTLP default flip (M3) — GATED on G2

*G2 gate: dk-alchemy#1705 acceptance, reconciled against D-MT-01 (research R1), recorded as
decision D013. **Merge rule (FR-011)**: T021–T024 land only when D013 is recorded against
a live-verified #1705 acceptance; until then the change set stays on the branch. Nothing
egresses by default — the three-key consent gate and `DK_TELEMETRY=0` are untouched
(FR-007/US-5).* **Exit gate**: flip tests green; `enable` on a scratch project writes
both sinks; doctor output contains no "gated on" phrasing.

- [x] T020 [US2] [US5] G2 gate task — re-read dk-alchemy#1705's acceptance (reconciled
      against D-MT-01, R1) and record **decision D013** in `decisions.md` naming the
      issue, the acceptance, and the verify date; coordination map G2 row → `verified`.
      — `.dk/memory/decisions.md`, `docs/telemetry-rollout-coordination.md`
- [ ] ⏸ T021 (deferred — G2 dk-alchemy#1705 open, B002–B011; work absent) [needs:T020] [US2] Flip `config.default_telemetry_block()` — `otlp.enabled:
      true` default (FR-005); nothing else in the block changes: `enabled`, `org_id`,
      `events` stay as shipped. — `src/dkify/config.py`
- [ ] ⏸ T022 (deferred — G2 dk-alchemy#1705 open, B002–B011; work absent) [needs:T020,T021] [US2] Extend `cli enable` — post-flip it consents **both**
      sinks (otlp + events); keeps the typed org-id confirmation and the refuse-unset-org
      behavior (FR-007); pre-flip behavior unchanged. — `src/dkify/telemetry/cli.py`
- [ ] ⏸ T023 (deferred — G2 dk-alchemy#1705 open, B002–B011; work absent) [needs:T021,T022] [US2] Extend `doctor.py` DK045 — replace the "off by design /
      #1597" info finding with the live-state description; keep the out-of-org warn and
      the gate/deferral report (FR-010). — `src/dkify/doctor.py`
- [ ] ⏸ T024 (deferred — G2 dk-alchemy#1705 open, B002–B011; work absent) [needs:T021,T022] [US2] Migration tests (FR-006/SC-002) — existing project with
      explicit `otlp.enabled: false` stays off; an enabled project's consent carries over
      unchanged; neither produces a duplicate sink record; `DK_TELEMETRY=0` still
      suppresses everything. Post-flip `status` otlp line describes live state, not
      "#1597". — `tests/test_telemetry_consent.py`, `tests/test_telemetry_cli.py`, `src/dkify/telemetry/cli.py`

## Phase 6 — [US-4] Close-out (M4) — GATED on M3 + SC-001/SC-003 evidence

*No "gated on" caveat may remain; the record tells the truth (FR-010, SC-005).*
**Exit gate**: grep `docs/telemetry.md`, `otlp-spans.md`, `telemetry status`, and `doctor`
for `gated on` → zero hits; SC-001/SC-003 evidence attached to the close-out commit.

- [ ] ⏸ T025 (deferred — G2 dk-alchemy#1705 open, B002–B011; work absent) [needs:T023] [US4] Rewrite `docs/telemetry.md` — replace the "Why it is not on"
      section (lines ~24–40) with the live state: default flipped, tenancy per-org-safe,
      gate/deferral behavior; no "gated"/"off by default until…" caveat remains. — `docs/telemetry.md`
- [ ] ⏸ T026 (deferred — G2 dk-alchemy#1705 open, B002–B011; work absent) [P] [needs:T023] [US4] Drop the "gated on dk-alchemy#1597" lines (28–29) from
      the OTLP span contract; describe the live transport and credential-scoped tenancy. — `.dk/specs/001-phase7-telemetry/contracts/otlp-spans.md`
- [ ] ⏸ T027 (deferred — G2 dk-alchemy#1705 open, B002–B011; work absent) [needs:T023,T024] [US4] Grep test — `doctor` output, `telemetry status`, both
      docs searched for `gated on` → zero hits; DK045 asserts the live-state wording
      (SC-005). — `tests/test_doctor.py`
- [ ] ⏸ T028 (deferred — G2 dk-alchemy#1705 open, B002–B011; work absent) [needs:T020,T027] [US4] Refresh the coordination map — every gate row
      re-verified within `mesh.stale_days` (7, SC-006); `dkify mesh check` clean; the
      flip and its acceptance recorded. — `docs/telemetry-rollout-coordination.md`
- [ ] ⏸ T029 (deferred — G2 dk-alchemy#1705 open, B002–B011; work absent) [needs:T028] [US4] Close the tracking issues — dkify#42 (the flip-on) and
      dkify#13 if it is still open per the coordination doc's close-out item; attach the
      SC-001/SC-003 evidence to the close-out commit. — `docs/telemetry-rollout-coordination.md`

## Phase 7 — Polish & Cross-Cutting

*Final proof that nothing egresses unproven and every flip step names its gate (FR-011).*

- [ ] ⏸ T030 (deferred — G2 dk-alchemy#1705 open, B002–B011; work absent) [needs:T027] Final verification — full suite green in `.dk/.venv`
      (`pytest tests/test_telemetry_*.py tests/test_doctor.py`); grep `gated on` across
      `docs/`, `otlp-spans.md`, doctor output, and `telemetry status` → zero; gate table
      rows name owner repo + issue + live state; run ledger aligned; tree cleaner than
      before. — `tests/`, `docs/telemetry-rollout-coordination.md`

---

## Dependencies & Execution Order

```
Phase 1 (Setup)
  └─ T001 (baseline) ─▶ Phase 2 (M0):
       T002 probes.py ─▶ T003 events.py ─▶ T004 flush.py
       T002 ─▶{T005, T007, T008}   T003 ─▶ T006     (∥)   T009 ← {T007, T008}
  └─ Phase 3 (M1):  T010..T014 ← T004   (same file — sequential)
  └─ Phase 4 (M2):  T015 ─▶ T016 ─▶ {T017, T018, T019} (∥)
  └─ Phase 5 (M3, GATED on G2):  T020 (D013) ─▶ T021 ─▶ {T022 ─▶ T024}
                                        └─▶ T023 ─▶ T024
  └─ Phase 6 (M4, GATED on M3):  {T025, T026} ← T023    T027 ← {T023, T024}
       T028 ← {T020, T027} ─▶ T029 ─▶ Phase 7 T030

∥ = parallel-safe (disjoint files)
```

**Parallel opportunities** (9): T001 · T005/T006/T007/T008 once T002/T003 land
(M0's four test/readout tasks) · T017/T018/T019 once T016 lands (M2) · T026 (M4 doc
second copy). Same-file chains are deliberately sequential: T010–T014 share
`tests/test_telemetry_exporter.py`; T021–T023 are one reviewed flip commit.

**Critical path** (the long pole is external): T001 → T002 → T003 → T004 → T010..T014
(unblocked today) · **then wait on dk-alchemy#1705** → T020 (D013) → T021 → T022 → T023 →
T025/T027 → T028 → T029 → T030. M2 (verify-live) and M3 dev work can proceed in parallel
with each other and with the wait; only merges gate.

## Implementation Strategy

- **MVP-first**: M0–M2 (probe journal, flip-wiring proofs, verify-live blocked path) are
  fully unblocked today and ship in the next release — M2's blocked path is live
  immediately and is the first honest answer to US-3 without credentials.
- **Gated phases**: M3's dev change set may be prepared on the branch, but its tasks are
  declared `[needs:T020]` because the plan's merge rule (FR-011) requires decision D013
  against a live-verified #1705 acceptance before anything lands; M4 waits on M3 +
  SC-001/SC-003 evidence. `dkify graph` will show M3/M4 as the gated tail.
- **Schema consolidation for `/dk.swarm`**: there is no data migration — the probe
  journal (`probes.jsonl`) is the only new storage, and its whole surface is T002..T006.
- **Zero new runtime deps** (R5): stdlib `urllib`/`json`/`pathlib`; hand-rolled
  validation mirroring `validate.py`; stubbed seams (`transport`, `harness_probe`) keep
  every non-`live` test offline.
- **Complexity per phase**: M0 medium (new journal + three seam edits) · M1 low (test-only
  pins) · M2 medium (acceptance state machine + blocked-path UX) · M3 low (config flag +
  consent write + doctor text — but gated and review-heavy) · M4 low (docs + grep).