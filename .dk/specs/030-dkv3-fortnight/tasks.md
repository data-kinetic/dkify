# Task Breakdown: 030-dkv3-fortnight

**Branch**: `feature/030-dkv3-fortnight` (planning vehicle; each stage ships from its own `feat/030-s<N>-…` branch)
**Spec**: [spec.md](spec.md)
**Plan**: [plan.md](plan.md) · [research.md](research.md) · [data-model.md](data-model.md) · [contracts/](contracts/) · [quickstart.md](quickstart.md)

## Task Format

```
- [ ] [ID] [P?] [Story?] [needs:IDs?] [kind:?] [intent:change|verify] [owning-id] Description — `file/path.ext`
```

Binding instructions from the plan (*Instructions to `/dk-tasks` and `/dk-stage`*):

- Seven phases, one per stage. There is **no Setup or Foundational phase**: every stage
  builds on existing machinery (research R0 reuse map).
- **Document order is S1, S5, S2, S4, S3, S7, S6**, not S1–S7 (analyze A1): `dkify graph`
  chains phases in document order, so this is the only order consistent with every
  cross-stage `[needs:]` edge that also puts DKOSPLAT-61 (due 2026-10-09) right behind
  DKOSPLAT-60. Phase numbers stay equal to stage numbers. The inferred chain serializes the
  graph's waves; `dkify implement` enforces only declared `[needs:]`, so the wave-1 stages
  (S1, S2, S4) still run in parallel from their own branches.
- Every task carries its owning id: `[extends DKOSPLAT-60]`, `[extends DKOSPLAT-77b]`,
  `[extends 010:T133]`, `[extends plan-480]`, `[extends 011:T230]`, `[closes #483]`, ….
- Exit-gate tasks come **last** in each phase.
- `docs/releases-3.0.md` tasks are **append-only** — one entry per stage, no version bump
  (FR-008). If the stage merges after the 3.0.0 tag the entry moves to the next release's
  notes instead.
- `/dk-stage init` maps Phase N to Stage N one to one. Exit-gate type is `runtime-green`,
  except the Stage 4 live half (T075) and the Stage 7 DK-OS half (T076), which are explicit
  unchecked boxes and never reported as passes.
- **Red first** (SC-001): a phase's first test task runs its planted violation against
  `origin/main` and quotes the failure in the PR before any source change.
- Every stage's PR also runs `.dk/.venv/bin/pytest -q`, `.dk/scripts/check-frozen-schemas.py`
  (`[FROZN]`), `dkify tag check --severity error` and `dkify upgrade --check` (FR-005, FR-007).
- New files and tests carry the tags that govern them (`[NOLOG]`, `[FROZN]`, and `[ATTRB]`
  from Stage 5 on) — FR-010.

---

## Phase 1 — [DKOSPLAT-60] `/dk-plane`: stage = one work item; merged → Verifying, never Done

*Wave 1 · due 2026-10-01 · PR `[DKOSPLAT-60] feat(plane): …` · FR-011–FR-020, US-1–US-4, SC-003, SC-004.
All Plane-client files are the vendored client under `templates/scaffold-orchestrate/`; no new
Plane surface lands in dkify core (#441).*

- [ ] T001 [US1] [kind:setup] [extends DKOSPLAT-60] CI first (L038, FR-020): install `templates/scaffold-orchestrate[dev]` and run `templates/scaffold-orchestrate/tests` on `pull_request` in shard 1; confirm the suite is green on the unchanged tree and quote the baseline — `.github/workflows/ci.yml`, `templates/scaffold-orchestrate/pyproject.toml`
- [ ] T002 [US2] [needs:T001] [extends DKOSPLAT-60] Red first: write the Done-guard planted violation — a completed-group state payload through move, handover, lifecycle, populate and push must raise and issue zero HTTP calls on the fake client, in both the groups-present and groups-absent variants; quote it failing on `origin/main` — `templates/scaffold-orchestrate/tests/test_done_guard.py`
- [ ] T003 [US2] [needs:T002] [extends DKOSPLAT-60] Resolve completed states by group with a name fallback (`schema._map_states` → `completed_ids`, R3), add `DoneStateRefused(ConfigError)` naming the validator as the only writer of Done, and check it in `_guarded_write` before `fn()` runs (FR-013, FR-014) — `templates/scaffold-orchestrate/plane/schema.py`, `templates/scaffold-orchestrate/plane/errors.py`, `templates/scaffold-orchestrate/plane/client.py`, `templates/scaffold-orchestrate/tests/test_schema.py`, `templates/scaffold-orchestrate/tests/test_done_guard.py`
- [ ] T004 [US2] [needs:T003] [extends DKOSPLAT-60] Validate the dry-run plan against the Done guard, so a manifest that asks for `state: Done` fails `push --dry-run` loudly — `templates/scaffold-orchestrate/plane/sync/plan.py`, `templates/scaffold-orchestrate/tests/test_sync.py`
- [ ] T005 [US2] [needs:T003] [extends DKOSPLAT-60] Add the Verifying state: a `STATE_CANDIDATES["verifying"]` row, `require_writable` requires only `todo`/`doing`, `diff._state_id_for` and `generate._STATE` map closed stages and ticked tasks to `verifying`, and the `dk:verifying` label is the fallback when the project has no such state (R4, FR-013) — `templates/scaffold-orchestrate/plane/schema.py`, `templates/scaffold-orchestrate/plane/sync/diff.py`, `templates/scaffold-orchestrate/plane/sync/generate.py`, `templates/scaffold-orchestrate/tests/test_schema.py`, `templates/scaffold-orchestrate/tests/test_sync.py`, `templates/scaffold-orchestrate/tests/test_generate.py`
- [ ] T006 [US1] [needs:T001] [extends DKOSPLAT-60] Stage view: `artifacts.load_stage_view()` reads `dkify feature verify F --json` (task ranges, closure) and falls back to `stage-status.md` headings on any non-zero exit or missing binary — including an older dkify without `feature verify`, which the test names — reporting `closure_source` and the source used (R5, FR-012); rewrite the module docstring to state the stage = work-item model — `templates/scaffold-orchestrate/plane/local/artifacts.py`, `templates/scaffold-orchestrate/tests/test_stage_items.py`
- [ ] T007 [US1] [needs:T005,T006] [extends DKOSPLAT-60] Planner: `build_plan` emits one stage work item per stage (`stage:F/<n>`, parented to the epic, named `F · Stage <n> — <title>`), parents each task to its stage item, is idempotent by `local_ref`, and honours `stage_items: create | link-only` by listing unlinked stages as `unmapped` (FR-011, FR-016) — `templates/scaffold-orchestrate/plane/sync/plan.py`, `templates/scaffold-orchestrate/tests/test_stage_items.py`
- [ ] T008 [US3] [needs:T007] [extends DKOSPLAT-60] Verbs: `plane-cli link stage:F/<n> <PROJECT-seq>` upserts the maptable by identifier and sequence id; `plane-cli ref` prints `<PROJECT>-<sequence_id>` from the API (`list_work_items` requests `sequence_id`); `/dk-plane run` titles PRs `[<ref>] …` and `reconcile` moves merged items to Verifying and drops `dk:in-flight` (FR-015, FR-016) — `templates/scaffold-orchestrate/plane/cli.py`, `templates/scaffold-orchestrate/plane/client.py`, `templates/scaffold-orchestrate/tests/test_cli.py`, `templates/scaffold-orchestrate/tests/test_stage_items.py`
- [ ] T009 [US4] [needs:T005] [extends DKOSPLAT-60] Remove the synthetic cycle: drop `DEFAULT_CYCLE` and the `delivery` cycle; `generate.py` emits cycles only when a source repo declares them (FR-017), and `generate_manifest` emits one stage work item per stage when the source repo has a `stage-status.md` (US-4) — `templates/scaffold-orchestrate/plane/sync/generate.py`, `templates/scaffold-orchestrate/tests/test_generate.py`
- [ ] T010 [US4] [needs:T009] [extends DKOSPLAT-60] Config: `init.py` defaults `stage_maps_to: work_item`, `stage_items: create` and the verifying label/state; `_ensure_plane_block` migrates the unedited `cycle` default to `work_item` and reports it, warning on any other value; `plane-cli doctor` reports `stage_maps_to: cycle` as unsupported; run `.dk/.venv/bin/dkify upgrade` to rewrite this repo's config (FR-018) — `src/dkify/scaffold/init.py`, `src/dkify/scaffold/upgrade_steps.py`, `templates/scaffold-orchestrate/plane/cli.py`, `.dk/config.yaml`, `.dk/manifest.json`, `tests/test_plane.py`, `templates/scaffold-orchestrate/tests/test_cli.py`
- [ ] T011 [P] [US4] [docs] [needs:T008,T009] [extends DKOSPLAT-60] Prose: replace every stage→cycle statement with the new model — merged → Verifying, `[<ref>]` PR titles, validator-only Done — and prove SC-003 with a grep over `templates/` and `src/` that finds zero; regenerate agent surfaces with `dkify upgrade` (FR-019) — `templates/commands/dk-plane.md`, `templates/scaffold/plane.md`, `.claude/commands/dk-plane.md`, `.dk/manifest.json`
- [ ] T012 [P] [docs] [needs:T010] [extends DKOSPLAT-60] Append-only: one release-ledger entry for DKOSPLAT-60 (no version bump) — `docs/releases-3.0.md`
- [ ] T013 [US1] [US2] [needs:T004,T007,T008,T010,T011] [intent:verify] [extends DKOSPLAT-60] **Exit gate**: `test_done_guard.py` red on `origin/main`, green after (both group variants, zero HTTP calls); the `stage_maps_to: cycle` doctor fixture; a 3-stage fixture `push --dry-run --json` shows 3 stage items with correct parents, 0 cycles, 0 Done-group states (SC-004); create the ad-hoc plan with `## Exit gate (DKOSPLAT-60)` and tick it; `dkify upgrade --check` clean — `.dk/plans/2026-09-28-dkosplat-60-plane-stage-work-item.md`, `templates/scaffold-orchestrate/tests/test_done_guard.py`, `templates/scaffold-orchestrate/tests/test_stage_items.py`

## Phase 5 — [DKOSPLAT-61] Attribution enforced at construction, `commit-msg` hook and CI

*Wave 2, after Stage 1 · due 2026-10-09 · PR `[DKOSPLAT-61] feat(011): … — T230/T231` ·
FR-040–FR-047, US-14–US-17, SC-008. Owning ids: 011 T230–T233; #438. New tag `[ATTRB]`.*

- [ ] T049 [US14] [needs:T013] [extends 011:T232] Red first: a planted `Co-authored-by: Claude Opus 5 <noreply@anthropic.com>` committed through `gitops.commit` survives on `origin/main`; quote it — `tests/test_attribution_enforce.py`
- [ ] T050 [US14] [needs:T049] [extends 011:T230] Finalizer: `attribution.finalize_message(message, root) -> (str, list[str])`, pure (R9) — strips banned phrases from the trailer block only, warns on body matches, leaves exactly one configured trailer (squash of six → one), reads only from `attribution.load()`/`banned_phrases()`, identity under `mode: none`; parity test against `git interpret-trailers --parse` on shared fixtures (FR-040) — `src/dkify/attribution.py`, `tests/test_attribution.py`
- [ ] T051 [US14] [needs:T050] [extends 011:T230] Construction sites (all six, `contracts/attribution-enforcement.md`): `gitops.commit`, `save_attempt`, `merge`; the remote worker's raw `git commit`; project bootstrap; the mesh git backend's `git_commit_push` — each prints the warnings to stderr naming the phrase and `.dk/memory/attribution.md`; SC-008's grep shows a caller in each (FR-041) — `src/dkify/pipeline/gitops.py`, `src/dkify/execution/worker.py`, `src/dkify/project_cli.py`, `src/dkify/mesh/backends/git.py`, `tests/test_attribution_enforce.py`, `tests/test_execution_worker.py`, `tests/test_project_cli.py`, `tests/test_mesh_backends.py`
- [ ] T052 [US16] [needs:T050] [extends 011:T231] Verb (new): `dkify attribution check --range A..B | --pr-body-file F | --commit-msg FILE --fix | --ci` — exit 1 naming SHA, line and rule file; exit 2 on an unresolvable ref or missing file, never 0; `--ci` derives `origin/$GITHUB_BASE_REF..HEAD` + PR body on `pull_request` and `before..after` on `push`, all-zero `before` without a base → 2; outside CI (`GITHUB_EVENT_NAME` unset) it falls back to `${DK_BASE_REF:-origin/main}..HEAD`, so a local `dkify tag check` with ATTRB active does not exit 2 (R11, D042, clarification Q5, FR-042, FR-044); register beside `tag_app` — `src/dkify/attribution_cli.py`, `src/dkify/cli.py`, `tests/test_attribution_cli.py`
- [ ] T053 [US15] [needs:T052] [extends 011:T230] Hook (new module, R10): render a manifest-tracked `.dk/hooks/commit-msg` that runs `dkify attribution check --commit-msg "$1" --fix` (dkify absent → one stderr line, exit 0); install the shim in `$(git rev-parse --git-path hooks)` only when no hook manager is present (`core.hooksPath`, `.husky/`, `lefthook.yml`, a foreign `commit-msg`), otherwise print the one line to add; correct in linked worktrees; wired into init and upgrade; regenerate this repo with `dkify upgrade` (FR-043) — `src/dkify/scaffold/hooks.py`, `src/dkify/scaffold/init.py`, `src/dkify/scaffold/upgrade_steps.py`, `.dk/hooks/commit-msg`, `.dk/manifest.json`, `tests/test_scaffold_hooks.py`
- [ ] T054 [US16] [needs:T052] [extends 011:T231] Tag and CI: `ATTRB` active in `.dk/tags.yaml` running `dkify attribution check --ci`, available but inactive in the scaffold catalog; `ci.yml` fetches the base ref before `tag check`; the `github-ci.yml` template carries the same fetch (FR-044, A-007) — `.dk/tags.yaml`, `templates/scaffold/tags.yaml`, `.github/workflows/ci.yml`, `templates/scaffold/github-ci.yml`, `tests/test_tags.py`
- [ ] T055 [US17] [needs:T050] [extends 011:T230] [closes #438] Repo-policy detector: `_bans` stops reading requirement phrasing ("keep Co-authored-by trailers", "do not strip co-author trailers") as bans (#438.1); `_checks` follows workflow `run:` scripts one level (#438.3); the edited-§6 warning prints once (`warned` in the manifest row) and names the real remedy (#438.2) (FR-046) — `src/dkify/attribution_policy.py`, `src/dkify/scaffold/upgrade_steps.py`, `tests/test_init_existing_repo.py`, `tests/test_upgrade_steps.py`
- [ ] T056 [US17] [needs:T053] [extends 011:T230] Doctor `DK065` `attribution` (reserved, FR-009): malformed rule file, an identity line with more than one backticked value, hook not installed or shadowed by a hook manager (FR-047) — `src/dkify/doctor_checks/agents.py`, `src/dkify/doctor_checks/__init__.py`, `src/dkify/doctor.py`, `tests/test_doctor.py`
- [ ] T057 [US16] [needs:T051,T052,T053] [extends 011:T233] `attribution: none` disables all three layers — the hook is a no-op, construction adds no trailer, the check passes any trailer (FR-045) — `tests/test_attribution_enforce.py`
- [ ] T058 [P] [docs] [needs:T054] [extends 011:T230] Append-only: one release-ledger entry for DKOSPLAT-61 (no version bump), stating the scaffold backstop is best-effort until DKOSPLAT-50 (A-007) and recommending `PR_BODY` squash messages (A-008) — `docs/releases-3.0.md`
- [ ] T059 [US14] [US15] [US16] [needs:T051,T053,T054,T055,T056,T057] [intent:verify] [extends 011:T232] [extends 011:T233] **Exit gate**: `tests/test_attribution_enforce.py` — (a) construction strips, (b) the installed hook strips, (c) `--no-verify` then `check` exits 1, (d) a PR body with `🤖 Generated with [Claude Code]` exits 1, plus a missing base ref exits 2 and the positive control; red on `origin/main`, green after; write the gate line under 011 Phase 4 and tick T230–T233; `dkify upgrade --check` clean — `tests/test_attribution_enforce.py`, `.dk/specs/011-identity-and-attribution/tasks.md`

## Phase 2 — [DKOSPLAT-77] Stage closure from recorded evidence (part 1 of 3)

*Wave 1 · PR `[DKOSPLAT-77] feat(stage): … (part 1 of 3)` · FR-021–FR-027, US-5, US-6, SC-005.
`closed` stays mark-based (clarification Q1, R2); v1 output is byte-identical (FR-024).*

- [x] T014 [US6] [extends DKOSPLAT-77b] Byte-identity first (FR-024): pin `dk.stage-status.v1` output for every existing stage-status fixture before any parser change — `tests/test_feature_sync.py`
- [x] T015 [US6] [needs:T014] [extends DKOSPLAT-77b] Red first: write the closure planted violation against a real `git init` fixture repo in `tmp_path` (a `main` SHA with `success` → verified, exit 0; a side-branch SHA or `failure` → contradicted, exit 1; ✅ with no evidence → claimed, exit 1 under `--strict`); quote it failing on `origin/main` from a scratch worktree — `tests/test_stage_evidence.py`
- [x] T016 [US6] [needs:T015] [extends DKOSPLAT-77b] Parser: `_CLOSED_BY` regex, `StageEvidence`, `Stage.evidence`; `Stage.closed` is unchanged (still the ✅ mark, FR-024) — `src/dkify/pipeline/stage.py`, `tests/test_stage_evidence.py`, `tests/test_feature_sync.py`
- [x] T017 [US6] [needs:T016] [extends DKOSPLAT-77b] Judge (new module): default branch as `origin/HEAD` falling back to `main` (R6), `git cat-file -e`, `is_ancestor`, the closure table from data-model.md (✅ without evidence → claimed; missing object → unverifiable with a `git fetch` remedy; off-branch or non-success → contradicted; no ✅ → open, evidence still reported), `closure_reason` (FR-022) — `src/dkify/stage_evidence.py`, `tests/test_stage_evidence.py`
- [x] T018 [US6] [needs:T017] [extends DKOSPLAT-77b] v2 view and schema: `Stage.closure`/`verified`, `to_dict_v2` (every v1 field including `task_ids`, plus closure and evidence), `stage_status_schema(version=1|2)`, register `dk.stage-status.v2` in `EXPORTS` (R1), generate the schema with `python -m dkify.schemas`, dual-validate real `to_dict_v2()` output (FR-025) — `src/dkify/pipeline/stage.py`, `src/dkify/feature_sync.py`, `src/dkify/schemas/__init__.py`, `schemas/dk.stage-status.v2.json`, `tests/test_schemas.py`
- [x] T019 [US5] [needs:T016] [extends DKOSPLAT-77b] Writer: `write_evidence(feature_dir, stage, evidence)` touches only that stage's section and keeps exactly one `**Closed by**:` line — the same SHA and conclusion is a no-op, different evidence replaces the line and prints the replaced line on stderr (clarification Q2); a byte test checks the rest of the file is unchanged (FR-021) — `src/dkify/pipeline/stage.py`, `tests/test_stage_evidence.py`
- [x] T020 [US5] [needs:T017] [extends DKOSPLAT-77b] Sources: `gh` (PATH-shimmed in tests), the Actions environment (`--sha HEAD` + `--ci-conclusion`), and manual (`--sha --ci-url --ci-conclusion`, marked `source: manual`); each with a 30 s timeout; no source available → exit 2 naming the remedy and writing nothing; `--workflow` selects the run when several ran (A-003) — `src/dkify/stage_evidence.py`, `tests/test_stage_evidence.py`
- [x] T021 [US5] [US6] [needs:T018,T019,T020] [extends DKOSPLAT-77b] Verbs: `dkify feature evidence F --stage N (--pr N | --sha S [--ci-url U --ci-conclusion C])` and `dkify feature verify [F] [--strict] [--json]` per `contracts/feature-cli.md` — `--strict` exits 1 on claimed, unverifiable or contradicted and names the stage and reason; `--json` emits `dk.stage-status.v2` (FR-021, FR-023) — `src/dkify/feature_cli.py`, `tests/test_feature_cli.py`
- [x] T022 [P] [US5] [needs:T021] [extends DKOSPLAT-77b] Command body and templates: `/dk-stage close` calls `dkify feature evidence` and refuses to write ✅ on a non-zero exit unless `--no-evidence` is given; the stage templates show the `**Closed by**:` format; regenerate agent surfaces with `dkify upgrade` (FR-026) — `templates/commands/dk-stage.md`, `templates/scaffold/stage-status-template.md`, `templates/scaffold/example-stage-status.md`, `.claude/commands/dk-stage.md`, `.dk/manifest.json`, `tests/test_feature_sync.py`
- [ ] T023 [US1] [needs:T001,T006,T021] [extends DKOSPLAT-77b] Plane contract test (FR-027): feed real `dkify feature verify --json` output into `artifacts.load_stage_view` and assert it reads task ids and closure. Ships with whichever of Stage 1 and Stage 2 merges second: it needs T001 (CI runs the orchestrate tests) and T006 (`load_stage_view`) from Stage 1 and T021 from Stage 2, so it is not part of either stage's exit gate and is deferred in `stage-status.md` until both have merged — `templates/scaffold-orchestrate/tests/test_stage_view_contract.py`
- [x] T024 [P] [US6] [needs:T021] [intent:verify] [extends DKOSPLAT-77b] Dogfood (SC-005): run `.dk/.venv/bin/dkify feature verify --strict` over this repo's own specs and quote the list of `claimed` stages in the addendum plan; backfill nothing that cannot be proven (A-011) — `.dk/plans/2026-09-28-dkosplat-77b-stage-evidence.md`
- [x] T025 [P] [docs] [needs:T021] [extends DKOSPLAT-77b] Append-only: one release-ledger entry for DKOSPLAT-77 part 1 of 3 (no version bump) — `docs/releases-3.0.md`
- [x] T026 [US5] [US6] [needs:T021,T022,T024] [intent:verify] [extends DKOSPLAT-77b] **Exit gate**: `tests/test_stage_evidence.py` red on the base (`release/3.0`, then at `5ca9863`), green after; v1 byte-identity green; `test_schemas.py` dual validation green; write `## Exit gate (DKOSPLAT-77b)` into the addendum plan and tick it; `dkify upgrade --check` clean — `.dk/plans/2026-09-28-dkosplat-77b-stage-evidence.md`, `tests/test_stage_evidence.py`
  - Note (2026-10-05): the `.env.example` / `!.env.example` part of this gate's `upgrade --check` fix was moved to dkify #540 (DKOSPLAT-97), which carries the same change plus a CI guard; removed here to avoid a duplicate. Until #540 merges, `upgrade --check` on this branch reports the known `+ .env.example` drift, as on `release/3.0`.

## Phase 4 — [DKOSPLAT-75] Run sync neither loses nor mis-states a run

*Wave 1 · PR `[DKOSPLAT-75] fix(sync): … — #483` · FR-035–FR-039, US-11–US-13, SC-007.
Owning file: `.dk/plans/2026-09-28-480-dkos-run-sync.md`, new "Follow-ups (DKOSPLAT-75)" section.*

- [ ] T038 [US11] [US12] [extends plan-480] [closes #483] [closes #484] Red first: X→Y→X convergence against the loopback stub, and a >5 s `BEGIN IMMEDIATE` lock held by a second process during `save`; quote both failing on `origin/main`; add the "Follow-ups (DKOSPLAT-75)" section — `tests/test_operational_sync.py`, `.dk/plans/2026-09-28-480-dkos-run-sync.md`
- [ ] T039 [US11] [needs:T038] [extends plan-480] [closes #483] Stub: Feature upsert on a `content_hash` change, so the stub converges like DK-OS (FR-038) — `tests/dkos_run_sync_stub.py`, `tests/test_operational_sync.py`
- [ ] T040 [US11] [needs:T038] [extends plan-480] [closes #483] Key: `envelope(recurrence=)` where 0 keeps every existing key (R8, A-005); pin every existing key in `v1.json` byte for byte — `src/dkify/run_sync.py`, `tests/test_run_sync.py`, `tests/test_dkos_run_sync_contract.py`
- [ ] T041 [US11] [needs:T039,T040] [extends plan-480] [closes #483] Dedupe: `_already_queued` becomes tri-state and `enqueue` re-envelopes with the recurrence count when a state recurs after a different accepted one; an identical re-save with no intervening accepted state is deduplicated (FR-035) — `src/dkify/operational_sync.py`, `tests/test_operational_sync.py`
- [ ] T042 [US12] [needs:T041] [extends plan-480] [closes #484] Recovery: `enqueue(Run | Mapping)`, `recover(root)` called first in `sync` for every ended, non-dry-run ledger run without a sync row for the bound destination, `recovered: N` in the report; idempotent (FR-036, `contracts/run-sync-recovery.md`) — `src/dkify/operational_sync.py`, `tests/test_operational_sync.py`
- [ ] T043 [P] [US12] [needs:T038] [extends plan-480] [closes #484] Save message: a failed export at save time keeps the local run and names `dkify runs sync` on stderr, printing the exception class only (`[NOLOG]`, FR-037) — `src/dkify/ledger/store.py`, `tests/test_operational_sync.py`
- [ ] T044 [US11] [needs:T041] [extends plan-480] Contract fixture: regenerate the recurrence interaction with `DKIFY_REGENERATE_CONTRACT_FIXTURES=1`, review it, document it in the README; every existing interaction's keys unchanged (FR-038) — `fixtures/contracts/dkos-run-sync/v1.json`, `fixtures/contracts/dkos-run-sync/README.md`, `tests/test_dkos_run_sync_contract.py`
- [ ] T045 [US13] [needs:T042] [extends plan-480] Live recorder (opt-in, new): refuses unless `DK_API_BASE` is staging; records (a) accepted, (b) replayed, (c) `idempotency_key_reused` and the held list; redacts the bearer (`[NOLOG]`); the README row names date, DK-OS image SHA and dkify version (FR-039) — `scripts/record-dkos-run-sync-live.py`, `fixtures/contracts/dkos-run-sync/README.md`, `tests/test_dkos_run_sync_live_fixture.py`
- [ ] T046 [US13] [needs:T045] [extends plan-480] Offline recording test: validates shape, staging host, (b) and (c), and the redaction; **skips with a named reason** until the recording is committed — the skip is reported, never counted as a pass — `tests/test_dkos_run_sync_live_fixture.py`
- [ ] T047 [P] [docs] [needs:T042] [extends plan-480] Append-only: one release-ledger entry for DKOSPLAT-75 (no version bump) — `docs/releases-3.0.md`
- [ ] T048 [US11] [US12] [needs:T042,T043,T044,T046] [intent:verify] [extends plan-480] [closes #483] [closes #484] **Exit gate**: both red tests green; negative controls — a monkeypatched `envelope` without the counter makes the X→Y→X test fail, and a recovery pass that skips `superseded` makes the #484 test fail; write `## Exit gate (DKOSPLAT-75)` into plan-480 with the live half as an unchecked box (T075) — `.dk/plans/2026-09-28-480-dkos-run-sync.md`, `tests/test_operational_sync.py`

## Phase 3 — [DKOSPLAT-77] Plan gate judges code edits by this work's plan (part 2 of 3)

*Wave 2, after Stage 2 · PR `[DKOSPLAT-77] feat(010): … — T133 (part 2 of 3)` · FR-028–FR-034,
US-8–US-10, SC-006. Owning ids: 010 T133–T136 under "Phase 4 — The plan hook".*

- [ ] T027 [US9] [needs:T026] [extends 010:T133] Red first: scenario 3 of `contracts/plan-before-edit-hook.md` — branch `fix/foo`, an old plan on the default branch, none on this branch, an edit to `src/x.py` — must block; quote it exiting 0 on `origin/main`; add 010 T133–T136 under the plan-hook heading — `tests/test_plan_hook.py`, `.dk/specs/010-runtime-split/tasks.md`
- [ ] T028 [US8] [needs:T026] [extends 010:T134] `dkify feature context --json [--task T]` (R7): resolves the feature with the MCP `feature_context` rules (explicit `DK_FEATURE`, `feature/<name>` branch whose dir exists, the only spec dir — never "latest") and returns the task's declared paths from the one declared-output parser in `graph/build.py` (FR-006, FR-031) — `src/dkify/feature_cli.py`, `tests/test_feature_cli.py`
- [ ] T029 [US8] [US9] [needs:T027,T028] [extends 010:T134] Hook body: resolve the feature in bash and git, never Python, on the common path (R7) — `$DK_FEATURE` if its dir exists, else `feature/<name>` from the current branch if `.dk/specs/<name>` exists, else the only spec dir, else none; never "latest". `dkify feature context` is called only when `DK_TASK_ID` is set (T031). With a feature, a code edit needs its `plan.md`; without one, it needs a `.dk/plans/*.md` (not README) or `.dk/bugs/*/report.md` added or changed against the merge-base, or untracked (A-004); a block names the missing plan path and the command that creates it; no git or no dkify → previous behaviour with one stderr line; spec-path behaviour (010 T130) unchanged; regenerate the rendered hook with `dkify upgrade` (FR-028–FR-030) — `src/dkify/agents/claude.py`, `.claude/hooks/plan-before-edit.sh`, `.dk/manifest.json`, `tests/test_plan_hook.py`
- [ ] T030 [US8] [needs:T029] [extends 010:T134] Parity test: the hook's `DK_PLAN_HOOK_RESOLVE_ONLY=1` against `feature_context` for requested, branch, only and latest (latest → none) — `tests/test_plan_hook.py`
- [ ] T031 [US10] [needs:T029] [extends 010:T135] Task scope warning: with `DK_TASK_ID` set, an edit outside the task's declared outputs is allowed with a warning naming the task and its paths; a task that declares no outputs gets one stderr note and no warning (clarification Q4) — `src/dkify/agents/claude.py`, `.claude/hooks/plan-before-edit.sh`, `.dk/manifest.json`, `tests/test_plan_hook.py`
- [ ] T032 [US10] [needs:T028] [extends 010:T135] Agent env: `dkify implement` passes `DK_FEATURE`/`DK_TASK_ID` to task agents through `child_environment(overrides)`, reusing the values at `implement.py:1524` (the gate env); the agent env is built in `runtime/invoke.py` (`child_environment(argv.env)`, ~L341), and `run_headless` takes no env argument today, so the overrides are threaded through it (FR-031) — `src/dkify/pipeline/implement.py`, `src/dkify/runtime/invoke.py`, `tests/test_implement_engine.py`
- [ ] T033 [P] [US10] [needs:T029] [extends 010:T135] Context line: `_discipline_lines` states the code-path rule truthfully (the active feature's plan, or a plan added on this branch); regenerate the context copies with `dkify upgrade` (FR-032) — `src/dkify/scaffold/context.py`, `tests/test_context.py`, `AGENTS.md`, `.goosehints`, `.dk/manifest.json`
- [ ] T034 [US8] [needs:T029] [extends 010:T135] Upgrade behaviour (FR-033): an rc3 scaffold fixture reports the hook as updated; a hand-edited copy is left alone; the rendered hook in this repo equals its constant (`test_every_scaffolded_hook_on_disk_matches_the_constant_it_renders_from`) — `tests/test_plan_hook.py`, `tests/test_upgrade.py`
- [ ] T035 [P] [needs:T031] [intent:verify] [extends 010:T135] Timing (FR-034): 20 hook runs on this repo, p95 < 300 ms, quoted in the PR — `tests/test_plan_hook.py`
- [ ] T036 [P] [docs] [needs:T033] [extends 010:T135] Append-only: one release-ledger entry for DKOSPLAT-77 part 2 of 3, including the dogfood note that this repo's `feat/…` branches need `DK_FEATURE` or `dkify implement` — `docs/releases-3.0.md`
- [ ] T037 [US8] [US9] [needs:T030,T031,T032,T033,T034,T035] [intent:verify] [extends 010:T136] **Exit gate**: `test_a_code_edit_on_a_branch_without_its_own_plan_blocks` (planted violation, 0 on `origin/main` → 1 after) and its control (scenario 4); rewrite `test_outside_dk_specs_the_project_wide_check_still_applies` to scenarios 3 and 4; the PR quotes the hook run on its own branch (L025); tick 010 T133–T136 with T136 as the gate line; `dkify upgrade --check` clean — `tests/test_plan_hook.py`, `.dk/specs/010-runtime-split/tasks.md`

## Phase 7 — [DKOSPLAT-77] Negotiated `dk.run.sync.v3` wire, dkify side (part 3 of 3)

*Wave 2, after Stages 2 and 4 · PR `[DKOSPLAT-77] feat(sync): … v3 (part 3 of 3)` — the last of the
Stage 2/3/7 PRs to merge moves DKOSPLAT-77 (FR-001) · FR-054, FR-055, US-7.*

- [ ] T070 [US7] [needs:T026,T048] [extends DKOSPLAT-77b] Byte-identity first: every non-v3 binding's envelope matches today's `dk.run.sync.v2` fixture — `tests/test_run_sync.py`
- [ ] T071 [US7] [needs:T070] [extends DKOSPLAT-77b] Wire: `_WIRE[3]`, `sync_schema(3)`, register `dk.run.sync.v3` in `EXPORTS`, generate `schemas/dk.run.sync.v3.json` from code; not added to `PINNED` (FR-055) — `src/dkify/run_sync.py`, `src/dkify/schemas/__init__.py`, `schemas/dk.run.sync.v3.json`, `tests/test_run_sync.py`, `tests/test_schemas.py`
- [ ] T072 [US7] [needs:T071] [extends DKOSPLAT-77b] Negotiation: `run_sync_schema` returns v3 only when the binding's recorded capabilities list it; `enqueue` builds the v3 `feature.stage_status` with `to_dict_v2` and it validates against `dk.stage-status.v2`; the dkify version stays only in `User-Agent` (FR-054) — `src/dkify/enrollment.py`, `src/dkify/operational_sync.py`, `tests/test_run_sync.py`, `tests/test_operational_sync.py`
- [ ] T073 [P] [docs] [needs:T072] [extends DKOSPLAT-77b] Append-only: one release-ledger entry for DKOSPLAT-77 part 3 of 3, naming `dkify mesh enroll` as the upgrade step for existing bindings — `docs/releases-3.0.md`
- [ ] T074 [US7] [needs:T072] [intent:verify] [extends DKOSPLAT-77b] **Exit gate**: `pytest tests/test_run_sync.py tests/test_schemas.py -k v3 -q` selects ≥ 1 test and is green; planted violation — monkeypatching `run_sync_schema` to v3 without the capability fails the byte-identity test; write the S7 block into the addendum plan with the DK-OS half and the `PINNED` addition as unchecked boxes (T076) — `.dk/plans/2026-09-28-dkosplat-77b-stage-evidence.md`, `tests/test_run_sync.py`

## Phase 6 — [DKOSPLAT-64] Context and memory say only what is true

*Wave 3, after Stages 3 and 5 · PR `[DKOSPLAT-64] fix(context): …` · FR-048–FR-053, US-18–US-22,
SC-009. Owning ids: 011 T244; #462, #461, #430.*

- [ ] T060 [US18] [needs:T037,T059] [closes #462] Red first: adopting a retained `memory/blockers.md` that appended `## T-B001` while main appended `## T090-B001` loses an entry on `origin/main`; quote it — `tests/test_memory_hygiene.py`
- [ ] T061 [US18] [needs:T060] [closes #462] `recover --adopt-file` three-way merges `.dk/specs/*/memory/*.md` with `git merge-file -p` (base = `<recovery.commit>^:<path>`, falling back to the merge-base; empty base when new in both); on overlap prints the conflict hunks, leaves the file unchanged, exits 1; other paths keep `shutil.copy2` (FR-048, A-009) — `src/dkify/implement_cli.py`, `tests/test_memory_hygiene.py`
- [ ] T062 [US19] [needs:T060] [closes #461] Blocker ids at task commit: newly defined headings that are unscoped or duplicate an id on the base are renumbered to `<task>-B<next>` by the `record_blockers` allocator and reported on stderr (FR-049, FR-006) — `src/dkify/pipeline/implement.py`, `tests/test_memory_hygiene.py`
- [ ] T063 [P] [US19] [needs:T062] [closes #461] Command body: `/dk-implement` step 6 tells agents to report blockers in the result payload and never allocate ids; regenerate agent surfaces with `dkify upgrade` — `templates/commands/dk-implement.md`, `.claude/commands/dk-implement.md`, `.dk/manifest.json`, `tests/test_memory_hygiene.py`
- [ ] T064 [US20] [needs:T060] [closes #430] Hand-edited block warning: record `block_sha256` in the manifest row and compare it to `sha256(_generated_block(on-disk text))`, so text outside the markers never triggers it (R12, FR-050) — `src/dkify/scaffold/manifest.py`, `src/dkify/scaffold/upgrade_steps.py`, `tests/test_upgrade.py`
- [ ] T065 [US20] [needs:T064] [closes #430] DK028: a symlinked context file whose resolved target carries the full pre-3.0 block is reported (warn); upgrade never writes through the link (FR-051) — `src/dkify/doctor_checks/agents.py`, `tests/test_claude_md_pointer.py`
- [ ] T066 [P] [US22] [needs:T060] [extends 011:T244] Rationale: add the squash-merge fact (the author field does not survive a squash; GitHub synthesizes `Co-authored-by:` from it; `--author` is the only lever) to both rule files, kept byte-identical; run the parser before and after and assert the template's `load()` returns the defaults (L036, FR-052) — `templates/scaffold/attribution.md`, `.dk/memory/attribution.md`, `.dk/manifest.json`, `tests/test_attribution.py`
- [ ] T067 [US21] [needs:T060] [extends 011:T244] Claims: `context.enforcement_claims(root, agents)` drives `_discipline_lines`/`_attribution_lines`; doctor `DK066` `context_claims` warns on each unbacked claim (hook wired and present, attribution doctor check registered, active tags with runnable `enforce`, configured agents) (FR-053, FR-009) — `src/dkify/scaffold/context.py`, `src/dkify/doctor_checks/agents.py`, `src/dkify/doctor_checks/__init__.py`, `src/dkify/doctor.py`, `tests/test_context_claims.py`, `tests/test_context.py`
- [ ] T068 [P] [docs] [needs:T067] [extends 011:T244] Append-only: one release-ledger entry for DKOSPLAT-64 (no version bump) — `docs/releases-3.0.md`
- [ ] T069 [US18] [US19] [US21] [needs:T061,T062,T063,T064,T065,T066,T067] [intent:verify] [extends 011:T244] [closes #462] [closes #461] [closes #430] **Exit gate**: planted violations — (i) a duplicate `B076` is renumbered, (ii) the hook unwired while its claim remains is reported, (iii) monkeypatched copy semantics fail the merge test; SC-009 zero unbacked claims on this repo, quoted; write the gate line into `011/tasks.md` after T244 and tick T244; `dkify upgrade --check` clean — `tests/test_memory_hygiene.py`, `tests/test_context_claims.py`, `.dk/specs/011-identity-and-attribution/tasks.md`

---

## Human-held and cross-repo halves (explicit unchecked boxes)

*These are not dkify code and are never reported as passes (SC-002). They carry IDs so the
exit-gate rows can point at them.*

- [ ] T075 [US13] [needs:T046] [intent:verify] [extends plan-480] **Operator, credential-held**: run `scripts/record-dkos-run-sync-live.py` against DK-OS staging with a `dkos:runs:write` credential, commit the redacted recording, and add its README row; `tests/test_dkos_run_sync_live_fixture.py` then runs instead of skipping. If `/v1/capabilities` still 404s authenticated, the recording covers bare-run envelopes and says so — `fixtures/contracts/dkos-run-sync/live-staging-2026-10.json`, `fixtures/contracts/dkos-run-sync/README.md`
- [ ] T076 [US7] [needs:T074] [intent:verify] [docs] [extends DKOSPLAT-77b] **Cross-repo (DK-OS)**: DK-OS advertises and consumes `dk.run.sync.v3`; once DK-OS pins it, add `dk.run.sync.v3` and `dk.stage-status.v2` to `PINNED` in a follow-up PR — `.dk/plans/2026-09-28-dkosplat-77b-stage-evidence.md`

---

## Dependencies & Execution Order

```
wave 1:  Phase 1 (S1, DKOSPLAT-60)   Phase 2 (S2, DKOSPLAT-77 B1)   Phase 4 (S4, DKOSPLAT-75)
wave 2:  Phase 5 (S5) ← T013         Phase 3 (S3) ← T026            Phase 7 (S7) ← T026 + T048
wave 3:  Phase 6 (S6) ← T037 + T059
```

Cross-phase edges (declared with `[needs:]` on each phase's first task):

| Edge | Why |
|---|---|
| T013 → T049 | S5 touches `init.py`, `upgrade_steps.py` and `ci.yml` after S1 (shared files) |
| T026 → T027, T028 | S3 extends `feature_cli.py` after S2 adds `evidence`/`verify` |
| T026 + T048 → T070 | S7 needs `to_dict_v2` (S2) and the recurrence-aware `enqueue` (S4) |
| T037 + T059 → T060 | S6 claims check reads the S3 hook and the S5 doctor check; both touch `context.py`, `doctor_checks/agents.py` |

| T001 + T006 → T023 | the FR-027 contract test reads S1's `load_stage_view` in S1's CI job; it ships with whichever of S1/S2 merges second and is outside both exit gates |

Functional dependencies with fallbacks (no wait for correctness): S1's stage view falls back to
headings until S2 lands (T006); S6's attribution claim is reported unbacked until S5 lands.

Within-phase order: red test → source → verbs/wiring → prose/ledger → exit gate.

**Critical paths**:
- By deadline: T001 → T002 → T003 → T005 → T007 → T008 → T013 (DKOSPLAT-60, 2026-10-01), then
  T049 → T050 → T052 → T053 → T056 → T059 (DKOSPLAT-61, 2026-10-09).
- By length: Phase 2 (T014 → T026) → Phase 3 (T027 → T037) → Phase 6 (T060 → T069).

**Parallel opportunities** (`[P]`, plus whole phases):
- Waves: Phases 1, 2, 4 run concurrently; then Phases 3, 5, 7; then Phase 6.
- Within phases: T011/T012; T022/T024/T025; T033/T035/T036; T043 alongside T039–T041; T047;
  T058; T063/T066/T068; T073. Sources sharing a file (e.g. T005 and T003 on `schema.py`) are
  ordered by `dkify graph`.
- Every `docs/releases-3.0.md` row conflicts with every other — they serialize by design
  (append-only, adjacent-line merges).

**Shared-file hot spots** (graph orders these): `.dk/manifest.json` (T010, T011, T022, T029,
T031, T033, T053, T063, T066); `src/dkify/scaffold/upgrade_steps.py` (T010, T053, T055, T064);
`src/dkify/doctor_checks/agents.py` (T056, T065, T067); `src/dkify/schemas/__init__.py`
(T018, T071); `.github/workflows/ci.yml` (T001, T054).

Open PR #488 (015 Stage 2) touches init/upgrade rendering: any stage touching those paths after
it merges rebases and regenerates with `dkify upgrade`, never hand-merges (FR-007).

## Implementation Strategy

- **One PR per phase** (FR-001), from its own `feat/030-s<N>-…` branch. After Stage 3 merges,
  work on those branches runs under `dkify implement` or with `DK_FEATURE=030-dkv3-fortnight`.
- **Order**: start Phases 1, 2, 4 now; Phase 1 first among them by deadline. Start Phase 5 the
  moment T013 merges; Phases 3 and 7 as their predecessors merge; Phase 6 last.
- **Schema consolidation**: the two schema tasks (T018, T071) each add one `EXPORTS` key and
  one generated file; no migration anywhere (the `operational_sync` table is reused).
- **Complexity per phase**: Phase 1 high (vendored client, 9 files, config migration);
  Phase 2 high (new module, new schema, git fixtures); Phase 3 medium-high (bash hook, parity,
  timing); Phase 4 medium (recovery, contract fixture); Phase 5 high (six call sites, hook
  install, CI verb); Phase 6 medium (four independent fixes + doctor rule); Phase 7 low.
- **Exit gates are runtime-green** except T075 and T076, which stay unchecked until their
  owners act.
