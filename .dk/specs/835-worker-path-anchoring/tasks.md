# Tasks: 835-worker-path-anchoring

**Issues**: refs data-kinetic/dkify#840 (closes it only if the leak is fully fixed: it is detected and explained, not prevented in the tool).

<!--
Planned on 2026-10-26 on 828 Stage 1's head (#910, 4feedc43). Stacked on #910: it needs the active-wave record and the guard. Row grammar: `dkify path templates/tasks.md`.

One stage, one PR. Lanes: the guard message (T003) changes a hook every session runs, so it runs on premium with no fallback; tests and the report warning on mid with premium as the fallback; docs and the baseline on fast with mid as the fallback.

Red-first: new tests carry `@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T0NN: …")`. Core lines: estimate +12 on 18,534 (#910's head). Never edit `tests/acceptance/test_budgets.py`. No doctor code, no configuration key.

Gate: `uv run --frozen dkify task verify <T>` through the verify-slot wrapper. Never run `dkify sync` here.
-->

## Phase 1 — Setup

- [x] T001 [kind:setup] [model:fast] [fallback:mid] [intent:verify] Record the baseline: `src/dkify`'s non-blank Python line count on this head (18,534); that `uv run --frozen pytest tests/unit/test_wave_guard.py tests/acceptance/test_swarm.py tests/unit/test_skill_lint.py -q` passes; the byte sizes of the rendered `dk-worker` and `dk-swarm` bodies for claude and codex; and what the wave guard's block message says today for a relative path into a declared file (run it with a hand-made payload as `tests/unit/test_wave_guard.py` does and paste the message) — `.dk/specs/835-worker-path-anchoring/research/baseline.md`

## Phase 2 — Red-first tests

- [x] T002 [US1] [US2] [US3] [kind:test] [model:mid] [fallback:premium] Write the tests, red first, in new `tests/unit/test_worker_paths.py` (helpers imported from `tests/acceptance/test_swarm.py` and `tests/unit/test_wave_guard.py` the way the latter does): `test_a_blocked_relative_path_names_the_worker_worktree_path` (a prepared lane declaring `src/a.py`; a payload with the lead cwd and relative `src/a.py`: exit 2 and stderr names `<worktree>/src/a.py` and "relative path"); control `test_the_absolute_worktree_path_is_not_blocked` (passes now, unmarked); `test_report_warns_when_the_edit_landed_in_the_lead_checkout` (lane done with an unchanged worktree, the lead tree has an uncommitted change to the declared file: the report exits as before, records the outcome, and prints one warning naming the file and the worktree; also under `warnings` in `--json`); controls `test_no_warning_when_the_lane_changed_files` and `test_no_warning_without_a_lead_change` (unmarked); `test_the_brief_states_the_absolute_path_rule`; `test_worker_and_swarm_texts_state_the_absolute_path_rule` (rendered `dk-worker` and `dk-swarm` for claude and codex name "absolute path" and "relative"; each within 9,216 bytes). Each test reaches its failing point through an assertion. Record the red run in `research/red-first-T002.md` (FR-001–FR-003) — `tests/unit/test_worker_paths.py`, `.dk/specs/835-worker-path-anchoring/research/red-first-T002.md`

## Phase 3 — Code

- [x] T003 [US1] [needs:T002] [kind:code] [model:premium] Add the worker's path to the wave guard's block message (plan.md, Design): in `hooks.wave_guard`, the BLOCKED text also gives `<root>/.dk/runs/<run>/worktrees/<task>/<rel>` and one clause that a relative path or bare file name resolves against the lead's checkout; wording keeps every phrase `contracts/hook-messages.md` of 828 already pins. Remove the message test's marker. Record the core count in the commit message (FR-001, FR-004) — `src/dkify/hooks.py`, `tests/unit/test_worker_paths.py`
- [x] T004 [US2] [US3] [needs:T002] [kind:code] [model:mid] [fallback:premium] Add the report warning and the brief line (plan.md, Design): in `swarm.report`, after recording a `done` outcome, compare the lane worktree's `git status --porcelain` with the lead checkout's status for the lane's declared files and warn (stderr and `warnings` in `--json`) without changing the recorded outcome or exit code; in `brief_text`, one line under the Worktree line stating the rule. Remove the markers. Record the core count in the commit message (FR-002, FR-003, FR-004) — `src/dkify/swarm.py`, `tests/unit/test_worker_paths.py`

## Phase 4 — Docs and proof

- [x] T005 [kind:docs] [model:fast] [fallback:mid] State the rule in words: one sentence in `dk-worker.md` (item 1: pass file tools the absolute path inside the worktree; a relative path or bare file name resolves against the lead's checkout) and one in `dk-swarm.md` step 2's prompt line; `CHANGELOG.md` `## Unreleased` one bullet (#840); `capabilities.toml` a `[worker-path-anchoring]` row with T002's test ids; keep both rendered bodies within 9,216 bytes and add `amend`-style entries if `tests/unit/test_skill_lint.py` needs any — `src/dkify/share/agents/dk-worker.md`, `src/dkify/share/commands/dk-swarm.md`, `CHANGELOG.md`, `capabilities.toml`, `tests/unit/test_worker_paths.py`
- [ ] T006 [needs:T003,T004,T005] [kind:test] [model:mid] [fallback:premium] [intent:verify] Local proof: `uv run --frozen dkify gates run` once through the verify-slot wrapper (the row's own verify is that run); `test_core_line_budget` and the measured delta against +12; `git diff 4feedc43 -- src/dkify/doctor.py src/dkify/config.py` empty; T002's tests as the reproduction: `git stash`-free check that they fail on 4feedc43 (copy `tests/unit/test_worker_paths.py` into a scratch checkout of 4feedc43 with its markers removed, run, delete by exact name) and pass here; a real two-checkout check by hand in a scratch repo: prepare a wave, run `python -m dkify hook plan-gate` with the lead cwd and a relative path, read the message — `.dk/specs/835-worker-path-anchoring/research/local-proof.md`
