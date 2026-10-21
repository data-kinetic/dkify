# Research: Operator signals

## R0 — Reproductions on a clean DKIFY_HOME

Both scripts take an empty scratch directory and a dkify checkout, set `DKIFY_HOME` and `HOME` inside the scratch directory, and run that checkout's dkify on `origin/main` `1ea45a55` (dkify 3.10.1). Run on 2026-10-21.

### #757 — `research/repro-757.sh`, output `research/repro-757.log`

A feature with T001 landed and T002 held (`operator-sign-off`), Stage 1 ranged `T001-T002` with T002 deferred, `verification/T002.md` holding "24 h re-check due 2026-10-20T05:40Z" and a blank `**Signed-off-by**:`, a `build-plan.md` committed on 2026-10-19, then a review row T003 appended to `tasks.md` and committed on 2026-10-20.

- `dkify stage status` prints the stage, T001 landed, T002 held and the Next action. Nothing about the re-check, though it was a day overdue. **Reproduced.**
- `dkify --json stage status` has no field for it: keys are `counts, current_stage, dashboard, feature, next_action, next_action_ok, pipeline_state, stage, stage_status_exists, tasks`. **Reproduced.**
- Nothing says `build-plan.md` predates T003. **Reproduced.**
- **Found beyond the report**: T003 does not appear in `stage status` at all, because no stage's task range contains it. `stage close` checks only the rows in the stage's range, so a review row added this way would never be checked by any close.
- `dkify stage next` says "nothing runnable in Stage 1", while T003 is runnable in the feature.

### #758 — `research/repro-758.sh`, output `research/repro-758.log`

A fresh repository, `dkify init --agents claude`:

- init prints "Next: /dk-constitution, then /dk-specify <brief>."; AGENTS.md's principle-tag section reads "No principle tags are active. `dkify tag list` shows what can be added." **Reproduced**: presented as a normal state.
- The session brief (`dkify hook brief`) says nothing about tags.
- `dkify doctor` exits 1 for other reasons on the scratch machine, and none of its findings mentions tags. **Reproduced.**
- `dkify check` exits 1: `FAIL  tags  no active error-severity tag, so no tag ran: add or activate one (`dkify tag list`), or set check.require_tags = false if this project has none on purpose`. `check.require_tags` is `true` by default. **Reproduced**, as the triage says: intended behaviour, unannounced.
- **Found beyond the report**: with one tag added and set `active = false`, AGENTS.md renders an empty table (header only, no rows), and check fails the same way. `context.agents_block` (`context.py:53-61`) tests "any tag configured", not "any tag active".
- Where `/dk-build` meets check today: only at stage exit (`dk-build.md` Phase 2 step 6) and as a stop condition when check fails "for a reason no task in the stage owns". Nothing runs it before the first task.

## R1 — The due-item grammar

**Decision**: `- [ ] Due <time> — <text>` lines in `verification/<TID>.md`, ticked (`- [x]`) when done. `<time>` is ISO 8601: `YYYY-MM-DDTHH:MM[:SS]Z`, with an offset, or a bare date (due at the end of that UTC day). The separator is an em dash or a hyphen, as in `stage-status.md`'s rows.
**Rationale**: a sign-off note can carry several follow-ups (a 24 h and a 7-day re-check), each needs a done state, and checkbox rows are already how `tasks.md` and the checklist template mark open work. `datetime.fromisoformat` (3.11+) reads `Z` and offsets; nothing new is imported.
**Alternatives considered**: one `**Due**:` field per note (one date, no done state); dates found in free text (#757's note has a deploy time and a due time side by side); a separate `due.md` per feature (a second place to look; the note is where the operator already writes).

## R2 — Where status reads, and what must not change

- `stage.cmd_status` (`stage.py:243-267`) builds the payload and the human lines; the Next action line is printed last and the JSON result is the last stdout line. `tests/unit/test_stage_contract.py` runs `--json stage status` on the plane plugin's captured fixture, asserts exit 0 and reads the last line; it compares only the fields the plugin reads (`READ_TOP`, `READ_STAGE`, task ids), so new keys are safe, but a warning event printed after the result would break it. The signals therefore go into the payload and into the human text before the Next action line, never through `emit.warn`.
- `signed_off` (`stage.py:169-174`) already reads `verification/<TID>.md`; the due reader sits beside it.
- `Stage.contains` (`stage.py:71-73`) and `parse_range` (`stage.py:97-104`) give "no stage contains" and the range reading of `build-plan.md` for free.

## R3 — "build-plan.md is older than tasks.md"

**Decision**: by content: a task id in `tasks.md` that `build-plan.md` does not name, singly or inside a range (`parse_range` over the plan's text).
**Rationale**: `/dk-analyze --for-build` writes every task into the plan (each wave's tasks, each task's lane: `dk-analyze.md`, "build-plan.md holds"). Time does not work: every `dkify task verify` commits the tick in `tasks.md`, so its last commit is newer than the plan's after the first landed task; mtimes change on clone and checkout.
**Cost**: an edit to an existing row (a new `[needs:]` or lane) is not caught. `dk-build.md`'s own rule ("re-run whenever `tasks.md` is newer than `build-plan.md`") has the same tick problem; the skill row rewrites it to point at the status signal and keeps "after you change an existing row's lane or dependencies" as the agent's judgement.
**Alternatives considered**: last-commit time excluding tick-only commits (needs a diff per commit; many lines); a hash of `tasks.md` without checkboxes stored in the plan (a format the plan does not have; `/dk-analyze` would have to write it).

## R4 — Zero enforcing tags (#758)

- `check.leg_tags` (`check.py:67-78`): `active = [t for t in loaded if t["active"] and t["severity"] == "error"]`; zero and `check.require_tags` not false → FAIL. Kept as is (FR-009; `tests/unit/test_check.py:30-37` pins both outcomes). `check.py` is also changed by PR #806 and by #747's trace work, so this feature does not touch it.
- A small predicate in `tags.py` (`unenforced(cfg) -> bool`, the same two conditions, `tags.load(cfg, strict=False)`) feeds the AGENTS block and doctor. `tags.py` is imported lazily inside both (no hook path).
- AGENTS block: the principle-tag section is excluded from `AGENTS_BLOCK_BUDGET` (`doctor.py`, the `### Principle tags` strip), so a longer sentence costs no context budget.
- Doctor: a `warn` beside the other config findings. A fresh project already gets doctor's "no workflow runs `dkify check`" warning, so doctor exiting 1 there is not new; a project that opted out never sees it.
- This repository sets `check.require_tags = false` (`.dk/config.toml`), so its own AGENTS block keeps today's text and the dogfood render does not drift.
- `dkify init`'s closing line (`scaffold.py:348`) is left alone: it already sends the user to `/dk-constitution`, and feature 821 changes `scaffold.py`.

## R5 — Skill bodies and their budget

`MAX_BYTES = 9 * 1024` (`tests/unit/test_skill_lint.py:16`). On `1ea45a55`: `dk-build.md` 8,918 bytes (298 free), `dk-stage.md` 5,928, `dk-constitution.md` 4,591. `dk-build` needs about 190 bytes (the tags preflight in Start step 1, the due items in the sign-off stop, the build-plan rule rewritten shorter); the skill row measures it and trims within `dk-build.md` if it would pass 9,216. PR #806 changes one line each of `dk-stage.md` (init step 2) and `dk-tasks.md`, not the lines this feature changes (defer mode); feature 822 changes `dk-tasks.md` step 4.

## R6 — Core lines

**Estimate**: `stage.py` +17 (the due regex and reader 7, the plan and unstaged signals 4, payload and human lines 6); `tags.py` +3; `context.py` +3; `doctor.py` +3. About +26 against 15,350 on `1ea45a55`, with 0 free.
**Payback**: at least 30, landed before any addition (the budget test runs in every task's gate). First in the files this feature touches (`stage.py`, `tags.py`, `context.py`); then in the pool reserved for this feature, which no open branch or other planned feature changes: `harness.py`, `watch.py`, `feedback.py`. Feature 821 draws on `doctor.py`, `scaffold.py`, `render.py` and its own pool (`usage.py`, `gitsrc.py`, `marketplace.py`); 822 frees lines in `swarm.py` and `nudge.py`; `743-remote-gates` changes `taskrun.py`, `report.py`, `gates.py`, `config.py`, `cli.py`; #806 changes `check.py`, `ground.py`, `validate.py`; #747 will change `check.py`, `install.py`, `taskrun.py`.
