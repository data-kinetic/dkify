# Implementation plan: Operator signals

**Feature**: `823-operator-signals`   **Spec**: `spec.md`   **Date**: 2026-10-21

## Summary

`dkify stage status` gains three read-only signals, in its JSON payload and in its human text before the Next action line: the open dated items in the feature's verification notes (`- [ ] Due <time> — <text>`, overdue ones marked), the task ids `build-plan.md` does not name, and the task ids no stage contains. Its exit code and the JSON result's place as the last line are unchanged (#757). A project with no active error-severity tag and `check.require_tags` not false is told so in the AGENTS block and by `dkify doctor`, with both ways out; `dkify check` keeps failing closed (#758). Three skills write and read the signals: `/dk-stage defer` writes due lines, `/dk-build` checks the tags leg before any code and reports the signals at a sign-off stop, `/dk-constitution` names the zero-tag consequence. The core lines it adds are paid back first.

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12, stdlib only (`datetime.fromisoformat` reads `Z` and offsets) |
| Primary dependencies | none new |
| Storage | reads `verification/*.md` and `build-plan.md` in the feature dir; writes nothing |
| Testing | `uv run --frozen pytest`; unit tests in `tests/unit/`, black-box through the CLI in `tests/acceptance/test_tasks_graph_stage.py` (its `project` fixture) |
| Target platform | the `dkify` CLI on macOS and Linux |
| Performance goals | `stage status` reads a few small files more; no hook path changes (`tags` is imported lazily by sync and doctor) |
| Constraints | `CORE_LINES = 15350`, 0 free on `1ea45a55` (trim, not raise); skill bodies ≤ 9 KiB (`dk-build.md` has 298 bytes free); the plane plugin's stage-status contract (`tests/unit/test_stage_contract.py`) |

No `NEEDS RESEARCH` remains.

## Principles check

- **1 Plan before code**: this plan; one task, one commit; one stage and one PR.
- **2 Verify before done**: red-first tests for every signal and every text, with planted overdue, future, done and unreadable items, and a planted stale plan.
- **3 Portable, agent-native core**: plain files in the feature dir; no clock service, no network.
- **4 Predictable scaffolding**: sync renders one different sentence in the principle-tag section; nothing else moves.
- **5 Protect consumer contracts**: `stage status` keeps its exit codes and every existing JSON field; three keys are added (the plane plugin reads only named fields). `dkify check` is unchanged. `dkify doctor` gains a warning, so a project with no enforcing tag whose doctor was otherwise clean now exits 1 (UPGRADING.md).
- **6 Optional integrations**: none touched.
- **Non-negotiables**: no new dependency; the budget holds (payback row first).
- **Tags**: none active in this repository.

## Project structure

```
src/dkify/stage.py                        due-line reader beside signed_off(); cmd_status: due, build_plan_missing, unstaged
src/dkify/tags.py                         unenforced(cfg): no active error-severity tag and check.require_tags not false
src/dkify/context.py                      agents_block(): the principle-tag section's text for the unenforced case and the all-inactive case
src/dkify/doctor.py                       run(): one warning when tags.unenforced(cfg)
src/dkify/share/commands/dk-stage.md      defer mode: write a time-based follow-up as a due line
src/dkify/share/commands/dk-build.md      Start: tags preflight; Stop: report due items; Phase 1: re-run the plan when status says it is stale
src/dkify/share/commands/dk-constitution.md  report: zero enforcing tags means check fails; both fixes
src/dkify/share/templates/stage-status.md the parser comment names the due-line grammar
tests/unit/test_stage.py                  due-line parsing (open, done, date-only, offset, unreadable)
tests/acceptance/test_tasks_graph_stage.py  status signals through the CLI; exit code and last line unchanged
tests/unit/test_tags_unenforced.py        new: unenforced(), the AGENTS texts, doctor's warning, check's leg unchanged
tests/unit/test_operator_signal_guidance.py  new: the three skills name the grammar, the preflight and the fixes
CHANGELOG.md, UPGRADING.md, capabilities.toml
.dk/specs/823-operator-signals/research/  repro-757.sh/.log, repro-758.sh/.log (done), baseline.md, payback.md, red-first.md, local-proof.md
```

## Design

### Components

- **`stage.DUE`** — `^-\s*\[(?P<done>[ xX])\]\s*Due\s+(?P<at>\S+)\s*[—–-]\s*(?P<what>.+)$` (multiline).
- **`stage.due_items(feature_dir, now) -> list[dict]`** beside `signed_off` (`stage.py:169`): for each `verification/*.md` sorted by name, each open match → `{"task": <stem>, "due": <at as written>, "what": <text>, "overdue": bool | None}`. `overdue` is `None` when `at` does not parse; a bare date is due at the end of that UTC day; a naive date-time is read as UTC. Sorted by time, unreadable ones last.
- **`cmd_status`** (`stage.py:243-267`) after the rows:
  - `due = due_items(feature_dir, time.time())`;
  - `build_plan_missing`: when `feature_dir / "build-plan.md"` exists, the ids in `view.tasks` that no `parse_range` pair over the plan's text contains, else `None`;
  - `unstaged`: the ids in `view.tasks` that no stage in `sf.stages` contains;
  - payload gains `due`, `build_plan_missing`, `unstaged`; the human text gains, before `Next action:`, `Due: T002 2026-10-20T05:40Z OVERDUE — <what>` per item, `build-plan.md does not name T003: re-run /dk-analyze --for-build`, and `not in any stage: T003 — /dk-stage replan` (contracts/operator-signals.md §2). No `emit.warn`: the JSON result stays the last line and the exit code is computed as today.
- **`tags.unenforced(cfg) -> bool`**: `config.get(cfg, "check.require_tags") is not False and not any(t["active"] and t["severity"] == "error" for t in load(cfg, strict=False)[0])`.
- **`context.agents_block`** (`context.py:53-61`): rows = the active tags' table rows; with rows, the table as today; without, "No principle tags are active." Then, when `tags.unenforced(cfg)`: "`dkify check` fails its tags leg until an error-severity tag is active: `/dk-constitution` adds them (`dkify constitution recommend`), or `dkify config set check.require_tags false` if this project has none on purpose." Otherwise the existing "`dkify tag list` shows what can be added." when there are no rows.
- **`doctor.run`**: `check(not tags.unenforced(cfg), "warn", "no active error-severity tag: `dkify check` fails its tags leg", <the same two fixes>)`, only when `cfg` loaded, next to the config findings.
- **Skills** (`dk-stage.md` defer mode, `dk-build.md` Start step 1, Phase 1 and the Stop list, `dk-constitution.md` steps 6 and Output, `templates/stage-status.md` comment): wording in contracts/operator-signals.md.

### Data model

No stored data. The JSON additions and the due-line grammar are in `contracts/operator-signals.md`.

### Interfaces

`contracts/operator-signals.md`: the due-line grammar, `stage status`'s new keys and human lines, the AGENTS texts, doctor's warning, and the skill sentences.

### Error handling

| Case | Handling |
|---|---|
| No `verification/` directory or no due lines | `due: []`, no lines. |
| A due time that does not parse | listed with `overdue: null`, printed as `UNREADABLE TIME`. |
| An unreadable verification file (permissions, encoding) | skipped with `errors="replace"` reading; a file that cannot be opened is skipped (status must not fail on a note). |
| No `build-plan.md` | `build_plan_missing: null`, no line. |
| tags table malformed | `load(strict=False)` drops the bad tag; `check` already reports the problem; `unenforced` decides on what loads. |

## Testing strategy

Red-first (`xfail(strict=True, raises=…)` until the change row; the test row records the red run in `research/red-first.md`). Functions that do not exist yet are fetched inside each test (`getattr(stage, "due_items")`), so the red run fails as `AttributeError`, not as a collection error.

| Test | Proves |
|---|---|
| `test_due_lines_open_done_and_unreadable` (unit; open, `[x]`, `[X]`, date-only, offset, naive, garbage time, en dash and hyphen) | FR-001, FR-002 |
| `test_due_items_are_sorted_and_marked_overdue_against_now` (unit; fixed `now`) | FR-001 |
| `test_stage_status_lists_due_items_and_stale_signals` (acceptance; planted 2020 and 2099 due lines, a ticked one, `build-plan.md` naming `T001-T002`, a new T003; human and `--json`) | FR-001, FR-003–FR-005, SC-001 |
| `test_stage_status_signals_change_no_exit_code_and_stay_before_the_result` (acceptance; exit 0, JSON last line is the result, human last line is `Next action:`) | FR-006, SC-003 |
| `test_stage_status_without_notes_or_plan_is_unchanged` (acceptance; `due == []`, `build_plan_missing is None`, `unstaged == []`, human text as today) | FR-004, FR-006 |
| `test_a_range_in_the_build_plan_names_every_id_in_it` (unit or acceptance) | FR-004 |
| `test_unenforced_follows_the_check_leg` (unit; no tags, all inactive, warn-only, one error tag, `require_tags = false`) | FR-007, FR-009 |
| `test_agents_block_says_check_fails_without_an_enforcing_tag` (unit; the four configurations above; no empty table) | FR-007, SC-002 |
| `test_doctor_warns_once_without_an_enforcing_tag` (unit, `cli.main(["doctor"])` as `test_doctor_hygiene.py` does) | FR-008, SC-002 |
| `test_check_still_fails_closed_on_zero_tags` (control, unmarked: passes when written) | FR-009 |
| `test_skills_name_the_signals` (unit; `dk-stage.md` names `- [ ] Due`, `dk-build.md` names the tags preflight and `stage status`'s due items, `dk-constitution.md` names `check.require_tags`) | FR-010–FR-012 |
| `tests/unit/test_skill_lint.py` (existing: ≤ 9 KiB, known CLI commands) | FR-013 |
| `tests/unit/test_stage_contract.py` (existing: the plane plugin's reads) | SC-003 |
| `test_core_line_budget` + the measured count | FR-013, SC-004 |

Gate: the repository's configured gate through `dkify task verify`, started through the machine's slot wrapper as the lane's prompt says.

## Rollout

- One stage, one PR. #757 and #758 are independent; if review wants them apart, the stage splits at the #758 rows without renumbering (both depend only on the payback row).
- Reversal: revert the PR. Due lines written by agents meanwhile stay as plain checklist lines in the notes.

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 1 | D-20261021-due-lines-in-verification: `- [ ] Due <ISO time> — <what>` in `verification/<TID>.md`, listed by `stage status` | several follow-ups per note, each with a done state; the grammar agents already use | a `**Due**:` field; free-text dates; a separate due file |
| 2 | D-20261021-stale-plan-by-ids: the build plan is stale when `tasks.md` has an id it does not name | every `task verify` commits a tick, so time comparisons always say stale | last-commit time; mtime; a stored hash |
| 3 | Signals never change `stage status`'s exit code or last line | `/dk-build` and the plane plugin read status | warnings via `emit.warn`; exit 1 on overdue |
| 4 | D-20261021-zero-tags-told-early: keep check's fail-closed leg; say it in the AGENTS block, doctor and the skills | the triage's ruling; the leg is pinned by tests | relaxing `require_tags`; a check exit change |
| 5 | Payback first, in files no other open work changes | the budget test runs in every task's gate; 821 and 822 are planned beside this | raising the budget (D-20261018-core-budget-15000: trim, not raise) |

## For Nick (the PR asks)

- **The due-line grammar** becomes something agents write and `stage status` reads. Recommended: accept as above. Alternative: a `**Due**:` field (simpler, one date per note).
- **Doctor's new warning** makes doctor exit 1 on a project with no enforcing tag that has not opted out. Recommended: accept (check already fails there). Alternative: an info note (no exit change).

## Risks

- An agent writes a due line in another shape and nothing lists it — the `/dk-stage` and template wording name the grammar, and an unreadable time is listed rather than dropped.
- A hand-written `build-plan.md` that names tasks by description only would be called stale — `/dk-analyze --for-build` writes ids; the fix line names the command that rewrites it.
- `dk-build.md` crosses 9 KiB — the skill row measures it and trims within the same body.
- A rebase against 821 in `doctor.run` (both add one finding) — different hunks; whichever lands second keeps both.
