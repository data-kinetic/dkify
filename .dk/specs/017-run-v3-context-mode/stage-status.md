# Feature 017-run-v3-context-mode — Stage Status (as of 2026-10-06)

**Branch**: feat/dkdevops-418-context-mode-pilot
**Feature dir**: .dk/specs/017-run-v3-context-mode/
**Pipeline state**: in-progress
**Current stage pointer**: Stage 1
**Last updated by**: /dk-analyze --fix (Retarget folded in; last /dk-stage close refused on the T021 sign-off, since given) at 2026-10-06T11:40:10Z

**Delivery shape (brief "Retarget", 2026-10-06, D044)**: the feature ships in **one PR** from
`feat/dkdevops-418-context-mode-pilot` to `release/3.0`: Stages 1, 2 and 7. A stage boundary is a
**commit group inside that PR**. "Merged" in a gate below means "the stage's commit group is on
the feature branch with its gates green". Stages 3–6 (US-4, US-5, US-6; formerly PR-C, PR-D,
PR-E) are **out of scope** and ⛔: US-4 is moot on 3.0, US-5 and US-6 moved to the 3.6 feature.
Their tasks are held (`⛔`) rows in tasks.md and are never dispatched. The pointer skips them.

**Operator-gated work (this run may not touch Plane; pushes and PR comments are the
operator's)** — each is a `⏸` bullet with a `verification/<TID>.md` stub, so its stage cannot
close until a human signs it off:
- T021 — push of `f9dcd680` and the #505 comment
- T041 — the Plane items (the remaining sub-item quoted in the PR body, the `[DONE]`/`[FAIL]`/`[WIP]` comment)

## Dashboard

Stage 1 ⏳  Stage 2 ⏳  Stage 3 ⛔  Stage 4 ⛔  Stage 5 ⛔  Stage 6 ⛔  Stage 7 ⏳

Legend: ✅ closed · ⏳ in progress or next up · ⏸ deferred · ⛔ blocked

---

## Stage 1 — Branch hygiene, record fields and byte identity (PR-B, Phases 1–2) + PR-A check ⏳

**Entry gate**: feature branch created and tasks.md generated
**Exit gate type**: code-only-safe
**Exit gate**: the `.dk/gates.yaml` `pytest` command green + `dkify tag check` green (`[FROZN]`, `[NOLOG]`, `[NOHRN]`) + every new field defaults to `None`/`[]` and T004's byte-identity test proves v1, v2, `scrub_run` and the worker's hosted `run` project RFC 8785–equal with and without them (the fallback: nothing on the wire changes) + commit group on the feature branch + stage-status.md updated. Follow-up enablement is Stage 2.
**Task range**: T001-T008,T021
**Delegated via**: /dk-implement
**PR**: not opened (single PR for the feature, opened at Stage 7)

- ✅ T001 — B0: verify the `498e736736` secret-scan fix is on the branch (as `0c9e6ed3`)
- ✅ T002 — B14: `live` marker gains `DK_CLAUDE_LIVE=1`; conftest skip helper
- ✅ T003 — hermetic compaction fixtures (transcripts + hook-event JSONL); DKOSPLAT-87's session-log builder hoisted to `tests/claude_log_fixtures.py`
- ✅ T004 — B1: byte-identity test, **red first**: red run quoted in `verification/gateneg.md`; red cases committed `xfail(strict=True)` so the gate passes
- ✅ T005 — B2: `Envelope` gains cache counts + `usage_source`
- ✅ T007 — B4: per-version `tokens` rebuild in `project_sync_run`; T004's v1/v2 cases go green and lose their markers; planted revert (uncommitted, quoted) fails v2
- ✅ T006 — B3: `TokenUsage` cache fields + derived `context_size`; `Run` gains `compactions`/`extensions`/`agent_profile`; additive `dk.run.v1.json`; T004's worker case loses its marker
- ✅ T008 — B11: telemetry v1 whitelist regression on a record carrying every new field
- ⏸ T021 — A2 / FR-020: verify (verification half ✅ 2026-10-06, evidence in verification/T021.md; push + comment ⏸ below) `f9dcd680` on `docs/030-spec-kit-v3-run` touches only the four named spots, carries the Dkify trailer, rewrites no reviewed commit (verification half only)

**Close attempt 2026-10-06T03:35:53Z** — refused. T001–T008 ✅; the exit gate's code checks are green on `6c8f8ad2`: the `.dk/gates.yaml` `pytest` command → `7178 passed, 61 skipped`; `dkify tag check` (via `uv run`) → `[NOLOG]` ✓ `[FROZN]` ✓ `[NOHRN]` ✓. Blocking the close: verification/T021.md has no `Signed-off-by:` (push of `docs/030-spec-kit-v3-run` and the #505 comment are the operator's; this run has no remote access). Stage 2's tasks are all done too (see below); it closes right after Stage 1.

Ordering inside the stage: T004 → T007 → T006 (FR-016). Every task commits only through the whole-suite `pytest` gate, so T004 proves its red state and quotes it, and does not commit it red. T007 lands before T006: with the cache keys on `TokenUsage` and no rebuild, every `Run`-based v1/v2 projection raises `run.tokens.cache_read: not permitted`, and the gate would roll T006 back. T021 is [P] and independent; it sits here so the operator can push PR-A early — #505 reviewers need it.

**Deferred from Stage 1** (with explicit reason + natural reschedule):
- ⏸ T021 (push + #505 comment) — operator-sign-off: the operator pushes `f9dcd680` from `_wt/dkify-505-contract` and posts the one #505 comment; no dispatched task pushes or comments. Reschedule: as soon as T021's verification half passes, before Stage 1 closes — preconditions doc: verification/T021.md

---

## Stage 2 — Honest accounting, compactions on the record, versioned wire (PR-B, Phases 3–5) ⏳

**Entry gate**: Stage 1 closed (commit group on the branch, gates green) + T004 green with no `xfail` marker left
**Exit gate type**: runtime-green
**Exit gate**: full pytest + `dkify tag check` green + T018 passes live (`DK_CLAUDE_LIVE=1`, real `claude`/`node`: a forced `/compact` records one compaction with integer `rereads_after`, `usage_source == "modelUsage"`, non-null cache counts) + `schemas/dk.run.v3.json` equals builder output with `PINNED` and the four frozen schemas untouched + PR-B release-ledger entry written + commit group on the feature branch + stage-status.md updated
**Task range**: T009-T020,T022,T042
**Delegated via**: /dk-swarm (three lanes after T007/T006: accounting `claude.py`→`invoke.py`, compactions `runtime/compaction.py`, wire `run_sync.py`/`schemas/`; T019/T020 are the schema rows — keep them in their own wave)
**PR**: not opened (single PR for the feature)

- ✅ T009 — B7: `parse_envelope` sums `modelUsage` across models, falls back to `usage`, sets `usage_source`
- ✅ T010 — B10 (accounting): `_await_agent` copies the five counts, `usage_source`, `usage_basis` for resumed runs
- ✅ T011 — B12: OTLP span cache-inclusive input tokens + cache/compaction/extension attributes
- ✅ T012 — B13: dk-auto parent rollup of all five counts; `extensions` ordered union
- ✅ T013 — `[NODUP]` refactor: `ClaudeIntegration.session_logs` factored out of DKOSPLAT-87's `tool_calls`
- ✅ T042 — `[NODUP]` X-2: one `files_read(log)` helper beside `ToolLog`; `score_run` refactored onto it; equality test + planted violation
- ✅ T014 — B8 (recorder): `runtime/compaction.py` `HOOK_SCRIPT` + `settings_fragment`
- ✅ T015 — B8 (reader): `read_compactions` + `count_rereads` (DKOSPLAT-87's `tool_calls`, no private reader); planted violations for Acceptance 5 and 8a
- ✅ T016 — B9: per-run `claude-settings.json` via `ArgvSpec.prewrite` + `--settings`; golden argv off
- ✅ T017 — B10 (compactions): `_await_agent` close records compactions, blind/dropped-line events, never crashes
- ✅ T018 — B16: live test, Context Mode off (skipped without `DK_CLAUDE_LIVE=1`)
- ✅ T019 — B5: `_WIRE[3]` + `run_projection_schema(3)` per `contracts/dk.run.v3.md`; invalid records raise
- ✅ T020 — B6: `EXPORTS["dk.run.v3"]`, generated `schemas/dk.run.v3.json`; `[FROZN]` untouched
- ✅ T022 — B15: PR-B release-ledger entry under `## 3.0.0rc4`; `git grep '"thinking"'` classification and the unchecked PR-E box go into the feature PR's body

**Deferred from Stage 2** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 3 — Context Mode opt-in, code path (PR-C, Phase 6 through C12) ⛔

*Out of scope since 2026-10-06 (brief "Retarget", D044): moot on 3.0. T023 and T024 landed before the Retarget and are removed by T044 (Stage 7). Kept as the record and as design input for the 3.6 feature; nothing here is dispatched.*

**Entry gate**: Stage 2 closed (PR-B commit group on the branch, T018 live-green)
**Exit gate type**: code-only-safe
**Exit gate**: full pytest + `dkify tag check` + wheel job (package data present, ELv2 `context-mode` package absent) green + `claude.context_mode` defaults to `False` and every refusal path (dispatched execution, missing/mismatched runtime, failed proxy probe, `ask` rule, lock `PermissionError`) is covered by a hermetic test naming `dkify agents context-mode bootstrap` (the fallback: off by default, forced off for dispatched executions) + commit group on the feature branch + stage-status.md updated. Follow-up enablement proof is Stage 4.
**Task range**: T023-T033
**Delegated via**: /dk-swarm (four parallel openers T023 ‖ T024 ‖ T025 ‖ T026, then a mostly serial chain `context_mode.py` → `claude.py` → `invoke.py`; T028 ‖ T031)
**PR**: not opened (single PR for the feature)

- ✅ T023 — C1: `claude.context_mode` config field, default False, documented
- ✅ T024 — C2: `InvocationSpec.context_mode` + `Capabilities.context_mode`; `supports()` refuses without capability
- ⛔ T025 — C4: vendored `package.json`/`package-lock.json` pinning `context-mode` 1.0.169; wheel contents; module/data-dir shadowing check
- ⛔ T026 — C10: `liveness.acquire(..., wait_s=)` with capped back-off; two-process `flock` test
- ⛔ T027 — C5: `agents/context_mode.py` runtime dir, identity, `ensure()`, bootstrap command list, marker
- ⛔ T028 — C6: `dkify agents context-mode bootstrap [--check]`
- ⛔ T029 — C3 + C7: `build(context_mode=)`, dispatched-execution force-off, preflight refusals; planted violation
- ⛔ T030 — C3 call sites: conformance/routing preview pass False; `agents plan` prints Context Mode argv or refusal
- ⛔ T031 — C8: hooks rewritten with `CLAUDE_CONFIG_DIR`/proxy-neutraliser prefix; per-run `mcp.json`; planted un-prefixed hook
- ⛔ T032 — C9: `headless_invoke` Context Mode argv/env; golden on and off (P-5)
- ⛔ T033 — C11 + C12: serialized lock outside the wall timeout, lock-timeout close, `PermissionError` refusal, proof-of-load stamping

**Deferred from Stage 3** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 4 — Context Mode live isolation proof + PR-C ledger (PR-C, Phase 6 C13–C14) ⛔

*Out of scope since 2026-10-06 (brief "Retarget", D044): moot on 3.0. Kept as the record and as design input for the 3.6 feature; nothing here is dispatched.*

**Entry gate**: Stage 3 closed (code-only-safe commit group on the branch)
**Exit gate type**: runtime-green
**Exit gate**: T034 passes live — SC-004 differential snapshot shows `~/.claude`/`~/.npm` unchanged on vs. off (and the planted prefix drop makes `~/.claude/context-mode/` appear), two concurrent runs serialize, `kill -9` holder recovery works without deleting anything under `/tmp` (failure is a DKDEVOPS-418 blocker naming the marker) + proof-of-load file name pinned and T033 narrowed to it + PR-C release-ledger entry written + full pytest + tag check green + commit group on the feature branch + stage-status.md updated
**Task range**: T034-T035
**Delegated via**: /dk-implement
**PR**: not opened (single PR for the feature)

- ⛔ T034 — C14: live isolation, serialization and holder-recovery tests; pin proof-of-load file
- ⛔ T035 — C13: PR-C release-ledger entry; the `## ⛔ HOLD MERGE — needs human sign-off (Philipp or Nick)` banner and the environment matrix (`runner-manifest.json` pin) go into the feature PR's body

**Deferred from Stage 4** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 5 — The pilot: replay harness and live verdict (PR-D, Phase 7) ⛔

*Out of scope since 2026-10-06 (brief "Retarget", D044): moved to the 3.6 feature. Kept as the record and as design input for the 3.6 feature; nothing here is dispatched.*

**Entry gate**: Stage 4 closed (Context Mode live-green on the branch)
**Exit gate type**: runtime-green
**Exit gate**: T037 hermetic harness tests green (no egress, `DK_TELEMETRY=0`, pin file byte-unchanged, SPEND halt, no path in output) + T038 live replay run on Philipp's dk-os ledgers/checkout with path-free `verification/matrix.json`, `comparison.json`, `report.md` committed, including the per-arm SC-002 result + verdict (go / no-go / extend with the failed condition) written into `report.md` + verification/T038.md signed off + commit group on the feature branch + stage-status.md updated. Deadline: verdict before **2026-10-11**.
**Task range**: T036-T038
**Delegated via**: /dk-implement
**PR**: not opened (single PR for the feature)

- ⛔ T036 — D1: `scripts/context-mode-replay.py` per `contracts/replay-report.md`
- ⛔ T037 — D2: hermetic harness tests
- ⛔ T038 — D3: run the live replay, commit path-free evidence (evidence half only)

**Deferred from Stage 5** (with explicit reason + natural reschedule):
- (none: T038 is out of scope with the stage; verification/T038.md says so)

---

## Stage 6 — The 3.5 line knows why (PR-E, Phase 8) ⛔

*Out of scope since 2026-10-06 (brief "Retarget", D044): moved to the 3.6 feature. Kept as the record and as design input for the 3.6 feature; nothing here is dispatched.*

**Entry gate**: unblocked when #508, #509, #510, #511 and #512 are all merged to `main` (all five OPEN against `main` as of 2026-10-05)
**Exit gate type**: runtime-green
**Exit gate**: `DKDEVOPS-418-B001` present on `main` in `.dk/specs/001-dkv3-port/memory/blockers.md` with the brief's Workaround / Status / Affects / Needs text + the unchecked PR-E box in the feature PR's body ticked + stage-status.md updated
**Task range**: T039
**Delegated via**: /dk-implement (on a branch off `main` — **not** part of the feature PR to `release/3.0`)
**PR**: not opened (separate change to `main`)

- ⛔ T039 — E1: add `DKDEVOPS-418-B001` to `.dk/specs/001-dkv3-port/memory/blockers.md` on `main`

Stage 7 does not need Stages 3–6, so the pointer skips past them while they stay ⛔.

**Deferred from Stage 6** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 7 — Golden vectors, opt-in removal, polish and the process trail (Phases 6–7) ⏳

**Entry gate**: Stage 2 closed (T022 done; T018 live-green)
**Exit gate type**: runtime-green
**Exit gate**: T043's vector test green (stored RFC 8785 bytes and digests match the v3 projection; invalid cases rejected) + T044 done with `git grep -n context_mode -- src` empty + T040 SC-006 evidence in `verification/green.md` on the PR head: the `.dk/gates.yaml` `pytest` command with `PYTEST_XDIST_AUTO_NUM_WORKERS=3`, `python -m dkify.schemas --check`, `check-frozen-schemas.py`, `dkify tag check`, and no ELv2 package data in the wheel; `PINNED` and the four frozen schemas untouched + the note on #526 posted or drafted + `memory/changelog.md` records the run + verification/T041.md signed off
**Task range**: T043,T044,T040,T041
**Delegated via**: /dk-implement
**PR**: not opened (the one PR for the feature, opened by the operator at the end of this stage)

- ⏳ T043 — R1: `dk.run.v3` golden vectors under `fixtures/contracts/dk-run-v3/` with a drift test
- ⏳ T044 — R2: remove the inert `claude.context_mode` opt-in (key, exemption, spec/capability flags, `supports()` check, docs, tests)
- ⏳ T040 — SC-006 green on the one PR's head, recorded in `verification/green.md`
- ⏳ T041 — FR-040 process trail, repo half: the note on #526, the `None → 0` rollup follow-up, the changelog record

**Deferred from Stage 7** (with explicit reason + natural reschedule):
- ⏸ T041 (Plane items) — operator-sign-off: this run may not touch Plane; the operator quotes the remaining Plane sub-item in the PR body and posts the `[DONE]`/`[FAIL]`/`[WIP]` comment. Reschedule: when the one PR is opened — preconditions doc: verification/T041.md

---

## Cumulative production state

| Change | Where | Reversal |
|---|---|---|

(Populated as each stage closes. Empty until Stage 1 closes.)

---

## New decisions by stage

- (Populated as each stage closes with any new D-numbered entries from .dk/memory/decisions.md)

---

## Recommended pre-merge actions

These are human gates before the one PR is un-drafted. They are not stage exit gates.

1. Done 2026-10-06: the operator pushed `f9dcd680` and posted the #505 comment (verification/T021.md, signed off).
2. The PR body (draft: verification/pr-body.md) carries, from the start: the stacked-on note (#525–#528, #492, #531/#537), the R0 statement (`dk.run.v3.json` + golden vectors here; `dk.run.sync.v3.json` is spec 030 S7's), the rule that DK-OS pins the `release/3.0` merge commit and never a branch SHA, and the `git grep -n '"thinking"' -- src` classification (`[WHOLE]`). Merge waits on Philipp or Nick.
3. No pilot verdict is owed by this feature: the 2026-10-11 deadline moved with US-5 to the 3.6 feature.

---

## Next action

Run `/dk-stage close` (Stage 1: T021 is signed off in verification/T021.md, `5905633d`), then `/dk-stage close` again (Stage 2: every task done, T018 live-green). The pointer then skips Stages 3–6 (⛔, out of scope) to Stage 7: `/dk-implement` T043 and T044, then T040, then T041.
