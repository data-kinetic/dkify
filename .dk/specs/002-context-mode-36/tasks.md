# Tasks: 002-context-mode-36

<!-- One phase per delivery stage (plan.md "Project structure"), then one phase of rows held on other
repositories or people, last, so no runnable row ever waits behind a hold. Stage ranges: S1 T001–T004,
S2 T005–T016 + T035 (added 2026-10-06 from T009's findings), S3 T017–T024, S4 T025–T029, held T030–T034. Every code row carries its test file and
its planted violation (brief Verification). Sources read with `git show <sha>:<path>` from this
repository's object store: 058858bb (dk.run.v3.json), 2a80cc75 (dkify#537 shell reads), 9bbda300 /
058858bb (3.0 compaction recorder). Never edit another worktree. -->

## Phase 1 — Stage 1: the session seam (US1)

- [x] T001 [US1] [kind:code] [model:mid] Record `agent_session_id` on an attempt only when it is made inside Claude Code with `CLAUDE_CODE_SESSION_ID` set, with a planted unconditional-record test that must fail (FR-001, FR-003) — `src/dkify/taskrun.py`, `tests/unit/test_taskrun_units.py`
- [x] T002 [P] [US1] [kind:code] [model:mid] Carry the redacted gate command on every gate record and `gate.result` event, a secret in the command redacted (FR-002) — `src/dkify/gates.py`, `tests/unit/test_gates.py`
- [x] T003 [US1] [needs:T001,T002] [kind:test] [model:fast] Add both fields to the frozen attempt fixture and prove the writer, the report and the dashboard still read it unchanged (FR-003) — `tests/fixtures/task-attempt.v1.json`, `tests/unit/test_runlog.py`
- [x] T004 [US1] [needs:T003] [kind:docs] [model:fast] Add the `session-seam` ledger row naming its tests (FR-032) — `capabilities.toml`

## Phase 2 — Stage 2: usage capture and the `dk.run.v3` export (US2, US3)

- [x] T005 [US3] [kind:setup] [model:fast] Vendor `dk.run.v3.json` byte for byte from 058858bb and pin its sha256 in a test, with a planted one-byte flip that must fail (FR-015) — `schemas/dk.run.v3.json`, `tests/unit/test_run_v3_vendored.py`
- [x] T006 [US3] [needs:T005] [kind:code] [model:mid] Add the stdlib subset JSON Schema validator that returns the first failing JSON pointer and raises on any keyword it does not implement (FR-013, FR-014) — `scripts/run_usage/__init__.py`, `scripts/run_usage/schema_check.py`, `tests/unit/test_run_usage_schema.py`
- [x] T007 [US2] [needs:T006] [kind:code] [model:mid] Port dkify#537's shell-read classifier and `files_read` at 2a80cc75 into one native copy, with #537's own test table vendored as parity vectors (FR-008) — `scripts/run_usage/shell_reads.py`, `tests/fixtures/shell-reads/pr537-vectors.json`, `tests/unit/test_run_usage_shell_reads.py`
- [x] T008 [US2] [needs:T007] [kind:test] [model:mid] Record structure-only transcript fixtures from real sessions on this machine (main, subagent, compaction, Context Mode announced, absent and failed) named per Claude Code version, plus a decoy session and a planted canary (FR-004, FR-011) — `tests/fixtures/transcripts/`
- [x] T009 [US2] [needs:T008] [kind:code] [model:premium] Locate the attempt's transcript by session id and verify call, and sum its usage once per message id into five disjoint nullable buckets, scope being the file, with the planted per-line and sidechain violations (FR-004–FR-007, FR-009) — `scripts/run_usage/transcript.py`, `tests/unit/test_run_usage_transcript.py`
- [x] T010 [US2] [needs:T009] [kind:code] [model:mid] Read completed compactions in the window and count `rereads_after` per boundary through the shell-read port, with the planted per-read counting violation (FR-008) — `scripts/run_usage/transcript.py`, `tests/unit/test_run_usage_transcript.py`
- [x] T011 [US2] [needs:T010] [kind:code] [model:mid] Decide the extension cohort from the session's main transcript (announced, absent, failed server, no request record, unreadable) (FR-012) — `scripts/run_usage/transcript.py`, `tests/unit/test_run_usage_transcript.py`
- [x] T035 [US2] [needs:T011] [kind:code] [model:mid] Exclude `<synthetic>` assistant lines from usage and find verify calls made through Context Mode's shell tools (`ctx_execute` shell code, `ctx_batch_execute` commands) as well as Bash (FR-004, FR-005) — `scripts/run_usage/transcript.py`, `tests/unit/test_run_usage_transcript.py`
- [ ] T012 [US2] [needs:T011,T035] [kind:code] [model:mid] Append one `task.usage` per attempt through `dkify.emit` with recompute, unmeasured reasons, the closing count line and the pinned record fixture, never writing a path or text (FR-009–FR-011) — `scripts/run_usage/capture.py`, `scripts/run_usage/__main__.py`, `tests/fixtures/task-usage.v1.json`, `tests/unit/test_run_usage_capture.py`
- [ ] T013 [US3] [needs:T012] [kind:code] [model:premium] Project each attempt and usage revision to a validated `dk.run.v3` line on stdout or `--out`, withholding invalid and cohort-unknown attempts with exit 1, per the agreed hand-off (FR-013, FR-014, FR-016) — `scripts/run_usage/project.py`, `scripts/run_usage/__main__.py`, `tests/fixtures/run-v3/`, `tests/unit/test_run_usage_export.py`
- [ ] T014 [US2] [needs:T013] [kind:test] [model:fast] Prove `scripts/` writes the run logs only through `dkify.emit`, and that the report and dashboard read a log holding `task.usage` lines (FR-003, A-10) — `tests/unit/test_run_usage_seam.py`
- [ ] T015 [US2] [needs:T014] [kind:docs] [model:fast] File the dkify issue that moves capture into core after dkify#546, name it in the CLI docstring, and add the `run-usage` and `run-v3-export` ledger rows (FR-032) — `scripts/run_usage/__main__.py`, `capabilities.toml`
- [ ] T016 [US2] [needs:T015] [intent:verify] [kind:docs] [model:mid] Capture and export this pipeline's own attempts — the operator's (itself a subagent context) and a `dk-worker`'s — quoting attempt lines, usage records and documents, settling A-1 and A-2, and leave the main-session case an unchecked box naming who can run it (brief Verification 4) — `.dk/specs/002-context-mode-36/verification/step-4-live-capture.md`

## Phase 3 — Stage 3: the Context Mode opt-in (US4; R1 = A, R2 = C)

- [ ] T017 [US4] [kind:setup] [model:fast] Commit the pin and lock from the saved T025 patch with the lockfile tests (exact 1.0.169, the integrity, every package from the registry with an integrity, only two install scripts) (FR-017) — `scripts/context_mode/__init__.py`, `scripts/context_mode/package.json`, `scripts/context_mode/package-lock.json`, `tests/unit/test_context_mode_lock.py`
- [ ] T018 [P] [US4] [kind:test] [model:fast] Fail when any tracked or untracked path holds `node_modules/context-mode` or a `context-mode-*.tgz`, or the wheel ships anything outside `src/dkify`, with a planted path (FR-024) — `tests/unit/test_context_mode_no_package.py`
- [ ] T019 [US4] [needs:T017] [kind:code] [model:mid] Bootstrap the runtime into a generation dir with exactly the four pinned commands, verify the pinned internals, write the marker last and check it, with fake npm and node (FR-017, FR-018) — `scripts/context_mode/runtime.py`, `tests/unit/test_context_mode_runtime.py`
- [ ] T020 [US4] [needs:T019] [kind:code] [model:mid] Generate the per-session `mcp.json` (server through the sentinel wrapper) and `settings.json` (14 prefixed hooks, the deny rule, guard-parity entries), with a planted un-prefixed hook and a planted 15th (FR-019–FR-022) — `scripts/context_mode/wiring.py`, `tests/fixtures/context-mode/hooks-structure.json`, `tests/unit/test_context_mode_wiring.py`
- [ ] T021 [P] [US4] [kind:code] [model:mid] Judge writes made through Context Mode's three shell tools in the plan and tag gates, never treating a read target as an edit, with a planted shell write that must be blocked (FR-022) — `src/dkify/hooks.py`, `tests/unit/test_context_mode_guards.py`
- [ ] T022 [US4] [needs:T020,T021] [kind:code] [model:mid] Launch one session with or without Context Mode: arm from `--arm` or `lanes.json`, the health probe, the exact Claude environment, the `ask` warning and capture after exit (FR-018, FR-020, FR-023) — `scripts/context_mode/launch.py`, `scripts/context_mode/__main__.py`, `tests/unit/test_context_mode_launch.py`
- [ ] T023 [US4] [needs:T022] [kind:docs] [model:fast] Add the `context-mode-opt-in` and `context-mode-guards` ledger rows (FR-032) — `capabilities.toml`
- [ ] T024 [US4] [needs:T023] [intent:verify] [kind:docs] [model:mid] Bootstrap into the private dkify home, run SC-4's differential on Haiku without and with the opt-in, and quote scenarios 16–19 including the two-session R1 = A test (brief Verification 6) — `.dk/specs/002-context-mode-36/verification/step-6-live-opt-in.md`

## Phase 4 — Stage 4: the replay harness (US5, US6)

- [ ] T025 [US5] [kind:code] [model:mid] Port 3.0's compaction recorder for the replay's per-run settings, parity-tested on 3.0's own recorder payloads — `scripts/context_mode/replay.py`, `tests/unit/test_context_mode_replay.py`
- [ ] T026 [US5] [needs:T025] [kind:code] [model:premium] Run the serial forced-compaction replay: preconditions, alternating arms, load wait on `dkify.budget`, one process group per run, records and matrix, cleanup and leftover check, with planted leftovers of each kind (FR-025–FR-029) — `scripts/context_mode/replay.py`, `scripts/context_mode/__main__.py`, `tests/unit/test_context_mode_replay.py`
- [ ] T027 [US5] [needs:T026] [kind:docs] [model:fast] Add the `context-mode-replay` ledger row (FR-032) — `capabilities.toml`
- [ ] T028 [US5] [needs:T027] [intent:verify] [kind:docs] [model:mid] Dry-run the harness on a two-task list in a scratch 3.6 repository with a fake `claude` and dkify#607's `dkify.budget` supplied read-only from its branch in a scratch overlay (it is not on main), killing one run with `kill -9`, and quote the four rows and the empty leftover check (brief Verification 7) — `.dk/specs/002-context-mode-36/verification/step-7-replay-dry.md`
- [ ] T029 [US6] [needs:T028] [kind:docs] [model:fast] Write the default-readiness checklist with every row's state and evidence today, none blank (FR-030) — `.dk/specs/002-context-mode-36/verification/default-readiness.md`

## Phase 5 — Held on other repositories and people

- [ ] ⛔ T030 (blocked — dependent-task: X-A, 017's contract PR merging to release/3.0, owner philipp) [US3] Re-pin `dk.run.v3.json` to the release/3.0 merge commit and add the CI step that compares it with that commit's file, failing closed (FR-015) — `schemas/dk.run.v3.json`, `tests/unit/test_run_v3_vendored.py`, `.github/workflows/ci.yml`
- [ ] ⛔ T031 (blocked — dependent-task: X-A, 017's golden vectors T043, owner philipp) [US3] Vendor the `dk.run.v3` golden vectors and prove export's documents against them (FR-013) — `tests/fixtures/run-v3/golden/`, `tests/unit/test_run_usage_export.py`
- [ ] ⛔ T032 (blocked — dependent-task: X-C dk-os 012 3.6-era replay tasks and X-D dkify#607 on main) [US5] Run the 20-run replay on dk-os and commit the matrix, records and per-arm table (brief Verification 8) — `.dk/specs/002-context-mode-36/verification/replay/`
- [ ] ⛔ T033 (blocked — dependent-task: X-B dkify-ops run sync, dk-os spec 014 S5) [US3] Verify one 3.6 record stored in DK-OS staging through `GET /v1/run-records` (brief Verification 8, X-B) — `.dk/specs/002-context-mode-36/verification/x-b-stored-record.md`
- [ ] ⛔ T034 (blocked — operator-sign-off: 012's verdict and Philipp's decision on DKDEVOPS-418) [US6] Fill the readiness checklist at the verdict and record the decision (brief Verification 9) — `.dk/specs/002-context-mode-36/verification/verdict.md`
