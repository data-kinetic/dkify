# Implementation Plan — phase7-telemetry

**Branch**: `feature/001-phase7-telemetry`
**Date**: 2026-09-03
**Spec**: [spec.md](spec.md) · **Source of record**: `.dk/plans/2026-09-02-phase-7-and-open-issues.md` · **Companions**: `data-kinetic-carbon-monorepo/.dk/plans/2026-09-02-harness-runs-and-phase-7.md`, `docs/telemetry.md`, `docs/plan-2026-09-01-consumers-and-telemetry.md`

## Summary

**Primary requirement**: every dkify run becomes a privacy-scrubbed, schema-validated
`dk.run.v1` payload exported durably and non-blockingly **under explicit consent**, plus
the two repairs that let real repos adopt current dkify: `upgrade --adopt` without a
`config.yaml` (dkify#26) and the goose result-channel gap (dkify#27).

**Technical approach**: a pure, network-free projection layer (`scrub_run`,
`spans_from_run`) over the existing ledger; a local outbox at `.dk/telemetry/outbox/`
with a deterministic backoff, fed by a **detached** flush spawned at command end; a
three-key consent gate with `DK_TELEMETRY=0` as the hard kill switch; an append-only
`sent.jsonl` audit journal. Sink delivery is split by readiness: the Carbon
`HarnessRun` route is probe-gated (401-not-404) and merges only when the live API has
it; OTLP stays disabled (`telemetry.otlp.enabled: false`) until dk-alchemy#1597 lands.
The scaffold repairs (#26, #27) land first because they unblock real repos today with
zero external dependencies.

## Technical Context

| Dimension | Value |
|-----------|-------|
| Language/Version | Python ≥ 3.11 (CI matrix 3.11 / 3.13 / 3.14; dogfoods 3.12) |
| Primary Dependencies | typer ≥0.12, pyyaml ≥6, tomli-w, rich ≥13 — **no new runtime deps** (validation is hand-rolled; `jsonschema` stays dev-only — the declared `pyproject.toml` trade) |
| Storage | Project-local FS: ledger `.dk/runs/` (exists), outbox `.dk/telemetry/outbox/`, journal `.dk/telemetry/sent.jsonl`, config `.dk/config.yaml`; machine-level `~/.dk/credentials.json` (0600) |
| Testing Framework | pytest ≥8 (CliRunner black-box; real-constructor fixtures; `jsonschema` dev-only for dual validation) |
| Target Platform | macOS/Linux CLI (detached flush uses `start_new_session=True`); CI on ubuntu-latest |
| Project Type | Python CLI (Typer) |
| Performance Goals | Egress NEVER on the command's critical path — a hung endpoint costs at most one process spawn (SC-007); projection/preview O(run record) and network-free (NFR-001) |
| Constraints | Total-whitelist privacy (FR-005, SC-004); schema-before-egress (SC-008); all four `result_channel` values project cleanly (FR-006, SC-010); no new runtime dependency on a validator; `DK_TELEMETRY=0` = zero side effects (SC-009) |
| Scale/Scope | One payload per run; retries 1m→5m→30m→2h→12h, 8 attempts; journal appends per delivery. Sink readiness gates: harness route probe, dk-alchemy#1597 |

## Constitution Check

No `.dk/memory/constitution.md` exists for this project. The standing bar is
`.dk/memory/principles.md` — **simple, complete, senior** — and this plan honors:
plan-before-code (this document), clean context, verify-before-done (every milestone
ends at green gates), no speculative code (sinks are readiness-gated, not built blind),
no unnecessary dependencies (zero new runtime deps).

## Verified Baseline (2026-09-03)

- Full suite: **1376 passed, 11 skipped; 1 environment-only failure**
  (`test_a_missing_binary_is_reported_not_raised` — a fake-binary PATH artifact on
  macOS Python 3.12; unrelated to this feature's surface; CI is green on 3.11/3.13/3.14).
- dkify#27 fix is **present in the working tree, uncommitted**: `goose.py` gained
  `REPORTING_BLOCK` + `RESULT_PATH_PARAM`, `tests/test_goose.py` gained the regression
  test, and `.goose/recipes/*.yaml` on disk already carry `dk_result_path` + the
  reporting block. 54 goose/upgrade/schemas tests pass. **Milestone 0 commits this.**
- Live API probes (2026-09-03, re-verified): `POST /orgs/:orgId/harness/runs` → **404** —
  the harness sink does not exist yet; nothing in this plan builds against it.
- dk-alchemy#1597 (OTLP tenancy partition): **still open, untouched** — OTLP shipping
  stays out of scope (A-1); the exporter architecture is partition-independent.

## Project Structure

```
src/dkify/
├── telemetry/                    # NEW — phase 7 (dkify#13)
│   ├── __init__.py
│   ├── project.py                # scrub_run(): Run → whitelisted dk.run.v1 payload (pure)
│   ├── spans.py                  # spans_from_run(): Run → root + dk.gate SpanRecords (pure)
│   ├── remote.py                 # remote_hash(url) -> sha256; repo lookup (pure, git-read only)
│   ├── validate.py               # validate_payload(): hand-rolled schema guard (no jsonschema)
│   ├── outbox.py                 # OutboxItem, meta sidecar, backoff schedule, dead-letter
│   ├── exporter.py               # export_run(): validate → outbox → spawn detached flush
│   ├── flush.py                  # flushed (--quiet): due items → sink → journal / retry / dead
│   ├── journal.py                # sent.jsonl append + audit re-render (append-only — [IMMUT])
│   ├── consent.py                # three-key gate, DK_TELEMETRY=0, telemetry: config block
│   ├── events.py                 # harness delivery (probe-gated; unwired until 401) [FR-017]
│   └── cli.py                    # dkify telemetry enable|preview|audit|flush|status
├── cli.py                        # register telemetry_app (one line, existing pattern)
├── scaffold/upgrade.py           # --adopt without config.yaml; _ensure_telemetry_block
├── scaffold/init.py              # --force: list + backup non-scaffold files first (FR-002)
├── doctor.py                     # telemetry finding (DK045) beside DK027; adopt guidance (FR-003)
├── agents/goose.py               # #27 fix ALREADY IN TREE — committed at M0
docs/telemetry.md                 # fixed event→span mapping (SC-013) + honest status table
tests/
├── test_telemetry_projection.py  # whitelist from REAL record; result_channel matrix; determinism
├── test_telemetry_spans.py       # dk.gate from Run.gates; run_start-only transcript; vocabulary
├── test_telemetry_exporter.py    # outbox → flush → journal → dead; hung endpoint (SC-007)
├── test_telemetry_consent.py     # three-key gate, DK_TELEMETRY=0 (SC-009), enable refusal
├── test_telemetry_cli.py         # preview offline (SC-006), audit (SC-011), status
├── test_telemetry_schema.py      # validate_payload == jsonschema(dk.run.v1.json) (SC-008)
├── test_telemetry_events.py      # probe gate: 401 → emit; 404 → nothing (SC-012)
├── test_upgrade.py / test_init.py# adopt/force/backup/doctor cases (FR-001..004)
└── test_goose.py                 # #27 regression — already added, committed at M0
```

## Phase 0 — Research

The open questions in the source plan (§5–§7) are answered by the companion plans and
live probes; what /dk.plan itself decided:

### Payload = the scrubbed `dk.run.v1` record, no new wire schema

- **Decision**: The exported payload validates against the committed
  `schemas/dk.run.v1.json`. `remote_hash` is **not** a payload field (the schema's
  `additionalProperties: false` forbids it) — it lives in the outbox meta sidecar and
  the span attributes.
- **Rationale**: "Validated against `schemas/dk.run.v1.json` before egress" (FR-009)
  then means exactly what it says; one schema, no second copy to drift. The projection
  scrubs **in shape** so the record stays schema-valid.
- **Alternatives considered**: (a) a new `dk.telemetry.v1.json` — rejected: a second
  contract for the same run, divergent by construction; (b) an envelope wrapping the
  record — rejected: the envelope is transport state (sidecar), not payload.

### Validation without a runtime validator

- **Decision**: hand-rolled `validate_payload()` in `telemetry/validate.py`, mirroring
  the precedent `src/dkify/packs/validate.py`; tests prove it agrees with real
  `jsonschema` against `schemas/dk.run.v1.json` on real records (dual validation, SC-008).
- **Rationale**: `pyproject.toml` deliberately keeps `jsonschema` dev-only ("the export
  must not put a validator in the runtime dependency set"). Egress validation must run
  in the installed wheel, where dev deps do not exist.
- **Alternatives considered**: (a) promote `jsonschema` to runtime deps — rejected,
  breaks the declared trade; (b) validate only in tests — rejected, that is not
  "before it leaves the machine".

### Accept shallower core-ledger spans (US-8 clarification, A-3)

- **Decision**: adopt the recommended trade — `dk.gate` spans projected from
  `Run.gates` (`GateResult`), root span from the run record; **no** enrichment of the
  transcript hot path. The documented event→span mapping is corrected to the core
  ledger's actual vocabulary (`run_start | run_end | exception | timeout`); `tool_call`
  and `gate_end` claims are removed (SC-013).
- **Rationale**: a thin true tree beats a rich invented one; the hot path stays
  untouched (NFR-002); the fixture test (run_start-only transcript + populated
  `Run.gates`) is the guard against "root spans and nothing else, looks like it worked".
- **Alternatives considered**: enrich the transcript in the ledger — rejected per A-3.

### Out-of-process egress (NFR-002, FR-010)

- **Decision**: at command end the exporter writes the outbox and spawns
  `dkify telemetry flush --quiet` **detached** (`start_new_session=True`, stdout/stderr
  devnulled). No in-process network call, ever. The hung-endpoint test (SC-007) asserts
  the command's cost is at most the spawn.
- **Rationale**: command latency and reliability must be independent of the network
  (US-6); this is the hard rule `docs/telemetry.md` already states.
- **Alternatives considered**: a background thread — rejected (killed with the process,
  can outlive cleanup in awkward ways); an in-process flush — rejected outright.

### Outbox retry/dead-letter contract

- **Decision**: `.dk/telemetry/outbox/<run_id>.json` + `<run_id>.meta.json`;
  attempts `1m → 5m → 30m → 2h → 12h`; **eight attempts total** (1 initial + 7
  retries, the last at 12h), then `outbox/dead/` with one log line. `Idempotency-Key:
  run_id` for the harness path (a 409 counts as delivered). A 4xx validation error
  dead-letters immediately — retrying cannot fix it.
- **Rationale**: matches FR-009's named schedule exactly; delivery is at-least-once but
  replay-safe.
- **Alternatives considered**: exactly-once — infeasible without sink support and
  unnecessary given idempotency.

### Doctor **warns** (does not refuse) for an out-of-org remote (US-7 open question)

- **Decision**: `doctor` emits a **warn**-level finding (new telemetry code, DK045,
  beside DK027) when telemetry is enabled for a repo whose git remote is outside the
  known orgs — the design as written. Also: DK045 explains plainly why
  `telemetry.otlp.enabled` is `false` while dk-alchemy#1597 is open — no silent or
  unexplained state (FR-013).
- **Rationale**: refusal would make telemetry unusable for legitimate out-of-org repos
  and the security posture is about what leaves the machine (whitelist), not which repo
  sends. The warning keeps it loud without a hard block. **Left as an explicit open
  question in `memory/context.md`** — a maintainer can flip to refuse with a one-line
  change if product says so.
- **Alternatives considered**: refuse (`enable` exits non-zero) — recorded, not chosen.

### Events path is probe-gated, never built against a nonexistent sink (FR-017, SC-012)

- **Decision**: `events.py` ships **unwired**: the merge gate is a live probe showing
  `POST /orgs/:orgId/harness/runs` returns 401 (exists), never 404. Until then no
  harness events are emitted; the exporter continues with the outbox (and OTLP when
  #1597 allows).
- **Rationale**: re-verified on 2026-09-03 — the route 404s. Building against it now is
  the exact failure the source plan forbids.
- **Alternatives considered**: delay events.py entirely — rejected: it belongs in the
  feature for review, behind an honest gate.

### Consent & credentials

- **Decision**: three keys all required (`telemetry.enabled`, `telemetry.org_id`,
  per-sink `enabled`); `DK_TELEMETRY=0` always wins (suppresses outbox writes AND the
  detached flush — SC-009); `enable` renders the exact payload from a real local run
  and requires typed confirmation; refuses when `org_id` unset (FR-011). Credentials
  live in `~/.dk/credentials.json` — the existing store gains a second key namespace
  for the OTLP basic-auth pair (FR-015), never under `.dk/`.
- **Rationale**: consent must be informed (exact payload preview precedes confirmation)
  and reversible (journal + audit; NFR-003); the credential store is the established
  `[NOLOG]` location (`src/dkify/auth.py`).

## Phase 1 — Design (artifacts generated)

| Artifact | Path | Covers |
|----------|------|--------|
| Data model | `data-model.md` | entities, fields, transitions, invariants, migration |
| Payload contract | `contracts/dk.run.v1-telemetry.md` | the scrub/whitelist projection rules |
| Span contract | `contracts/otlp-spans.md` | corrected event→span mapping, attributes whitelist |
| Harness API contract | `contracts/harness-runs-api.md` | `POST /orgs/:orgId/harness/runs`, probe gate, idempotency |
| Quickstart | `quickstart.md` | setup, local exercise, enable/audit, troubleshooting |

## Milestones (dependency-ordered)

### M0 — Commit the goose ride-along (dkify#27) — 0 external deps

**Done in the working tree; commit it as the first change.** `goose.py`
(`REPORTING_BLOCK`, `RESULT_PATH_PARAM`), `tests/test_goose.py` regression. Verify the
goose suite green. This is the prerequisite for SC-010's world: goose runs that *do*
write `dk.result.v1` arrive with `result_channel: "file"`, and those that do not still
project cleanly.

> Repo-hygiene note: the working tree also carries untracked scaffold output
> (`AGENTS.md`, `.goosehints`, `Makefile`, `.goose/`, some `docs/`). Committing those is
> a separate decision from this feature; M0 commits only the #27 change.

### M1 — Upgrade/init/doctor repairs (dkify#26) — US-1..3, FR-001..004

1. **`upgrade --adopt` without `config.yaml`** (`scaffold/upgrade.py` — the
   `config_path.exists()` early exit). On `--adopt`: seed a **minimal** config
   (`name`, `ai: [default]`, `version`) + manifest and continue the adopt flow, which
   writes no other files. Without `--adopt`: exit non-zero with a **diagnosis** that
   names the files `.dk/` actually contains and the next command
   (`dkify upgrade --adopt` or `dkify init --force`). Never route this state to
   `init --force` (A-6).
2. **`init --force` over a foreign `.dk/`** (`scaffold/init.py`): before any write,
   list every non-scaffold file; copy them into `.dk/.upgrade-backup/NNN/` (the
   existing `upgrade --force` contract/numbering); print what will be overwritten.
   **No non-scaffold file is replaced before its backup exists** (SC-002).
3. **Doctor adopt guidance** (`doctor.py`, DK002/DK004 area): never suggest
   `upgrade --adopt` when the manifest is absent **unless `config.yaml` is present**;
   distinguish "pre-manifest dkify project" from "`.dk/` is not a dkify project"
   (FR-003, SC-003).
4. **Restore-doc honesty**: replace the documented `git checkout AGENTS.md CLAUDE.md`
   restore with the marker-aware `dkify context refresh` path; whatever restore remains
   operates only on files that exist and does not fail the sequence when one is absent
   (FR-004, SC-001). Update `docs/migrating.md` / README accordingly.
5. **`_ensure_telemetry_block`** backfill in `upgrade.py` (merge-not-clobber, same rule
   as `mesh:`/`plane:`/`distributor:`).

**Exit gate**: `pytest tests/test_upgrade*.py tests/test_init.py tests/test_doctor.py`
green; a rocksteady-shaped fixture repo (docs-only `.dk/`, root `CLAUDE.md`, no root
`AGENTS.md`) reaches the scaffold via `--adopt` with no backup ritual (SC-001).

### M2 — Pure telemetry core (network-free) — US-4/5/8, FR-005/6/7/8

1. `telemetry/project.py` — `scrub_run()` per `contracts/dk.run.v1-telemetry.md`
   (total whitelist; `result_channel: file|sentinel|artifacts|none` all project).
2. `telemetry/remote.py` — `remote_hash(url)` (sha256 of the git remote).
3. `telemetry/validate.py` — hand-rolled `validate_payload()`.
4. `telemetry/spans.py` — `spans_from_run()` per `contracts/otlp-spans.md`; root +
   `dk.gate` from `Run.gates`; no transcript dependence (SC-005).
5. **Fix `docs/telemetry.md`** in the same change: correct the event→span table and
   the status table (SC-013); remove the passthrough-era vocabulary claims.
6. `telemetry/cli.py` — `telemetry preview <run_id>` renders the exact payload offline,
   before telemetry is enabled, with no network (FR-008, SC-006). Register the app in
   `cli.py`.

**Exit gate**: `tests/test_telemetry_projection.py`, `test_telemetry_spans.py`,
`test_telemetry_schema.py`, `test_telemetry_cli.py` (offline part) green. The whitelist
test is built from a **real** run record containing a client path and a
credential-shaped string — never a passthrough dict (SC-004).

### M3 — Exporter: outbox, detached flush, journal, audit — US-6/10, FR-009/10/12/14

1. `telemetry/outbox.py` — item + meta sidecar, backoff schedule, dead-letter.
2. `telemetry/exporter.py` — `export_run()`: scrub → validate → write outbox → spawn
   `dkify telemetry flush --quiet` detached. `DK_TELEMETRY=0` short-circuits to nothing
   (SC-009).
3. `telemetry/flush.py` — per due item: re-validate → derive spans/events → POST →
   2xx: journal + delete; failure: backoff; exhausted: `outbox/dead/` + one log line.
4. `telemetry/journal.py` — `sent.jsonl` append (append-only), `telemetry audit
   <run_id>` deterministic re-render against the recorded `payload_sha256` (SC-011).
5. `telemetry status`.

**Exit gate**: SC-007 (hung endpoint ≤ one spawn), SC-008 (nothing egresses
unvalidated), SC-009 (kill switch zero side effects), SC-011 (audit reproduces the
journal). Add `.gitignore` → `.dk/telemetry/`.

### M4 — Consent + doctor — US-7, FR-011/13/15

1. `telemetry/consent.py` — three-key gate, config block default, `DK_TELEMETRY=0`.
2. `telemetry enable` — refuse when `org_id` unset; render the exact payload from a
   real local run; typed confirmation; write the keys.
3. `doctor.py` — DK045 (telemetry state; why `otlp.enabled` is false; out-of-org
   remote → warn per Phase 0).
4. Credential support: `~/.dk/credentials.json` second key namespace for the OTLP
   basic-auth pair (FR-015) — `auth.py` gains a reader, no new file, never under `.dk/`.

**Exit gate**: `tests/test_telemetry_consent.py`, doctor tests green; enable flow
exercised end-to-end in a fixture project without network.

### M5 — Harness events (PROBE-GATED) — FR-017, SC-012 [blocked on Carbon route]

`telemetry/events.py` + wiring behind the live 401-probe. Merges **only** when
`POST /orgs/:orgId/harness/runs` stops 404ing (carbon monorepo plan).
Before that: the module ships dead-code-behind-gate; SC-012 (no harness events vs a
404) is test-asserted with a stubbed probe.

### Out of scope (recorded, not built)

- OTLP traffic shipping and `telemetry.otlp.enabled: true` — gated on dk-alchemy#1597
  (A-1). The exporter architecture is partition-independent; only the switch flips.
- Alchemy and carbon work — separate repos/plans; this plan consumes their readiness
  probes only.

## Testing Strategy

Every acceptance scenario maps to a named test (see `spec.md` Success Criteria):

| Success criterion | Test | Gate |
|-------------------|------|------|
| SC-001 (adopt on rocksteady shape) | `test_upgrade.py::test_adopt_seeds_minimal_config_and_manifest` + fixture repo | M1 |
| SC-002 (force-init backs up first) | `test_init.py::test_force_lists_and_backs_up_non_scaffold` | M1 |
| SC-003 (doctor adopt guidance) | `test_doctor.py` — adopt suggested only with `config.yaml` | M1 |
| SC-004 (whitelist, real record) | `test_telemetry_projection.py::test_whitelist_real_run_record` — client path + credential-shaped string absent; `remote_hash` only remote identity; `result_channel` matrix incl. `none`/`sentinel` | M2 |
| SC-005 (gate spans from Run.gates) | `test_telemetry_spans.py::test_run_start_only_transcript_still_yields_gate_spans` | M2 |
| SC-006 (preview offline) | `test_telemetry_cli.py::test_preview_is_offline_and_pre_enable` — monkeypatched network calls assert zero | M2 |
| SC-007 (hung endpoint ≤ spawn) | `test_telemetry_exporter.py::test_hung_endpoint_delays_only_the_spawn` | M3 |
| SC-008 (schema-before-egress) | `test_telemetry_schema.py::test_validate_payload_matches_jsonschema`; flush refuses invalid payload | M3 |
| SC-009 (DK_TELEMETRY=0) | `test_telemetry_consent.py::test_kill_switch_zero_side_effects` — no outbox write, no spawn | M3 |
| SC-010 (none/sentinel project cleanly) | covered by SC-004 matrix plus explicit `test_projects_cleanly_for_none_and_sentinel` | M2 |
| SC-011 (audit matches journal) | `test_telemetry_cli.py::test_audit_reproduces_sent_payload` | M3 |
| SC-012 (probe gate) | `test_telemetry_events.py::test_no_harness_events_on_404` / `…_emits_on_401` (stubbed probe) | M5 |
| SC-013 (doc vocabulary) | `test_telemetry_spans.py::test_documented_vocabulary_matches_core_ledger` — asserts no `tool_call`/`gate_end` in `docs/telemetry.md`'s table | M2 |

Discipline carried from the repo: schema tests validate **real constructor output**
(`Run(...).to_dict()`), never hand-written fixtures; black-box CliRunner for every
command; fixtures under `tmp_path`; no network in unit tests (preview/flush tests
monkeypatch `urllib`/`http.client` at the transport seam).

## Deployment Approach

- **No new runtime dependencies, no packaging change**: `telemetry/` ships in the
  existing wheel (hatchling auto-includes `src/dkify/**`). The `schemas/` export is
  untouched — the payload contract is the committed `dk.run.v1.json`.
- **Feature is inert by default**: `telemetry.enabled: false` in the config default;
  no outbox write, no journal, no spawn until consent (FR-011) and the per-sink gate.
- **Rollout order**: M0→M4 land as ordinary PRs on `main` (all network-free, all
  green); M5 waits for the carbon probe. `telemetry.otlp.enabled` flips in a later
  PR (post #1597) — the config block and doctor finding already explain the state.
- **Rollback**: delete the `telemetry:` block + `.dk/telemetry/`; `DK_TELEMETRY=0` is
  the instant off-switch. The audit journal makes "what was sent" answerable from the
  machine without trusting the sink (NFR-003).
- **Attribution**: commits use the Dkify identity + trailer per `principles.md` §6.

## Complexity Tracking

| Area | Violation | Justification | Approved By |
|------|-----------|---------------|-------------|
| Runtime deps | none added | validator stays hand-rolled to honor the `pyproject.toml` trade | plan |
| Sink readiness | M5 built before route exists | explicitly dead-code-behind-probe; nothing egresses (FR-017) | plan |
| Span depth | shallower than the doc's old picture | A-3 accepted trade: thin true tree > rich invented one | plan |