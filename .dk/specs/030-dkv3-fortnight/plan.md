# Implementation Plan: 030-dkv3-fortnight

**Branch**: `feature/030-dkv3-fortnight` (planning vehicle; each stage ships from its own `feat/030-s<N>-…` branch)
**Date**: 2026-09-28
**Spec**: [spec.md](spec.md) · **Research**: [research.md](research.md) · **Brief**: `briefs/00-dkv3-dkify.md`
**Plane**: DKOSPLAT-60, -77 (three stages), -75, -61, -64

## Summary

**Primary requirement**: make five claims dkify already makes mechanically true under the DK v3
definition of done (SHA on main + probe passes + planted violation fails; merged → Verifying,
only the validator sets Done). The work is seven PR-sized stages, one Plane move each.

**Technical approach**: extend, never respin. Every stage builds on the brief's verified reuse
map (re-checked against `HEAD` in research R0), adds new shapes as new schema-version files
beside the frozen ones, and ships its exit gate as a planted violation plus a positive control
in `tests/`, which `ci.yml` runs on `pull_request`. There is one of each piece of shared
machinery: one stage parser (`pipeline/stage.py`), one declared-output parser
(`graph/build.py`), one feature-resolution rule set (`mcp/tools.py`), one blocker allocator
(`record_blockers`), one attribution finalizer and one ban list.

Two corrections to the brief come from checking it against the code:

- The new schemas are registered in `dkify.schemas` `EXPORTS`, not in
  `scripts/generate_v2_contracts.py` (R1).
- `Stage.closed` stays mark-based, per clarification Q1 (R2).

## Technical Context

| Dimension | Value |
|---|---|
| Language/Version | Python ≥3.11 (CI 3.11, 3.13, 3.14); bash for the Claude hook and the git `commit-msg` hook |
| Primary Dependencies | Typer, Rich, PyYAML, `rfc8785` (existing). External CLIs: `git` (required), `gh` (optional; Stage 2 evidence). **No new Python dependencies.** |
| Storage | `.dk/specs/*/stage-status.md` (markdown); `.dk/dkify.sqlite` `operational_run_sync` (existing table, no migration); `.dk/manifest.json` (two optional keys); the vendored Plane client's maptable |
| Testing Framework | pytest ≥8, CliRunner, real git repos in `tmp_path`, `tests/dkos_run_sync_stub.py` loopback, a fake Plane client, `jsonschema` (dev) for dual validation |
| Target Platform | macOS and Linux dev machines; GitHub Actions; E2B remote runners (`python -m dkify.execution`, Stage 5 only) |
| Project Type | CLI (`dkify`) that scaffolds other repositories, plus a vendored Plane client |
| Performance Goals | plan hook p95 < 300 ms over 20 runs (FR-034); `finalize_message` is pure, with no subprocess on the commit path (R9) |
| Constraints | 4 pinned schemas byte-identical (`[FROZN]`); `dk.stage-status.v1` and `dk.run.sync.v2` output byte-identical; no secrets in any output or recording (`[NOLOG]`); no new Plane surface in core (#441); generated files regenerated with `dkify upgrade`, never hand-merged |
| Scale/Scope | 7 stages, 22 user stories, 55 FRs; ~25 source files, ~12 test files; 2 new schemas; 2 new doctor codes; 1 new tag |

## Constitution Check

`.dk/memory/constitution.md` is absent, so this check uses `.dk/memory/principles.md` and the
active tags.

| Gate | Status | Notes |
|---|---|---|
| Simple — no speculative code | PASS | Every "new" item maps to a genuine-gap row with a grep proof (brief). New public surface: 3 `feature` verbs, `attribution check`, `plane-cli link` and `ref`, one hook module. |
| Complete — every FR mapped to a component and a test | PASS | See *Traceability*. |
| Plan before code (rule 1) | PASS | This plan. Stage 3 makes the rule a gate for code. |
| Verify before done (rule 4) | PASS | Every stage has a red-first planted violation, a positive control and a probe that runs on `pull_request`. |
| Scaffold commits are clean (rule 7) | PASS | Regenerated files are committed inside the stage that changed their source, after `dkify upgrade`. No unrelated work is mixed in. |
| Attribution (rule 6) | PASS | Stage 5 enforces it. Every stage PR already follows `.dk/memory/attribution.md`. |
| `[FROZN]` | PASS | New shapes are new files (`dk.stage-status.v2`, `dk.run.sync.v3`); v3 joins `PINNED` only after DK-OS pins it. |
| `[NOLOG]` | PASS | Save-time stderr prints the exception class only; the recording redacts the bearer; `attribution check` prints names and emails only (public by design). |
| A probe's silence is not a pass (lesson 2026-09-27) | PASS | `-k v3` must select ≥ 1 test; `attribution check` exits 2 on a missing base; the evidence verb exits 2 on no CI run. |

## Requirement homes and exit gates

| Stage | Plane | PR title prefix | Exit-gate line written into | Owning ids ticked |
|---|---|---|---|---|
| 1 | DKOSPLAT-60 | `[DKOSPLAT-60] feat(plane): …` | `.dk/plans/2026-09-28-dkosplat-60-plane-stage-work-item.md` `## Exit gate (DKOSPLAT-60)` (created by Stage 1) | — |
| 2 | DKOSPLAT-77 (part 1 of 3) | `[DKOSPLAT-77] feat(stage): …` | `.dk/plans/2026-09-28-dkosplat-77b-stage-evidence.md` `## Exit gate (DKOSPLAT-77b)` (created by Stage 2) | — |
| 3 | DKOSPLAT-77 (part 2 of 3) | `[DKOSPLAT-77] feat(010): … — T133` | `.dk/specs/010-runtime-split/tasks.md` T136 | 010 T133–T136 |
| 4 | DKOSPLAT-75 | `[DKOSPLAT-75] fix(sync): … — #483` | `.dk/plans/2026-09-28-480-dkos-run-sync.md` `## Exit gate (DKOSPLAT-75)` | plan-480 follow-ups; `Closes #483`, `#484` |
| 5 | DKOSPLAT-61 | `[DKOSPLAT-61] feat(011): … — T230/T231` | `.dk/specs/011-identity-and-attribution/tasks.md` Phase 4 | 011 T230–T233 |
| 6 | DKOSPLAT-64 | `[DKOSPLAT-64] fix(context): …` | `011/tasks.md` after T244 | 011 T244; `Closes #462`, `#461`, `#430` |
| 7 | DKOSPLAT-77 (part 3 of 3) | `[DKOSPLAT-77] feat(sync): … v3` | the 77b addendum plan, S7 block | — |

## Project Structure (files each stage changes)

```
templates/scaffold-orchestrate/                     # Stage 1 — vendored Plane client (moves with #441)
├── plane/client.py          # _guarded_write: Done guard (DoneStateRefused); list_work_items requests sequence_id
├── plane/errors.py          # + DoneStateRefused(ConfigError)
├── plane/schema.py          # STATE_CANDIDATES["verifying"]; completed_ids by group, name fallback; require_writable drops "done"
├── plane/local/artifacts.py # load_stage_view(): `dkify feature verify F --json` → headings fallback; docstring states the model
├── plane/sync/plan.py       # stage work items + task parenting; stage_items link-only → unmapped
├── plane/sync/diff.py       # ticked → verifying
├── plane/sync/generate.py   # DEFAULT_CYCLE and "delivery" cycle removed; done-states → Verifying
├── plane/cli.py             # + `link`, `ref`; doctor: stage_maps_to cycle unsupported
└── tests/                   # test_stage_items.py (new), test_done_guard.py (new), test_schema/test_sync/test_generate extended
src/dkify/scaffold/init.py          # plane defaults: stage_maps_to work_item, stage_items create, verifying label/state
src/dkify/scaffold/upgrade_steps.py # _ensure_plane_block: migrate unedited `cycle` → work_item, report; warn on other values
templates/commands/dk-plane.md, templates/scaffold/plane.md   # the model; [<ref>] PR titles; merged → Verifying
.github/workflows/ci.yml            # install + run templates/scaffold-orchestrate/tests on pull_request (shard 1)

src/dkify/pipeline/stage.py         # Stage 2 — _CLOSED_BY, StageEvidence, Stage.evidence/closure/verified, to_dict_v2, write_evidence()
src/dkify/stage_evidence.py         # Stage 2 (new) — evidence sources (gh / actions / manual), default branch, closure judge
src/dkify/feature_sync.py           # stage_status_schema(version=1|2)
src/dkify/schemas/__init__.py       # EXPORTS += dk.stage-status.v2 (Stage 2), dk.run.sync.v3 (Stage 7)
src/dkify/feature_cli.py            # + evidence, verify (Stage 2); + context (Stage 3)
schemas/dk.stage-status.v2.json     # generated
templates/commands/dk-stage.md, templates/scaffold/{stage-status-template,example-stage-status}.md

src/dkify/agents/claude.py          # Stage 3 — PLAN_BEFORE_EDIT_HOOK: resolution + branch-plan rule + task warning
src/dkify/pipeline/implement.py     # Stage 3 — DK_FEATURE/DK_TASK_ID into the agent env via child_environment(overrides)
src/dkify/scaffold/context.py       # Stage 3 — truthful _discipline_lines; Stage 6 — enforcement_claims()
.dk/specs/010-runtime-split/tasks.md

src/dkify/run_sync.py               # Stage 4 — envelope(recurrence=); Stage 7 — _WIRE[3]
src/dkify/operational_sync.py       # Stage 4 — _already_queued tri-state, recover(), enqueue(Run|Mapping); Stage 7 — v3 build
src/dkify/ledger/store.py           # Stage 4 — save-time message names the remedy
tests/dkos_run_sync_stub.py, fixtures/contracts/dkos-run-sync/{v1.json,README.md,live-staging-<date>.json}
scripts/record-dkos-run-sync-live.py  # Stage 4 (new, opt-in)

src/dkify/attribution.py            # Stage 5 — finalize_message; Stage 6 — (none; the rule file only)
src/dkify/attribution_cli.py        # Stage 5 (new) — `dkify attribution check`
src/dkify/scaffold/hooks.py         # Stage 5 (new) — COMMIT_MSG_HOOK, install_commit_msg_shim(), hook-manager detection
src/dkify/{pipeline/gitops.py, execution/worker.py, project_cli.py, mesh/backends/git.py}   # finalizer call sites
src/dkify/attribution_policy.py     # #438.1 / #438.3
src/dkify/doctor_checks/{__init__,agents}.py  # attribution (Stage 5), context_claims + DK028 symlink (Stage 6)
.dk/tags.yaml, templates/scaffold/tags.yaml, templates/scaffold/github-ci.yml

src/dkify/implement_cli.py          # Stage 6 — recover --adopt-file 3-way merge for memory files
templates/commands/dk-implement.md  # Stage 6 — step 6: report blockers in the payload
templates/scaffold/attribution.md, .dk/memory/attribution.md  # Stage 6 — T244 rationale

src/dkify/enrollment.py             # Stage 7 — run_sync_schema: v3 when capabilities list it
schemas/dk.run.sync.v3.json         # generated
```

**File-map change from the brief** (keeps the waves parallel-safe):

- Stages 2 and 7 touch `src/dkify/schemas/__init__.py`, not `scripts/generate_v2_contracts.py`
  (R1). Each adds one key, so a rebase is at most an adjacent-line merge.
- Stage 5 adds `src/dkify/scaffold/hooks.py` (R10). No other stage touches it.

## Components by stage

Within a stage the components are listed in build order. Each stage's last components are its
exit gate: the planted violation, the positive control, and the gate line in the owning file.

### Stage 1 — DKOSPLAT-60 · `/dk-plane` stage = one work item (wave 1, due 2026-10-01)

1. **CI first** (L038): `ci.yml` installs `templates/scaffold-orchestrate[dev]` and runs its
   tests on shard 1. The suite must already be green before any change (baseline).
2. **Done guard**:
   - `schema._map_states` → `completed_ids` (by group, falling back to name, R3);
   - `DoneStateRefused`;
   - the check in `_guarded_write`, run before `fn()`;
   - dry-run plan validation.
3. **Verifying**: the `STATE_CANDIDATES` row; `diff._state_id_for` and `generate._STATE` map to
   `verifying`; `require_writable` requires only `todo`/`doing`; label fallback `dk:verifying`
   (R4).
4. **Stage view**: `artifacts.load_stage_view`, with the heading fallback and the report fields
   (R5).
5. **Planner**: stage items in `build_plan`, task parenting, `stage_items: link-only`,
   `unmapped`. Idempotent by `local_ref`.
6. **Verbs**: `link` (maptable upsert by identifier and sequence id), `ref`; `/dk-plane run`
   titles and `reconcile` move to Verifying and drop `dk:in-flight`.
7. **Remove the synthetic cycle**: `DEFAULT_CYCLE` goes; `generate.py` emits cycles only when
   they are declared.
8. **Config**:
   - `init.py` defaults;
   - `_ensure_plane_block` migrates the unedited `cycle`, reports it, and warns on any other
     value;
   - `plane-cli doctor` finding;
   - `dkify upgrade` rewrites this repo's `.dk/config.yaml:51`.
9. **Prose**: `dk-plane.md`, `scaffold/plane.md`, the `artifacts.py` docstring. The SC-003 grep
   finds 0.
10. **Exit gate**: `test_done_guard.py` (completed-group payload → refusal, zero HTTP calls on
    the fake client, both the groups-present and groups-absent variants); the
    `stage_maps_to: cycle` doctor fixture; a 3-stage fixture `push --dry-run --json` (SC-004);
    the ad-hoc plan with `## Exit gate (DKOSPLAT-60)`.

### Stage 2 — DKOSPLAT-77 part B phase 1 · stage closure from evidence (wave 1)

1. **Parser**: `_CLOSED_BY` regex, `StageEvidence`, `Stage.evidence`. `closed` is unchanged
   (R2). A v1 byte-identity test covers every existing fixture and is written **first**.
2. **Judge** (`stage_evidence.py`): default branch (R6), `cat-file -e`, `is_ancestor`, the
   closure table (data-model.md), `closure_reason`.
3. **v2 view and schema**: `to_dict_v2`, `stage_status_schema(2)`, registered in `EXPORTS`,
   `python -m dkify.schemas`, dual validation in `test_schemas.py`.
4. **Writer**: `write_evidence(feature_dir, stage, evidence)`. It touches only one stage
   section and keeps one line (replace, and print the old line). A byte test checks the rest of
   the file.
5. **Sources**: `gh`, `actions` and `manual`, each with a 30 s timeout and an exit 2 remedy
   (R6).
6. **Verbs**: `feature evidence` and `feature verify` (`contracts/feature-cli.md`).
7. **Command body and templates**: `/dk-stage close` calls `dkify feature evidence` and refuses
   ✅ on a non-zero exit unless `--no-evidence` is given. The templates show `**Closed by**:`.
8. **Plane contract test** (FR-027): feeds real `feature verify --json` into
   `artifacts.load_stage_view`. It lives in `templates/scaffold-orchestrate/tests/` and ships
   with whichever of Stages 1 and 2 merges second.
9. **Dogfood** (SC-005): `dkify feature verify --strict` on this repo's own specs. Quote the
   list of `claimed` stages, and do not backfill.
10. **Exit gate**: `tests/test_stage_evidence.py` with a real fixture git repo (a `main` SHA
    with `success` gives verified and exit 0; a side-branch SHA or `failure` gives contradicted
    and exit 1; ✅ with no evidence gives claimed and exit 1 under `--strict`); the 77b
    addendum plan with `## Exit gate (DKOSPLAT-77b)`.

### Stage 3 — DKOSPLAT-77 part A · plan before code, for code (wave 2, after Stage 2)

1. **Red test first**: scenario 3 (an old plan on the default branch, none on this branch, an
   edit to `src/x.py`) exits 0 on `origin/main` today. Quote it.
2. **Hook body**: resolution, the branch-plan rule, and the no-git/no-dkify fallback with one
   stderr line (R7, `contracts/plan-before-edit-hook.md`). Regenerate
   `.claude/hooks/plan-before-edit.sh` with `dkify upgrade`.
3. **Parity test**: the hook's `DK_PLAN_HOOK_RESOLVE_ONLY=1` against `feature_context` for
   requested, branch, only and latest (latest → none).
4. **`dkify feature context --json [--task T]`** (R7).
5. **Agent env**: `pipeline/implement.py` passes `DK_FEATURE`/`DK_TASK_ID` through
   `child_environment(overrides)` to the task agent, reusing the values at `implement.py:1524`.
6. **Context line**: `_discipline_lines` states the rule truthfully, and
   `tests/test_context.py` is updated.
7. **Upgrade behaviour** (FR-033): an rc3 scaffold fixture reports the hook as updated; a
   hand-edited copy is left alone.
8. **Timing** (FR-034): 20 runs, p95 < 300 ms, quoted.
9. **Exit gate**: `test_a_code_edit_on_a_branch_without_its_own_plan_blocks` (planted
   violation) and its control (scenario 4); `test_outside_dk_specs_the_project_wide_check_still_applies`
   rewritten to scenarios 3 and 4; 010 T133–T136 added and ticked, with T136 as the gate line.
   The PR quotes the hook run on its own branch (L025), and shows the dogfood note that this
   repo's `feat/…` branches need `DK_FEATURE` or `dkify implement`.

### Stage 4 — DKOSPLAT-75 · run sync neither loses nor mis-states a run (wave 1)

1. **Red tests first**: X→Y→X convergence against the stub, and a > 5 s lock during `save` in
   a second process (`BEGIN IMMEDIATE`). Both fail on `origin/main`.
2. **Stub**: Feature upsert on a `content_hash` change.
3. **Key**: `envelope(recurrence=)`, where 0 keeps every key (R8). A test pins every existing
   key in `v1.json` byte for byte.
4. **Dedupe**: the `_already_queued` tri-state and the re-envelope in `enqueue`.
5. **Recovery**: `enqueue(Run | Mapping)`, `recover(root)` called first in `sync`, and
   `recovered` in the report.
6. **Save message**: `ledger/store.py` names `dkify runs sync` and prints the exception class
   only.
7. **Contract fixture**: the recurrence interaction regenerated with
   `DKIFY_REGENERATE_CONTRACT_FIXTURES=1`, reviewed, and documented in the README.
8. **Live**: `scripts/record-dkos-run-sync-live.py` (refuses anything but staging) and the
   offline `tests/test_dkos_run_sync_live_fixture.py`. The test **skips with a named reason**
   until the recording is committed. The live half of the exit gate is an unchecked box until
   a credential holder records it (US-13).
9. **Exit gate**: negative controls (a monkeypatched `envelope` without the counter makes the
   X→Y→X test fail; a recovery pass that skips `superseded` makes the #484 test fail); plan-480
   `## Exit gate (DKOSPLAT-75)`.

### Stage 5 — DKOSPLAT-61 · attribution enforced at every layer (wave 2, after Stage 1; due 2026-10-09)

1. **Red test first**: a planted `Co-authored-by: Claude Opus 5 <noreply@anthropic.com>`
   through `gitops.commit` survives on `origin/main`.
2. **Finalizer** (R9): `finalize_message` and its parity test against `git interpret-trailers
   --parse` on shared fixtures.
3. **Construction sites**: all six (`contracts/attribution-enforcement.md`). SC-008's grep
   shows a caller in each.
4. **Verb**: `attribution_cli.py` with `--range`, `--pr-body-file`, `--commit-msg --fix` and
   `--ci` (R11). It is registered in `cli.py` beside `tag_app`.
5. **Hook**: `scaffold/hooks.py` (R10). It is rendered by init and upgrade and
   manifest-tracked; the shim goes in only when there is no hook manager, and it is correct in
   linked worktrees.
6. **Tag and CI**: `ATTRB` in `.dk/tags.yaml` (active) and in `templates/scaffold/tags.yaml`
   (inactive); `ci.yml` fetches the base before `tag check`; the `github-ci.yml` template
   carries the same fetch.
7. **#438**: `_bans` requirement phrasing, `_checks` following `run:` scripts one level, and
   the §6 warning printed once (`warned` in the manifest row) with the real remedy.
8. **Doctor**: `DK<next>` `attribution` (FR-047).
9. **`attribution: none`**: all three layers are no-ops (FR-045).
10. **Exit gate**: `tests/test_attribution_enforce.py` covers (a) construction strips, (b) the
    installed hook strips, (c) `--no-verify` then `check` exits 1, and (d) a PR body with
    `🤖 Generated with [Claude Code]` exits 1, plus a missing base ref exits 2 and the positive
    control. 011 Phase 4 gets its gate line, and T230–T233 are ticked. The PR states that the
    scaffold backstop is best-effort until DKOSPLAT-50 (A-007) and recommends `PR_BODY` squash
    messages (A-008).

### Stage 6 — DKOSPLAT-64 · context and memory say only what is true (wave 3, after Stages 3 and 5)

1. **#462**: `git merge-file` adoption for memory files (`contracts/memory-and-context-truth.md`).
   The planted violation monkeypatches copy semantics, and the test fails under it.
2. **#461**: renumbering at task commit through the `record_blockers` allocator, plus the
   `dk-implement.md` step 6 rewrite.
3. **#430**: `block_sha256` (R12), and DK028 for a symlink target with the stale block.
4. **T244**: the `## Rationale` edit in both `attribution.md` files, kept byte-identical. Parse
   before and after, and assert the template's `load()` returns the defaults (L036).
5. **Claims**: `context.enforcement_claims()` drives `_discipline_lines`/`_attribution_lines`;
   doctor gets `DK<next>` `context_claims`.
6. **Exit gate**: `tests/test_memory_hygiene.py` and `tests/test_context_claims.py`, with
   planted violations (i) a duplicate B076, (ii) the hook unwired while its claim remains, and
   (iii) copy semantics. SC-009: zero unbacked claims on this repo, quoted. The line goes into
   `011/tasks.md` after T244.

### Stage 7 — DKOSPLAT-77 part B phase 2 · negotiated v3 wire (wave 2, after Stages 2 and 4)

1. **Byte-identity test first**: every non-v3 binding's envelope matches today's fixture.
2. **Wire**: `_WIRE[3]`, `sync_schema(3)`, `EXPORTS["dk.run.sync.v3"]`, and the generated
   `schemas/dk.run.sync.v3.json`.
3. **Negotiation**: `run_sync_schema` returns v3 when capabilities list it; `enqueue` builds the
   v3 feature section with `to_dict_v2`.
4. **Exit gate**: `pytest tests/test_run_sync.py tests/test_schemas.py -k v3 -q` selects ≥ 1
   test and is green. The planted violation monkeypatches `run_sync_schema` to v3 without the
   capability, and the byte-identity test fails. The S7 block goes in the addendum plan; the
   DK-OS half and the `PINNED` addition are unchecked boxes (FR-055).

## Dependencies & waves

```
wave 1:  S1 (DKOSPLAT-60)   S2 (DKOSPLAT-77 B1)   S4 (DKOSPLAT-75)
wave 2:  S5 ← S1            S3 ← S2               S7 ← S2 + S4
wave 3:  S6 ← S3 + S5
```

- These dependencies come from shared files (brief file map, plus R1 and R10).
- There are two functional dependencies, each with a fallback: S1 reads S2's JSON or falls
  back to headings, and S6's claim (b) is reported as unbacked until S5 lands.
- Critical path by deadline: S1 (2026-10-01), then S5 (2026-10-09).
- Critical path by length: S2 → S3 → S6.
- Open PR #488 (015 Stage 2) touches init and upgrade rendering. Any stage that touches those
  paths after it merges rebases onto it, and regenerates with `dkify upgrade`.

## Testing strategy

- **Red first, quoted**: each stage's planted violation runs against `origin/main` before any
  code changes (SC-001). Use a scratch worktree when the test imports new symbols.
- **Real git, not mocks**, for anything about ancestry, trailers, hooks, merge-base or
  `merge-file`: `git init` fixtures in `tmp_path` with real commits and branches.
- **Fakes only at process boundaries**:
  - the Plane fake client records calls, so a refusal can be asserted as "zero HTTP calls";
  - `gh` is replaced by a PATH-shimmed script that prints canned JSON;
  - DK-OS is `tests/dkos_run_sync_stub.py`.
- **Byte identity**: `dk.stage-status.v1` for every existing fixture; `dk.run.sync.v2`
  envelopes for non-v3 bindings; every stored `mutation_id`; the body of messages whose trailer
  block is clean; bytes outside `dk:generated` markers.
- **Parity tests**: bash feature resolution against `feature_context`; `finalize_message`
  against `git interpret-trailers --parse`.
- **Selection guards**: every `-k` probe asserts that it selected ≥ 1 test (lesson "A probe's
  silence is not a pass").
- **Suites per PR**: `.dk/.venv/bin/pytest -q` (editable), the wheel-install job in CI,
  `templates/scaffold-orchestrate/tests` (from Stage 1 on),
  `.dk/scripts/check-frozen-schemas.py`, `dkify tag check --severity error`, and `dkify upgrade
  --check`.

## Traceability

| Requirement | Stage · component | Test |
|---|---|---|
| FR-001, FR-002, FR-008 | all · PR, owning-file line, ledger entry | reviewed at PR; `/dk-analyze` |
| FR-003, FR-004 | all · exit-gate components | each stage's planted violation and control |
| FR-005, SC-010 | all | `check-frozen-schemas.py`; `test_schemas.py` drift |
| FR-006 | all | reuse map; `/dk-analyze` duplicate-machinery check |
| FR-007 | all | `dkify upgrade --check` in each PR |
| FR-009 | S5, S6 | doctor registry test (codes unique) |
| FR-010 | all | `[NOLOG]` tag; recording redaction test |
| FR-011–FR-020, US-1–US-4, SC-003, SC-004 | S1 · 1–10 | `templates/scaffold-orchestrate/tests/test_stage_items.py`, `test_done_guard.py`, `test_schema.py`, `test_generate.py`, `test_sync.py`; `tests/test_plane.py` (config migration) |
| FR-021–FR-026, US-5, US-6, SC-005 | S2 · 1–10 | `tests/test_stage_evidence.py`, `tests/test_feature_sync.py`, `tests/test_schemas.py` |
| FR-027 | S1 or S2 (second to merge) · S2.8 | `templates/scaffold-orchestrate/tests/test_stage_view_contract.py` |
| FR-028–FR-034, US-8–US-10, SC-006 | S3 · 1–9 | `tests/test_plan_hook.py`, `tests/test_context.py`, `tests/test_feature_cli.py` |
| FR-035–FR-039, US-11–US-13, SC-007 | S4 · 1–9 | `tests/test_operational_sync.py`, `tests/test_dkos_run_sync_contract.py`, `tests/test_dkos_run_sync_live_fixture.py` |
| FR-040–FR-047, US-14–US-17, SC-008 | S5 · 1–10 | `tests/test_attribution_enforce.py`, `tests/test_attribution.py`, `tests/test_init_existing_repo.py` |
| FR-048–FR-053, US-18–US-22, SC-009 | S6 · 1–6 | `tests/test_memory_hygiene.py`, `tests/test_context_claims.py`, `tests/test_attribution.py` |
| FR-054, FR-055, US-7 | S7 · 1–4 | `tests/test_run_sync.py -k v3`, `tests/test_schemas.py -k v3` |
| SC-001, SC-002 | all | red-first quotes; gate lines in owning files |
| SC-011 | all | Plane moves by PR title (this repo has `plane.enabled: false`) |

## Deployment

- No version bump in any PR. Releases bump `pyproject.toml`. Each stage appends one entry to
  `docs/releases-3.0.md` if it merges before the 3.0.0 tag (DKOSPLAT-39, 2026-10-07).
  Otherwise the entry goes in the next release's notes; `docs/releases-3.1.md` does not exist
  yet (015 T027 creates it).
- Downstream projects receive the changes through `dkify upgrade`:
  - the Plane config migration (S1, reported);
  - the regenerated hook (S3);
  - the `commit-msg` hook and shim (S5, never over a hook manager);
  - the `attribution.md` rationale (S6);
  - the `ATTRB` tag, available but inactive (S5).
- DK-OS receives v3 only after it advertises it and the binding re-enrolls (`dkify mesh
  enroll`).
- Operator actions outside the code:
  - the Stage 4 live recording (a human-held staging credential);
  - the DK-OS consumer change (S7);
  - DKOSPLAT-50 (scaffold CI fail-closed);
  - the squash-message governance recommendation;
  - rotating the Plane API key that was partly echoed into a transcript.

## Phase 0 — Research

Complete: [research.md](research.md), R0–R14. No `[NEEDS RESEARCH]` item remains. Two
externally observable facts are still open, and neither changes code: whether staging
`/v1/capabilities` answers when authenticated, and whether Community Plane returns state
`group`.

## Phase 1 — Design

- [data-model.md](data-model.md) — Stage, StageEvidence, the v2 view, the Plane stage item, sync-row recurrence, the attribution finalizer, plan-gate resolution, enforcement claims, manifest keys
- [contracts/dk.stage-status.v2.md](contracts/dk.stage-status.v2.md)
- [contracts/dk.run.sync.v3.md](contracts/dk.run.sync.v3.md)
- [contracts/feature-cli.md](contracts/feature-cli.md) — `feature evidence | verify | context`
- [contracts/plan-before-edit-hook.md](contracts/plan-before-edit-hook.md)
- [contracts/plane-client-stage-items.md](contracts/plane-client-stage-items.md)
- [contracts/run-sync-recovery.md](contracts/run-sync-recovery.md)
- [contracts/attribution-enforcement.md](contracts/attribution-enforcement.md)
- [contracts/memory-and-context-truth.md](contracts/memory-and-context-truth.md)
- [quickstart.md](quickstart.md)

## Instructions to `/dk-tasks` and `/dk-stage` (from the brief, binding)

- Seven phases, one per stage, headed `## Phase N — [DKOSPLAT-n] <stage title>`, placed in
  the document order S1, S5, S2, S4, S3, S7, S6 (amended after `/dk-analyze` A1: `dkify graph`
  chains phases in document order, and this is the order consistent with every cross-stage
  edge and with the S1 → S5 deadlines). Phase N stays Stage N. There is no Setup or
  Foundational phase.
- Every task carries its owning id (`[extends 011:T230]`, `[extends 010:T133]`,
  `[extends plan-480]`, `[closes #483]`).
- The exit-gate tasks come last in each phase.
- `docs/releases-3.0.md` tasks are marked append-only.
- The FR-027 contract test is listed in Phase 2 and declares its Stage 1 prerequisites
  (T001, T006). It is not part of either exit gate; it ships with whichever of Stage 1 and
  Stage 2 merges second (amended after `/dk-analyze` A4).
- `/dk-stage init` maps phase N to stage N one to one. Exit-gate type is `runtime-green`,
  except the Stage 4 live half and the Stage 7 DK-OS half, which are explicit unchecked boxes.

## Complexity Tracking

| Area | Deviation | Justification | Approved By |
|---|---|---|---|
| Stricter plan gate in this repo | `feat/NNN-…` branches resolve no feature, so every code edit needs a branch plan or `DK_FEATURE` | Deliberate (spec US-10 edge case). Mapping `feat/NNN` to spec `NNN-…` is a follow-up decision for spec 010 (A-004) | Spec |
| New module `scaffold/hooks.py` | Not in the brief's file map | An agent-neutral git hook does not belong in the Claude adapter (R10) | Autonomous (D041) |
| Schema generation home | Brief named `generate_v2_contracts.py` | That script converts names and does not build schemas; `EXPORTS` is the one path (R1) | Autonomous (D039) |
| Pure-Python trailer parse | Brief said "`git interpret-trailers --parse` semantics" | Same semantics, pinned by a parity test, with no subprocess per commit (R9) | Autonomous (D040) |
| `--ci` mode on `attribution check` | Brief put the range in the tag's `run:` string | Event-specific range logic (FR-044) is testable in Python, not in a YAML shell string (R11) | Autonomous (D042) |
| Live recording test skips until recorded | A skip in a gate | The skip names the missing recording, and the exit-gate box stays unchecked. It is reported, never counted as a pass (US-13) | Spec |
