# Feature 017-run-v3-context-mode — Stage Status (as of 2026-10-06)

**Branch**: feat/dkdevops-418-context-mode-pilot
**Feature dir**: .dk/specs/017-run-v3-context-mode/
**Pipeline state**: in-progress
**Current stage pointer**: Stage 7
**Last updated by**: /dk-stage close (Stage 2) at 2026-10-06T17:20:00Z

**Delivery shape (brief "Retarget", 2026-10-06, D044)**: the feature ships in **one PR** from
`feat/dkdevops-418-context-mode-pilot` to `release/3.0`: Stages 1, 2 and 7. A stage boundary is a
**commit group inside that PR**. "Merged" in a gate below means "the stage's commit group is on
the feature branch with its gates green". Stages 3–6 (US-4, US-5, US-6; formerly PR-C, PR-D,
PR-E) are **out of scope** and ⛔: US-4 is moot on 3.0, US-5 and US-6 moved to the 3.6 feature.
Their tasks are held (`⛔`) rows in tasks.md and are never dispatched. The pointer skips them.

**Where the work is** (2026-10-06, after the Stage 2 close): every task is done in the ledger —
T001–T024 and T040–T044 — and T041 has landed, so the closes of pre-merge action 4 are running.
Stages 1 and 2 are ✅. The pointer sits on **Stage 7**, past the ⛔ stages; its close waits on the
operator's sign-off of verification/T041.md and the opened PR.

**Machine load rule (Philipp, binding for every delegation below)**: one task at a time; every
suite run carries `PYTEST_XDIST_AUTO_NUM_WORKERS=3`; nothing that runs the suite starts unless the
1-minute load is below 7 (`sysctl -n vm.loadavg`, first figure). The only thing that runs the
suite is the engine's per-task `pytest` gate (`dkify implement`), which inherits that variable.

**Full-suite evidence (binding for every exit gate below)**: neither a dispatched worker nor a
stage close runs the whole suite. A worker cannot: one Bash call is capped at 600 s, the agent's
wall limit is 1800 s, background tasks are off, and at 3 workers the suite takes longer than
600 s. The engine already runs the `.dk/gates.yaml` `pytest` command as every task's gate and
records `command`, `exit_code`, `elapsed_ms` and the summary tail in `.dk/runs/<run_id>/run.json`
(`gates[]`). A stage's full-suite evidence is that record for the stage's last landed task,
quoted with its run id. It is never a re-run. Workers run focused tests only.

**Operator-gated work (this run may not touch Plane; pushes and PR comments are the
operator's)** — a `verification/<TID>.md` stub holds it, so its stage cannot close until a human
signs it off:
- T041 — the Plane items (the remaining sub-item quoted in the PR body, the `[DONE]`/`[FAIL]`/`[WIP]` comment)

No longer operator work of this feature: T021 (done, signed off in verification/T021.md,
`5905633d`), T038's verdict post and T039 (both moved to the 3.6 feature with US-5 and US-6).

## Dashboard

Stage 1 ✅  Stage 2 ✅  Stage 3 ⛔  Stage 4 ⛔  Stage 5 ⛔  Stage 6 ⛔  Stage 7 ⏳

Legend: ✅ closed · ⏳ in progress or next up · ⏸ deferred · ⛔ blocked

---

## Stage 1 — Branch hygiene, record fields and byte identity (PR-B, Phases 1–2) + PR-A check ✅

**Entry gate**: feature branch created and tasks.md generated
**Exit gate type**: code-only-safe
**Exit gate**: the full-suite evidence (the ledger gate record of this stage's last landed task, quoted, never a re-run): the `.dk/gates.yaml` `pytest` command, `exit_code` 0 + `dkify tag check` green (`[FROZN]`, `[NOLOG]`, `[NOHRN]`) + every new field defaults to `None`/`[]` and T004's byte-identity test proves v1, v2, `scrub_run` and the worker's hosted `run` project RFC 8785–equal with and without them (the fallback: nothing on the wire changes) + commit group on the feature branch + stage-status.md updated. Follow-up enablement is Stage 2.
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
- ✅ T021 — A2 / FR-020: `f9dcd680` touches only the four named spots, carries the Dkify trailer, rewrites no reviewed commit (verification half passed 2026-10-06); the operator pushed it to `docs/030-spec-kit` and posted the #505 comment (operator half signed off in verification/T021.md, `5905633d`)

**Close attempt 2026-10-06T03:35:53Z** — refused. T001–T008 ✅; the exit gate's code checks are green on `6c8f8ad2`: the `.dk/gates.yaml` `pytest` command → `7178 passed, 61 skipped`; `dkify tag check` (via `uv run`) → `[NOLOG]` ✓ `[FROZN]` ✓ `[NOHRN]` ✓. Blocking the close: verification/T021.md has no `Signed-off-by:` (push of `docs/030-spec-kit-v3-run` and the #505 comment are the operator's; this run has no remote access). Stage 2's tasks are all done too (see below); it closes right after Stage 1.

**Close pending (2026-10-06T11:51:40Z)** — the blocker above is gone: verification/T021.md carries its `Signed-off-by:` (`5905633d`). Every task here is ✅. The stage is not closed because the closes are sequenced after T041 (pre-merge action 4). The close runs no suite: its full-suite evidence is the ledger gate record of T008, the last task of this stage to land through the gate (run `2026-10-05T23-17-20Z-dk-implement-c857d0424cc2`: `exit_code` 0, `elapsed_ms` 522090, `7033 passed, 60 skipped`). T021 landed as a sign-off and has no gate record. T021's row in tasks.md is still `[ ]`; the close ticks it.

Ordering inside the stage: T004 → T007 → T006 (FR-016). Every task commits only through the whole-suite `pytest` gate, so T004 proves its red state and quotes it, and does not commit it red. T007 lands before T006: with the cache keys on `TokenUsage` and no rebuild, every `Run`-based v1/v2 projection raises `run.tokens.cache_read: not permitted`, and the gate would roll T006 back. T021 is [P] and independent; it sits here so the operator can push PR-A early — #505 reviewers need it.

**Closed 2026-10-06T17:05:00Z** (`/dk-stage close`, gate passed: code-only-safe). Every task in T001-T008,T021 is ✅ in the ledger. Full-suite evidence, quoted from the ledger and not re-run: the last task of this stage to land through the gate is T021's rerun, run `2026-10-06T15-06-46Z-dk-implement-c857d0cc2eb1` (it supersedes the T008 record named in "Close pending" above, which predates the rerun): `pytest` gate, command `env -u VIRTUAL_ENV COLUMNS=80 uv run --quiet --extra dev --with-editable 'templates/scaffold-distributor[dev]' python -m pytest tests -q -p no:cacheprovider -n auto --dist worksteal < /dev/null`, `exit_code` 0, `elapsed_ms` 1072863, `7185 passed, 61 skipped, 6 warnings in 1070.89s`. T008's record (run `2026-10-05T23-17-20Z-dk-implement-c857d0424cc2`: `exit_code` 0, `elapsed_ms` 522090, `7033 passed, 60 skipped`) stands as the record of the code tasks. Tag check: the same gate runs `tests/test_app_harness_readonly.py` (`[NOHRN]`); `dkify tag check` was green on `6c8f8ad2` (close attempt above), and `[FROZN]` re-checked at this close on `db280853`: `check-frozen-schemas.py` exit 0, no schema under `schemas/` changed since `6c8f8ad2`. Byte identity: T004's test is in that suite with no `xfail` marker left (T006/T007). Operator sign-off: verification/T021.md, `Signed-off-by:` present (`5905633d`). Production state: none changed (sentinel row below). New decisions: none. No suite, gate or `dkify implement` was run by this close (machine load rule).

**Deferred from Stage 1** (with explicit reason + natural reschedule):
- (none open. The push + #505 comment half of T021 was deferred as operator-sign-off and came back 2026-10-06: pushed, commented and signed off — verification/T021.md)

---

## Stage 2 — Honest accounting, compactions on the record, versioned wire (PR-B, Phases 3–5) ✅

**Entry gate**: Stage 1 closed (commit group on the branch, gates green) + T004 green with no `xfail` marker left
**Exit gate type**: runtime-green
**Exit gate**: the full-suite evidence (the ledger gate record of this stage's last landed task, quoted, never a re-run) + `dkify tag check` green + T018 passes live (`DK_CLAUDE_LIVE=1`, real `claude`/`node`: a forced `/compact` records one compaction with integer `rereads_after`, `usage_source == "modelUsage"`, non-null cache counts) + `schemas/dk.run.v3.json` equals builder output with `PINNED` and the four frozen schemas untouched + PR-B release-ledger entry written + commit group on the feature branch + stage-status.md updated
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

**Close pending (2026-10-06T11:51:40Z)** — every task here is ✅ and T018 passed live. Not closed: it follows Stage 1 (pre-merge action 4). The close runs no suite: its full-suite evidence is the ledger gate record of T022, the last task of this stage to land (run `2026-10-06T03-27-39Z-dk-implement-c857d0a444d1`: `exit_code` 0, `elapsed_ms` 380573, `7178 passed, 61 skipped`).

**Closed 2026-10-06T17:20:00Z** (`/dk-stage close`, gate passed: runtime-green). Every task in T009-T020,T022,T042 is ✅ in the ledger and `[x]` in tasks.md. Full-suite evidence, quoted from the ledger and not re-run: the last task of this stage to land through the gate is T022 (no later rerun of any Stage 2 task exists in the ledger), run `2026-10-06T03-27-39Z-dk-implement-c857d0a444d1`, commit `f1cc2033`: `pytest` gate, command `env -u VIRTUAL_ENV COLUMNS=80 uv run --quiet --extra dev --with-editable 'templates/scaffold-distributor[dev]' python -m pytest tests -q -p no:cacheprovider -n auto --dist worksteal < /dev/null`, `exit_code` 0, `elapsed_ms` 380573, `7178 passed, 61 skipped, 6 warnings in 378.83s (0:06:18)`. Live item, quoted from T018's run `2026-10-06T03-11-47Z-dk-implement-c857d061c00b` (done; `pytest` gate `exit_code` 0, `elapsed_ms` 445896), not re-run: payload `DK_CLAUDE_LIVE=1 uv run --extra dev python -m pytest -q -m live tests/test_context_mode_live.py: 1 passed in 118.25s`, on Claude Code 2.1.290 (one manual compaction with integer `rereads_after`, `usage_source` `modelUsage`, non-null cache counts). Wire: `python -m dkify.schemas --check` → `26 schemas match the source` and `check-frozen-schemas.py` exit 0 on `f8c55afc`; `git diff f1cc2033 HEAD -- schemas/` is empty. Tag check on `f8c55afc`: `[NOLOG]` ✓ `[FROZN]` ✓ `[NOHRN]` ✓ — with this worktree's `.venv/bin` first on PATH; a first run failed `[NOHRN]` only because `python3` on PATH resolved to the `dkify-runner-525` worktree's venv, which has no pytest (`tests/test_app_harness_readonly.py` itself: 40 passed). Release ledger: PR-B entry under `## 3.0.0rc4` in `docs/releases-3.0.md` (`f1cc2033`). Production state: none changed (sentinel row below). New decisions: none. No suite, gate or `dkify implement` was run by this close (machine load rule); the focused runs were the schema/frozen checks, the tag check and one test file.

**Deferred from Stage 2** (with explicit reason + natural reschedule):
- (none)

---

## Stage 3 — Context Mode opt-in, code path (formerly PR-C; tasks.md Phase 8 through C12) ⛔

*Out of scope since 2026-10-06 (brief "Retarget", D044): moot on 3.0. Kept as the record and as design input for the 3.6 feature; nothing here is dispatched. T023 and T024, which opened this stage and landed before the Retarget, now sit in Stage 7 beside T044, the task that removes them.*

**Blocked**: out of scope — US-4 is moot on 3.0: no pilot runs on the 3.0 headless `claude -p` worker (D044), so the opt-in has no user.
**Natural reschedule**: none on 3.0. If the 3.6 feature builds a Context Mode opt-in, it re-plans from these rows as design input; they never come back to this branch.
**Entry gate**: unblocked when — never, on 3.0 (was: Stage 2 closed, PR-B commit group on the branch, T018 live-green)
**Exit gate type**: code-only-safe
**Exit gate**: not owed by this feature. As designed: the full-suite evidence (the ledger gate record of this stage's last landed task, quoted, never a re-run) + `dkify tag check` + wheel job (package data present, ELv2 `context-mode` package absent) green + `claude.context_mode` defaults to `False` and every refusal path (dispatched execution, missing/mismatched runtime, failed proxy probe, `ask` rule, lock `PermissionError`) is covered by a hermetic test naming `dkify agents context-mode bootstrap` + commit group on the feature branch + stage-status.md updated.
**Task range**: T025-T033
**Delegated via**: nothing — held rows are never dispatched
**PR**: none (PR-C does not exist)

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
- (none: the whole stage is ⛔, see **Blocked** and **Natural reschedule** above)

---

## Stage 4 — Context Mode live isolation proof + PR-C ledger (formerly PR-C; tasks.md Phase 8, C13–C14) ⛔

*Out of scope since 2026-10-06 (brief "Retarget", D044): moot on 3.0. Kept as the record and as design input for the 3.6 feature; nothing here is dispatched.*

**Blocked**: out of scope — US-4 is moot on 3.0 (D044); there is no Context Mode code path on this branch to prove.
**Natural reschedule**: none on 3.0. Design input for the 3.6 feature only.
**Entry gate**: unblocked when — never, on 3.0 (was: Stage 3 closed, code-only-safe commit group on the branch)
**Exit gate type**: runtime-green
**Exit gate**: not owed by this feature. As designed: T034 passes live — SC-004 differential snapshot shows `~/.claude`/`~/.npm` unchanged on vs. off (and the planted prefix drop makes `~/.claude/context-mode/` appear), two concurrent runs serialize, `kill -9` holder recovery works without deleting anything under `/tmp` (failure is a DKDEVOPS-418 blocker naming the marker) + proof-of-load file name pinned and T033 narrowed to it + PR-C release-ledger entry written + the full-suite evidence (the ledger gate record of this stage's last landed task, quoted, never a re-run) + tag check green + commit group on the feature branch + stage-status.md updated
**Task range**: T034-T035
**Delegated via**: nothing — held rows are never dispatched
**PR**: none (PR-C does not exist)

- ⛔ T034 — C14: live isolation, serialization and holder-recovery tests; pin proof-of-load file
- ⛔ T035 — C13: PR-C release-ledger entry; the `## ⛔ HOLD MERGE — needs human sign-off (Philipp or Nick)` banner and the environment matrix (`runner-manifest.json` pin) go into the feature PR's body

**Deferred from Stage 4** (with explicit reason + natural reschedule):
- (none: the whole stage is ⛔, see **Blocked** and **Natural reschedule** above)

---

## Stage 5 — The pilot: replay harness and live verdict (formerly PR-D; tasks.md Phase 9) ⛔

*Out of scope since 2026-10-06 (brief "Retarget", D044): moved to the 3.6 feature. Kept as the record and as design input for the 3.6 feature; nothing here is dispatched.*

**Blocked**: out of scope — scope-split: US-5 (the pilot lane, T036–T038) moved to the dkify 3.6 feature (D044). T038's verdict post to DKDEVOPS-418 went with it and is no longer operator work of this feature; verification/T038.md says so and needs no sign-off here.
**Natural reschedule**: the 3.6 feature plans and runs the pilot. Nothing on 3.0; the 2026-10-11 verdict deadline moved with it.
**Entry gate**: unblocked when — never, in this feature (was: Stage 4 closed, Context Mode live-green on the branch)
**Exit gate type**: runtime-green
**Exit gate**: not owed by this feature. As designed: T037 hermetic harness tests green (no egress, `DK_TELEMETRY=0`, pin file byte-unchanged, SPEND halt, no path in output) + T038 live replay run on Philipp's dk-os ledgers/checkout with path-free `verification/matrix.json`, `comparison.json`, `report.md` committed, including the per-arm SC-002 result + verdict (go / no-go / extend with the failed condition) written into `report.md` + verification/T038.md signed off + commit group on the feature branch + stage-status.md updated. Deadline: verdict before **2026-10-11**.
**Task range**: T036-T038
**Delegated via**: nothing — held rows are never dispatched
**PR**: none (PR-D does not exist)

- ⛔ T036 — D1: `scripts/context-mode-replay.py` per `contracts/replay-report.md`
- ⛔ T037 — D2: hermetic harness tests
- ⛔ T038 — D3: run the live replay, commit path-free evidence, post the verdict

**Deferred from Stage 5** (with explicit reason + natural reschedule):
- (none: the whole stage is ⛔, see **Blocked** and **Natural reschedule** above)

---

## Stage 6 — The 3.5 line knows why (formerly PR-E; tasks.md Phase 10) ⛔

*Out of scope since 2026-10-06 (brief "Retarget", D044): moved to the 3.6 feature. Kept as the record and as design input for the 3.6 feature; nothing here is dispatched.*

**Blocked**: out of scope — scope-split: US-6 (T039, the `DKDEVOPS-418-B001` blocker entry on `main`) moved to the dkify 3.6 feature (D044). It is no longer operator work of this feature.
**Natural reschedule**: the 3.6 feature. Nothing on 3.0, and nothing in the one PR's body waits on it.
**Entry gate**: unblocked when — never, in this feature (was: #508, #509, #510, #511 and #512 all merged to `main`)
**Exit gate type**: runtime-green
**Exit gate**: not owed by this feature. As designed: `DKDEVOPS-418-B001` present on `main` in `.dk/specs/001-dkv3-port/memory/blockers.md` with the brief's Workaround / Status / Affects / Needs text + stage-status.md updated
**Task range**: T039
**Delegated via**: nothing — held rows are never dispatched
**PR**: none (PR-E does not exist)

- ⛔ T039 — E1: add `DKDEVOPS-418-B001` to `.dk/specs/001-dkv3-port/memory/blockers.md` on `main`

Stage 7 does not need Stages 3–6, so the pointer skips past them while they stay ⛔.

**Deferred from Stage 6** (with explicit reason + natural reschedule):
- (none: the whole stage is ⛔, see **Blocked** and **Natural reschedule** above)

---

## Stage 7 — Golden vectors, opt-in removal, SC-006 and the process trail (final; tasks.md Phases 6–7) ⏳

*The one stage with open work, and the last. When it closes the feature is done: Stages 3–6 stay ⛔ as the record and are not a next stage.*

**Entry gate**: every Stage 1 and Stage 2 task done in the ledger, T018 live-green and T021 signed off — met 2026-10-06 (T022 `6c8f8ad2`, T021 `5905633d`). The *closes* of Stages 1 and 2 are not part of this gate: they come after T041, run no suite and change no code.
**Exit gate type**: runtime-green
**Exit gate**: T043's vector test green (stored RFC 8785 bytes and digests match the v3 projection; invalid cases rejected) + T044 done with `git grep -n context_mode -- src` empty + T040 SC-006 evidence in `verification/green.md` on the PR head: T044's gate record quoted from the ledger (run id, `command`, `exit_code`, `elapsed_ms`, the `N passed` line), with the worker's own runs of `python -m dkify.schemas --check`, `check-frozen-schemas.py`, `dkify tag check`, and no ELv2 package data in the wheel; `PINNED` and the four frozen schemas untouched + the full-suite evidence (the ledger gate record of this stage's last landed task, quoted, never a re-run): T041's; T040's gate record, on the head that carries all the code, is the one the operator quotes in the PR body + the note on #526 posted or drafted + `memory/changelog.md` records the run + verification/T041.md signed off + Stages 1 and 2 closed + the one PR to `release/3.0` opened by the operator
**Task range**: T043,T044,T040,T041
**Delegated via**: /dk-implement, one task at a time, in the order T043 → T044 → T040 → T041
**PR**: not opened (the one PR for the feature, `feat/dkdevops-418-context-mode-pilot` → `release/3.0`, opened by the operator at the end of this stage)

- ✅ T023 — C1: `claude.context_mode` config field, default False, documented (landed before the Retarget, `c436884d`; removed by T044)
- ✅ T024 — C2: `InvocationSpec.context_mode` + `Capabilities.context_mode`; `supports()` refuses without capability (landed before the Retarget, `d51a47b0`; removed by T044)
- ⏳ T043 — R1: `dk.run.v3` golden vectors under `fixtures/contracts/dk-run-v3/` with a drift test
- ⏳ T044 — R2: remove the inert `claude.context_mode` opt-in (key, exemption, spec/capability flags, `supports()` check, docs, tests)
- ⏳ T040 — SC-006 green on the one PR's head, recorded in `verification/green.md`
- ⏳ T041 — FR-040 process trail, repo half: the note on #526, the `None → 0` rollup follow-up, the changelog record

**How to delegate** (machine load rule above):

1. Check the load: `sysctl -n vm.loadavg`. Go on only when the first figure is below 7.
2. Run one task: `PYTEST_XDIST_AUTO_NUM_WORKERS=3` in the environment, then `/dk-implement T043`. Its `pytest` gate is the whole suite, run by the engine after the worker exits, so this is the heavy step; never start a second one beside it. The worker itself runs focused tests only.
3. Repeat from step 1 for `T044`, then `T040`, then `T041`.

T043 and T044 could run in parallel by the graph (they meet only in `verification/gateneg.md`); the load rule says they do not. T040 needs both, and must run on the head the PR will carry. Its worker does not run the suite: `verification/green.md` quotes T044's gate record, and T040's own gate re-proves the suite on that head. T041 needs T040.

**Deferred from Stage 7** (with explicit reason + natural reschedule):
- ⏸ Plane items of T041 — operator-sign-off: this run may not touch Plane; the operator quotes the remaining Plane sub-item (the `None → 0` rollup follow-up) in the PR body and posts the `[DONE]`/`[FAIL]`/`[WIP]` comment on DKDEVOPS-418. Reschedule: when the one PR is opened — preconditions doc: verification/T041.md

*That bullet names the Plane items, not the row, on purpose: a `⏸ T041` row here takes the whole of T041 out of `dkify implement --stage`, repo half included. T041's repo half is the ⏳ row above and is dispatched; the stage still cannot close until verification/T041.md is signed off.*

---

## Cumulative production state

| Change | Where | Reversal |
|---|---|---|
| no runtime state changed (Stage 1: dkify is a CLI with no deployment; nothing deployed — the code reaches users only via a `release/3.0` merge and a release) | — | — |
| no runtime state changed (Stage 2: dkify is a CLI with no deployment; `dk.run.v3` is generated and pinned in the repo only — nothing deployed until a `release/3.0` merge and a release) | — | — |

(Populated as each stage closes.)

---

## New decisions by stage

- Stage 1: none
- Stage 2: none
- (Populated as each stage closes with any new D-numbered entries from .dk/memory/decisions.md)

---

## Recommended pre-merge actions

These are human gates before the one PR is un-drafted. They are not stage exit gates.

1. Done 2026-10-06: the operator pushed `f9dcd680` and posted the #505 comment (verification/T021.md, signed off).
2. The PR body (draft: verification/pr-body.md) carries, from the start: the stacked-on note (#525–#528, #492, #531/#537), the R0 statement (`dk.run.v3.json` + golden vectors here; `dk.run.sync.v3.json` is spec 030 S7's), the rule that DK-OS pins the `release/3.0` merge commit and never a branch SHA, and the `git grep -n '"thinking"' -- src` classification (`[WHOLE]`). Merge waits on Philipp or Nick.
3. No pilot verdict is owed by this feature: the 2026-10-11 deadline moved with US-5 to the 3.6 feature.
4. The closes, after T041: Stage 1, then Stage 2, then Stage 7. They run no suite, so they need no heavy slot. `/dk-stage close` works on the pointer, so set **Current stage pointer** to Stage 1 first; after Stage 2 it goes to Stage 7, past the ⛔ stages. Each close quotes the ledger gate record of its stage's last landed task as its full-suite evidence: T008's for Stage 1, T022's for Stage 2, T041's for Stage 7 (the PR head). Each close writes its own cumulative-production-state row.

---

## Replan history

- 2026-10-06: Retarget (brief `9bbda300`, decision D044, analyze checkpoint `624d28ee`). Spec 017 now delivers the run record and its contract only, in one PR to `release/3.0`. Stages 3–6 (T025–T039) are ⛔ out of scope, each with its reason and reschedule: US-4 moot on 3.0, no reschedule there; US-5 and US-6 moved to the 3.6 feature. T023 and T024 moved from Stage 3 to Stage 7, beside T044, which removes them. T021 is ✅: verification half passed, operator half signed off in verification/T021.md (`5905633d`). T038's and T039's operator work left with their stories; the Plane items of T041 stay operator-only. The pointer moved from Stage 1 to Stage 7, the one stage with open work (T043, T044, T040, T041), delegated one task at a time under the machine load rule. No stage was closed in this replan and no suite, gate or `dkify implement` was run: the closes need the full-suite exit gate, which waits for the heavy slot. Stage numbers are unchanged, so verification/T021.md, T038.md and T041.md still name the right stage. No orphaned tasks: T001–T044 each sit in exactly one stage.
- 2026-10-06: Full-suite evidence (dk-analyze `--fix`, operator finding). T040 item (1) and the exit gates of Stages 1, 2 and 7 assumed a worker or a stage close re-runs the whole suite. A headless worker cannot (600 s per Bash call, 1800 s wall, no background tasks). The evidence is now the ledger gate record of the stage's last landed task, quoted; the closes no longer wait for a heavy slot. The 03:35 close attempt and the Retarget entry above are left as written. No task moved, no stage closed, no suite run.

---

## Next action

Stage 7 (the pointer) cannot close yet: the operator signs off verification/T041.md (the Plane items: the `None → 0` sub-item quoted in the PR body, the `[DONE]`/`[FAIL]`/`[WIP]` comment on DKDEVOPS-418), posts the #526 note drafted in `memory/changelog.md`, and opens the one PR `feat/dkdevops-418-context-mode-pilot` → `release/3.0`. Then run `/dk-stage close` for **Stage 7**. It runs no suite: its full-suite evidence is the ledger gate record of T041 (run `2026-10-06T16-41-27Z-dk-implement-c857d00521d6`).
