# Tasks: 834-headless-plan-assumptions

**Issues**: refs data-kinetic/dkify#802 (DKOSPLAT-122).

<!--
Planned on 2026-10-26 against origin/main f87126ed (dkify 3.10.1). Row grammar: `dkify path templates/tasks.md`.

One stage, one PR. Lanes: the skill text (T004) changes what every automated planning run does, so it runs on premium with no fallback; the script and tests on mid with premium as the fallback; docs and the baseline on fast with mid as the fallback; the proof row on mid.

Red-first: new tests carry `@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T0NN: …")`; the check's tests import the script inside each test. Each test row records its red run in its own `research/red-first-T0NN.md`.

Core lines: 0. `src/dkify` must not change. Never edit `tests/acceptance/test_budgets.py`.

Gate: `uv run --frozen dkify task verify <T>`, through the machine's verify-slot wrapper. Never run `dkify sync` here. The live runs (T006) cost money: cap each at 3 USD, once before and once after.
-->

## Phase 1 — Setup

- [x] T001 [kind:setup] [model:fast] [fallback:mid] [intent:verify] Record the baseline: `src/dkify`'s non-blank Python line count (18,397 on f87126ed); the byte size of the rendered `dk-plan` body for claude and codex (via `render.for_agent`); that `uv run --frozen pytest tests/unit/test_ground_guidance.py tests/unit/test_skill_lint.py -q` passes; and the text of step 2 and the Rules on this head — `.dk/specs/834-headless-plan-assumptions/research/baseline.md`

## Phase 2 — Red-first tests

- [x] T002 [P] [US1] [kind:test] [model:mid] [fallback:premium] Write the guidance tests, red first, in new `tests/unit/test_headless_plan_guidance.py` (reuse the helpers of `tests/unit/test_ground_guidance.py` by import or copy of the idiom): `test_dk_plan_answers_open_markers_when_no_one_can_ask` (the step-2 block of the rendered body for claude and codex names `(source: assumption)`, `## Clarifications`, a "no person"/headless condition, `Pending` and `Stopped:` (no plan written) for facts only a person has, and still names `/dk-clarify` for the interactive case); `test_dk_plan_reports_its_assumptions` (the Output block has `Assumptions:`; the Rules allow `## Clarifications` entries as the only `spec.md` edit); `test_dk_plan_body_stays_within_the_command_budget` (≤ 9,216 bytes each agent, a control passing now); `test_dk_auto_and_dk_clarify_are_unchanged` (control, unmarked: sha256 of their source files equals constants recorded from this head). Record the red run in `research/red-first-T002.md` (FR-001–FR-004, FR-006) — `tests/unit/test_headless_plan_guidance.py`, `.dk/specs/834-headless-plan-assumptions/research/red-first-T002.md`
- [x] T003 [P] [US2] [kind:test] [model:mid] [fallback:premium] Write the check's tests, red first, in new `tests/unit/test_headless_plan_check.py` (the script is imported inside each test from `scripts/` with `importlib`; red marker `raises=AssertionError` after a `hasattr`/existence assertion): a good directory passes (`check()` returns `[]`); each planted directory fails with its own message: no `plan.md`; a marker removed from `spec.md` with no assumption entry; an entry without `(source: assumption)`; a `Pending` item answered as an assumption; a `plan.md` written while a person-only item is `Pending`; a marker still open while `plan.md` is written; and `test_the_live_runner_refuses_without_live_and_a_cap` (`run()` with no `--live` or no `--max-usd` exits 2 and starts no process). Record the red run in `research/red-first-T003.md` (FR-005; SC-002) — `tests/unit/test_headless_plan_check.py`, `.dk/specs/834-headless-plan-assumptions/research/red-first-T003.md`

## Phase 3 — Code

- [x] T004 [US1] [needs:T002] [kind:code] [model:premium] Write the skill text (plan.md, Design; D-20261026-headless-plan-assumes): edit `src/dkify/share/commands/dk-plan.md` step 2, the Rules line about `spec.md`, and the Output block, as the Design says, in the words T002 tests; replace words rather than adding paragraphs and keep the rendered body at or under 9,216 bytes for claude and codex. Remove T002's markers (FR-001–FR-004, FR-006) — `src/dkify/share/commands/dk-plan.md`, `tests/unit/test_headless_plan_guidance.py`
- [x] T005 [US2] [needs:T003] [kind:code] [model:mid] [fallback:premium] Write `scripts/headless_plan_check.py`: `check(project_dir) -> list[str]` (pure, stdlib, the four problems of the Design) and `run(argv)` (`--live`, `--max-usd N`, `--model`, `--keep`; builds the scratch project, runs `claude -p`, prints counts and file presence only, exit 0/1/2; removes the scratch project unless `--keep`). Remove T003's markers (FR-005) — `scripts/headless_plan_check.py`, `tests/unit/test_headless_plan_check.py`

## Phase 4 — Docs and proof

- [x] T006 [kind:docs] [model:fast] [fallback:mid] Record the change: `CHANGELOG.md` `## Unreleased` one bullet (headless `/dk-plan` answers open `[NEEDS CLARIFICATION]` markers as recorded assumptions and writes the plan, #802); `capabilities.toml` a new `[headless-plan]` row (status green, stage L13) with T002's and T003's test ids — `CHANGELOG.md`, `capabilities.toml`
- [x] T007 [needs:T004,T005,T006] [kind:test] [model:mid] [fallback:premium] [intent:verify] Local proof: `uv run --frozen dkify gates run` once through the verify-slot wrapper (the row's own verify is that run); `git diff origin/main -- src/dkify` empty; the live check (`python3 scripts/headless_plan_check.py --live --max-usd 3 --model sonnet`) run once with `dk-plan.md` as on f87126ed (copied from `git show f87126ed:src/dkify/share/commands/dk-plan.md` into the scratch project's skill path, so it reproduces the failure: exit 1, "no plan.md") and once with this head's: exit 0; both outputs and their cost in `research/live-before.log` and `research/live-after.log` (SC-001–SC-003) — `.dk/specs/834-headless-plan-assumptions/research/local-proof.md`, `.dk/specs/834-headless-plan-assumptions/research/live-before.log`, `.dk/specs/834-headless-plan-assumptions/research/live-after.log`, `scripts/headless_plan_check.py`, `tests/unit/test_headless_plan_check.py`
