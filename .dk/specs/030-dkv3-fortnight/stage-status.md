# Feature 030-dkv3-fortnight — Stage Status (as of 2026-09-28)

**Branch**: feature/030-dkv3-fortnight (planning vehicle; each stage ships from its own `feat/030-s<N>-…` branch cut from `origin/main`)
**Feature dir**: .dk/specs/030-dkv3-fortnight/
**Pipeline state**: in-progress
**Current stage pointer**: Stage 2
**Last updated by**: /dk-implement (stage 2) at 2026-09-28T19:45:00Z

## Dashboard

Stage 1 ⏳  Stage 2 ⏳  Stage 3 ⏳  Stage 4 ⏳  Stage 5 ⏳  Stage 6 ⏳  Stage 7 ⏳

Legend: ✅ closed · ⏳ in progress or next up · ⏸ deferred · ⛔ blocked

Stage N = Phase N of `tasks.md` = one PR = one Plane move to Verifying. Waves (plan.md):
S1, S2, S4 in parallel from `origin/main`; then S5 ← S1, S3 ← S2, S7 ← S2 + S4; then S6 ← S3 + S5.
The pointer is singular: on a stage branch it names that branch's stage.

---

## Stage 1 — [DKOSPLAT-60] /dk-plane: stage = one work item; merged → Verifying, never Done ⏳

**Entry gate**: feature branch created, tasks.md generated and dk-analyze highs fixed (97cc054) — wave 1, no stage dependency
**Exit gate type**: runtime-green
**Exit gate**: T013 — `test_done_guard.py` red on origin/main, green after (both state-group variants, zero HTTP calls); the `stage_maps_to: cycle` doctor fixture; a 3-stage `push --dry-run --json` shows 3 stage items, 0 cycles, 0 Done-group states (SC-004); orchestrate tests run in CI; `dkify upgrade --check` clean + PR `[DKOSPLAT-60]` merged
**Task range**: T001-T013
**Delegated via**: /dk-implement
**PR**: not opened

- ⏳ T001 — CI first (L038, FR-020)
- ⏳ T002 — Red first
- ⏳ T003 — Resolve completed states by group with a name fallback (`schema._map_states` → `completed_ids`, R3), add `Done…
- ⏳ T004 — Validate the dry-run plan against the Done guard, so a manifest that asks for `state
- ⏳ T005 — Add the Verifying state
- ⏳ T006 — Stage view
- ⏳ T007 — Planner
- ⏳ T008 — Verbs
- ⏳ T009 — Remove the synthetic cycle
- ⏳ T010 — Config
- ⏳ T011 — Prose
- ⏳ T012 — Append-only
- ⏳ T013 — Exit gate

**Deferred from Stage 1** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 2 — [DKOSPLAT-77] Stage closure from recorded evidence (part 1 of 3) ⏳

**Entry gate**: feature branch created, tasks.md generated and dk-analyze highs fixed (97cc054) — wave 1, no stage dependency
**Exit gate type**: runtime-green
**Exit gate**: T026 — `tests/test_stage_evidence.py` red on origin/main, green after; v1 byte-identity green; `test_schemas.py` dual validation of `dk.stage-status.v2` green; `dkify upgrade --check` clean + PR `[DKOSPLAT-77] … (part 1 of 3)` merged
**Task range**: T014-T026
**Delegated via**: /dk-implement
**PR**: not opened

- ✅ T014 — Byte-identity first (FR-024)
- ⏳ T015 — Red first
- ⏳ T016 — Parser
- ⏳ T017 — Judge (new module)
- ⏳ T018 — v2 view and schema
- ⏳ T019 — Writer
- ⏳ T020 — Sources
- ⏳ T021 — Verbs
- ⏳ T022 — Command body and templates
- ⏳ T024 — Dogfood (SC-005)
- ⏳ T025 — Append-only
- ⏳ T026 — Exit gate

**Deferred from Stage 2** (with explicit reason + natural reschedule):
- ⏸ T023 — Plane contract test (FR-027) — `[blocked-by-dependency]` needs T001 + T006 (Stage 1) and T021 (this stage) on one base; outside both exit gates (analyze A4) — reschedule: ships with whichever of Stage 1 / Stage 2 merges second

---

## Stage 3 — [DKOSPLAT-77] Plan gate judges code edits by this work's plan (part 2 of 3) ⏳

**Entry gate**: Stage 2 merged to main (T026 on origin/main) + post-merge validation passed
**Exit gate type**: runtime-green
**Exit gate**: T037 — `test_a_code_edit_on_a_branch_without_its_own_plan_blocks` exits 0 on origin/main → 1 after, control (scenario 4) passes; parity + p95 < 300 ms quoted; 010 T133–T136 ticked; `dkify upgrade --check` clean + PR `[DKOSPLAT-77] … (part 2 of 3)` merged
**Task range**: T027-T037
**Delegated via**: /dk-implement
**PR**: not opened

- ⏳ T027 — Red first
- ⏳ T028 — `dkify feature context --json ` (R7)
- ⏳ T029 — Hook body
- ⏳ T030 — Parity test
- ⏳ T031 — Task scope warning
- ⏳ T032 — Agent env
- ⏳ T033 — Context line
- ⏳ T034 — Upgrade behaviour (FR-033)
- ⏳ T035 — Timing (FR-034)
- ⏳ T036 — Append-only
- ⏳ T037 — Exit gate

**Deferred from Stage 3** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 4 — [DKOSPLAT-75] Run sync neither loses nor mis-states a run ⏳

**Entry gate**: feature branch created, tasks.md generated and dk-analyze highs fixed (97cc054) — wave 1, no stage dependency. Live half (T075) additionally needs a human-held DK-OS staging enrollment with `dkos:runs:write`
**Exit gate type**: runtime-green
**Exit gate**: T048 — X→Y→X convergence (#483) and >5 s lock recovery (#484) red on origin/main, green after; negative controls fail as planted; `## Exit gate (DKOSPLAT-75)` in plan-480 with the live half as an unchecked box + PR `[DKOSPLAT-75]` merged. T075 (live staging recording) stays unchecked until an operator records it — never reported as a pass
**Task range**: T038-T048
**Delegated via**: /dk-implement
**PR**: not opened

- ⏳ T038 — Red first
- ⏳ T039 — Stub
- ⏳ T040 — Key
- ⏳ T041 — Dedupe
- ⏳ T042 — Recovery
- ⏳ T043 — Save message
- ⏳ T044 — Contract fixture
- ⏳ T045 — Live recorder (opt-in, new)
- ⏳ T046 — Offline recording test
- ⏳ T047 — Append-only
- ⏳ T048 — Exit gate

**Deferred from Stage 4** (with explicit reason + natural reschedule):
- ⏸ T075 — Operator, credential-held — `[operator-sign-off]` live DK-OS staging recording needs a human-held enrollment with `dkos:runs:write` — reschedule: when the credential holder runs `scripts/record-dkos-run-sync-live.py` — preconditions doc: verification/T075.md

---

## Stage 5 — [DKOSPLAT-61] Attribution enforced at construction, commit-msg hook and CI ⏳

**Entry gate**: Stage 1 merged to main (T013 on origin/main; shared `init.py`, `upgrade_steps.py`, `ci.yml`) + post-merge validation passed
**Exit gate type**: runtime-green
**Exit gate**: T059 — `tests/test_attribution_enforce.py` (a) construction strips, (b) installed hook strips, (c) `--no-verify` then `check` exits 1, (d) `🤖 Generated with` PR body exits 1, missing base ref exits 2, positive control; red on origin/main, green after; 011 T230–T233 ticked; `dkify upgrade --check` clean + PR `[DKOSPLAT-61]` merged
**Task range**: T049-T059
**Delegated via**: /dk-implement
**PR**: not opened

- ⏳ T049 — Red first
- ⏳ T050 — Finalizer
- ⏳ T051 — Construction sites (all six, `contracts/attribution-enforcement.md`)
- ⏳ T052 — Verb (new)
- ⏳ T053 — Hook (new module, R10)
- ⏳ T054 — Tag and CI: `ATTRB` active in `.dk/tags.yaml` running `dkify attribution check --ci`, available but inactive i…
- ⏳ T055 — Repo-policy detector
- ⏳ T056 — Doctor `DK065` `attribution` (reserved, FR-009)
- ⏳ T057 — `attribution
- ⏳ T058 — Append-only
- ⏳ T059 — Exit gate

**Deferred from Stage 5** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 6 — [DKOSPLAT-64] Context and memory say only what is true ⏳

**Entry gate**: Stages 3 and 5 merged to main (T037 and T059 on origin/main) + post-merge validation passed
**Exit gate type**: runtime-green
**Exit gate**: T069 — planted violations: duplicate `B076` renumbered, unwired hook with its claim reported, copy semantics fail the merge test; SC-009 zero unbacked claims on this repo; 011 T244 ticked; `dkify upgrade --check` clean + PR `[DKOSPLAT-64]` merged
**Task range**: T060-T069
**Delegated via**: /dk-implement
**PR**: not opened

- ⏳ T060 — Red first
- ⏳ T061 — `recover --adopt-file` three-way merges `.dk/specs/*/memory/*.md` with `git merge-file -p` (base = `<recovery.…
- ⏳ T062 — Blocker ids at task commit
- ⏳ T063 — Command body
- ⏳ T064 — Hand-edited block warning
- ⏳ T065 — DK028: a symlinked context file whose resolved target carries the full pre-3.0 block is reported (warn)
- ⏳ T066 — Rationale
- ⏳ T067 — Claims
- ⏳ T068 — Append-only
- ⏳ T069 — Exit gate

**Deferred from Stage 6** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 7 — [DKOSPLAT-77] Negotiated dk.run.sync.v3 wire, dkify side (part 3 of 3) ⏳

**Entry gate**: Stages 2 and 4 merged to main (T026 and T048 on origin/main) + post-merge validation passed
**Exit gate type**: runtime-green
**Exit gate**: T074 — `pytest tests/test_run_sync.py tests/test_schemas.py -k v3` selects ≥ 1 and is green; monkeypatched v3 without the capability fails byte-identity + PR `[DKOSPLAT-77] … (part 3 of 3)` merged. T076 (DK-OS consumes v3; PINNED follow-up) stays unchecked until DK-OS ships
**Task range**: T070-T074
**Delegated via**: /dk-implement
**PR**: not opened

- ⏳ T070 — Byte-identity first
- ⏳ T071 — Wire
- ⏳ T072 — Negotiation
- ⏳ T073 — Append-only
- ⏳ T074 — Exit gate

**Deferred from Stage 7** (with explicit reason + natural reschedule):
- ⏸ T076 — Cross-repo (DK-OS) — `[cross-repo]` DK-OS must advertise and consume `dk.run.sync.v3` (data-kinetic/dk-os) before `PINNED` is extended — reschedule: follow-up PR once DK-OS pins v3 — preconditions doc: verification/T076.md

---

## Cumulative production state

| Change | Where | Reversal |
|---|---|---|

(Populated as each stage closes. Empty until Stage 1 closes.)

---

## New decisions by stage

- Planning: D039–D044 (`.dk/memory/decisions.md`)

---

## Recommended pre-merge actions

1. Each wave-1 PR carries the 030 spec-kit commits (the spec is not on `main` yet); the first to merge lands them and the others rebase. `stage-status.md` pointer/rows conflict by design — resolve to the union of ticks.
2. Rotate the Plane API key partially echoed into a session transcript (brief §Open items) before Stage 1 is exercised against a live Plane.

---

## Next action

**Stage 2 stopped at T015 — the Claude account hit its monthly spend limit** (429 "You've hit your monthly spend limit", 2026-09-28 ~19:18Z; the session limit resets 22:20 Europe/Paris, the monthly cap needs raising at claude.ai/settings/usage). T014 landed (its first gate failed only on 8 SIGINT tests because the engine was launched with SIGINT ignored — see memory/blockers.md T014-B002 — re-gated green: 6848 passed, adopted). **Resume point: T015.** Once spend is available: from this worktree, with no other gate suite running and NOT from a `nohup`/`&` shell, run `dkify implement run --agent claude --stage --headless -f 030-dkv3-fortnight`. T023 stays deferred.
