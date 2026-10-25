# Implementation plan: Unclosed stage signal

**Feature**: `830-unclosed-stage-signal`   **Spec**: `spec.md`   **Date**: 2026-10-25

## Summary

`stage close` already knows when a stage's work is done; nothing else asks it. This feature extracts close's per-row rule into one function, `stage.blocking`, and adds `stage.unclosed`, which lists every stage that is not ✅ but whose rows have all landed or are tag-deferred, with its exit gate type, whether its CI evidence line exists, and what close would still refuse. `stage status` reports it (a JSON key and one line per stage, same exit code); the SessionStart brief names those stages in one line, reading task state only when `stage-status.md` alone shows a candidate. The stage and build skills say what to do with one.

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12, stdlib |
| Primary dependencies | none new |
| Storage | reads `stage-status.md`, `tasks.md`, the attempt log; writes nothing |
| Testing | pytest: `tests/unit/test_stage.py`, `tests/acceptance/test_tasks_graph_stage.py`, new `tests/acceptance/test_unclosed_brief.py` and `tests/unit/test_unclosed_stage_guidance.py` |
| Target platform | CLI and the SessionStart hook (Claude Code, Codex) |
| Performance goals | brief within the 80 ms hook budget; no git call without a candidate |
| Constraints | `CORE_LINES` 20,000 (18,397 used); `stage status` exit codes unchanged; no doctor code; no config key |

## Principles check

- **2 Verify before done**: one rule for close and for the signal, so the signal cannot claim a stage is done that close would refuse.
- **5 Consumer contracts**: `stage status --json` gains `unclosed` (additive); human output gains lines before the Next action; exit codes unchanged; the brief gains a line.
- **Non-negotiable — truthful enforcement**: the signal reports; it never closes a stage or changes a glyph.
- Tags: none active.

## Project structure

```
src/dkify/stage.py    + blocking(stage, rows, feature_dir) (extracted from cmd_close), unclosed(sf, view, feature_dir),
                        candidates(sf) (stage-status only); cmd_status: `unclosed` key and lines
src/dkify/hooks.py    brief(): one line from stage.unclosed when stage.candidates finds any
src/dkify/share/commands/dk-stage.md   status and close: the unclosed signal and `--stage N`
src/dkify/share/commands/dk-build.md   close bullet: an unclosed earlier stage is closed or its wait recorded
tests/unit/test_stage.py, tests/acceptance/test_tasks_graph_stage.py, tests/acceptance/test_unclosed_brief.py (new),
tests/unit/test_unclosed_stage_guidance.py (new),, CHANGELOG.md, capabilities.toml
.dk/specs/830-unclosed-stage-signal/research/{baseline.md, red-first-T002.md, red-first-T003.md, local-proof.md}
```

## Design

### Components

- **`blocking(stage, rows, feature_dir) -> (problems, deferred)`** — exactly `cmd_close`'s loop (`stage.py:355-375`): landed rows pass; ⏸ rows need a tag and, for `operator-sign-off`, a signed note; anything else is a problem with its state and reasons. `cmd_close` calls it; behaviour unchanged.
- **`unclosed(sf, view, feature_dir) -> list[dict]`** — for each stage not ✅ with at least one row (`_stage_tasks`): `problems, _ = blocking(...)`; it is unclosed when every problem is only an unsigned `operator-sign-off` (or there is none). Entry: `{number, title, exit_gate_type, evidence: bool (the Closed-by regex of stage.py:377), waits: [reason…]}` — `waits` holds the unsigned sign-offs and "exit-gate evidence" when `evidence` is false.
- **`candidates(sf) -> bool`** — from `stage-status.md` only: a non-✅ stage numbered below the pointer, or a non-✅ stage whose `STAGE_ROW` lines exist and are all ✅ or ⏸. Needs the stage block's row glyphs: `parse_text` gains a per-stage `rows` list of glyphs (the regex already exists).
- **`cmd_status`** — `payload["unclosed"] = unclosed(...)`; one human line each: `Stage 1 — Setup: every task landed, not closed — ready: dkify stage close --stage 1 --pr <N> --merge-sha <sha>` or `… — waits on: exit-gate evidence (no **Closed by** line; --no-evidence closes it as a claim)`.
- **`brief`** (`hooks.py:697-716`) — after the Next action line, when `stage-status.md` exists: `sf = stage.parse_text(text)`; if `stage.candidates(sf)`: `state.view` and `stage.unclosed`; if any: `dkify: Stage 1, 3 finished every task but are not closed — dkify stage status says what each waits on.` Every exception is swallowed (never a failed brief).

### Data model

`stage status --json` result: + `unclosed: [{number, title, exit_gate_type, evidence, waits}]`. `Stage` gains `rows: list[str]` (row glyphs) in memory only.

### Interfaces

No new command or flag. Output contract above.

### Error handling

- `state.view` raising `StateError` in the brief → no line; in `stage status` the existing error path applies (unchanged).
- Unparseable `stage-status.md` in the brief → no line.

## Testing strategy

| Requirement | Test (file) | Gate |
|---|---|---|
| FR-001, FR-002, FR-003 | `test_stage_status_names_a_stage_whose_tasks_all_landed_but_never_closed` (the reproduction: `unclosed` = Stage 1 with `exit_gate_type`, `evidence: false`, `waits: ["exit-gate evidence"]`; the human line; exit 0), `test_an_unclosed_stage_with_evidence_is_ready`, `test_an_unsigned_sign_off_is_what_it_waits_on`, control `test_open_stages_with_unlanded_tasks_are_not_unclosed` (`tests/acceptance/test_tasks_graph_stage.py`) | pytest |
| FR-004 | `test_close_and_unclosed_share_one_rule` (unit: the same rows give close's blocking list and unclosed's verdict), existing close tests unchanged (`tests/unit/test_stage.py`, `tests/acceptance/test_tasks_graph_stage.py`) | pytest |
| FR-005 | `test_the_session_brief_names_an_unclosed_stage` (new `tests/acceptance/test_unclosed_brief.py`, the stage fixture imported) | pytest |
| FR-006 | `test_the_brief_reads_no_task_state_without_a_candidate` (`tests/acceptance/test_unclosed_brief.py`: a logging `git` shim on `PATH`, no candidate: brief as today, exit 0, no `rev-list`), `test_candidates_from_stage_status_alone` (unit, `tests/unit/test_stage.py`) | pytest |
| FR-007 | `test_stage_skills_name_the_unclosed_signal` + planted body (`tests/unit/test_unclosed_stage_guidance.py`), `test_skill_lint.py` | pytest |
| FR-008, SC-004 | `test_core_line_budget`; empty `git diff f87126ed -- src/dkify/doctor.py src/dkify/config.py` | pytest, local proof |

Red-first as in 828 (xfail strict, AssertionError; `hasattr` first for new functions).

## Rollout

One PR, closes #824. Additive output only. Reversal: revert.

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 1 | D-20261025-unclosed-stage-signal: status and brief list stages whose work is done by close's own rule but are not ✅, with what they wait on | the incident's question is exactly "waiting on evidence, or never closed?" | a non-zero exit (breaks the contract); glyph-only detection (glyphs lag; the checkbox is not landed); auto-closing (a close needs evidence or a person) |

## For Nick (the PR asks)

- None required: additive output.

## Risks

- A brief with a candidate on a repository with a long history pays one `git rev-list HEAD` — only in an already-inconsistent state; measured cost is in the local proof.
- `dk-build.md` is 221 bytes under the lint cap — the change replaces words; the lint test enforces it.
