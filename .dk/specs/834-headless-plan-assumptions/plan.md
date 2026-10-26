# Implementation plan: Headless /dk-plan answers open markers as assumptions

**Feature**: `834-headless-plan-assumptions`   **Spec**: `spec.md`   **Date**: 2026-10-26

## Summary

Skill text and one script. `src/dkify/share/commands/dk-plan.md` step 2 gains a branch for a run with no person to answer; `scripts/headless_plan_check.py` proves it with a headless run; tests hold the words and the check's logic. No `src/dkify` Python change: 0 core lines.

## The budget question

None: no core line. `CORE_LINES` 20,000; the feature adds none.

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12 for the script and tests (stdlib only); Markdown for the skill |
| Dependencies | none new; the live runner calls `claude -p` and needs it on PATH |
| Storage | none |
| Testing | `tests/unit/test_headless_plan_guidance.py` (the words, rendered for claude and codex, size within 9 KiB), `tests/unit/test_headless_plan_check.py` (`check()` on good and planted directories) |
| Constraints | `/dk-auto`, `/dk-clarify` unchanged; interactive `/dk-plan` unchanged; rendered body ≤ 9,216 bytes |

## Principles check

- **2 Verify before done**: the live run fails on main and passes on the branch; the planted-failure tests prove `check()` can fail.
- **5 Consumer contracts**: `/dk-plan`'s output block gains one optional line; its steps keep their numbers.
- **Non-negotiable — truthful enforcement**: the skill says in words what it does; the script is a manual proof, not a gate, and says so.

## Project structure

```
src/dkify/share/commands/dk-plan.md           step 2, Rules, Output
scripts/headless_plan_check.py                check(dir) -> [problems]; run(--live --max-usd N)
tests/unit/test_headless_plan_guidance.py     the words
tests/unit/test_headless_plan_check.py        check() cases
CHANGELOG.md, capabilities.toml               one bullet, one row
```

## Design

Step 2 becomes: if the spec has open markers or `Pending` clarifications that change scope, security or UX, then (a) with a person to ask, stop and name them (today); (b) with no person to ask (no question tool, or a `-p`/`exec` run), answer each ordinary reversible one as `/dk-clarify --auto` does, write the entry under `## Clarifications` with `(source: assumption)` and a one-line rationale, remove the marker from the spec text, and continue; a marker that needs facts only a person has stays `Pending`, no `plan.md` is written, and the output ends `Stopped: <the marker, why a person is needed>` (as `/dk-auto` step 7 stops). Rules: `spec.md` is never changed except `## Clarifications` entries this way. Output gains `Assumptions: <n> (listed under Clarifications in spec.md — review them)` when n > 0.

`check(dir)` returns problems: no `plan.md` while no `Pending` person-only item explains it (with one, it expects no `plan.md`); any `[NEEDS CLARIFICATION]` left in `spec.md` with no matching assumption entry for it; an assumption entry with no `(source: assumption)`; a `Pending` item with an assumption entry; a `plan.md` written while a person-only item is `Pending`. The live runner builds a scratch project (`dkify init`, a `spec.md` with one ordinary open marker), runs `claude -p "/dk-plan <feature>" --max-budget-usd N --model sonnet` there, then calls `check()`; it prints counts and file presence only.

## Testing strategy

| Proves | Test |
|---|---|
| FR-001–FR-004 words | `test_headless_plan_guidance.py` |
| FR-005 | `test_headless_plan_check.py` (good, no plan, unrecorded answer, bad source, pending answered) |
| SC-001 | the proof row's live runs |

## Rollout

One PR, Refs #802 and DKOSPLAT-122. Skill text reaches consumers on their next `dkify sync`.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| 1 | D-20261026-headless-plan-assumes: headless `/dk-plan` records assumptions and plans, and stops with `Stopped:` on a person-only question, as `/dk-auto` does (Philipp, K2, 2026-10-25) | no plan with a "success" is a silent failure; `/dk-auto` already does it | exit non-zero (still no plan); detect headless in code (core lines) |
| 2 | D-20261026-headless-plan-proof: a script with a pure `check()` and a live runner, used once before and once after | a model run is too slow for the gate; a skill cannot be proven by words alone | words-only test; a mocked model |

## Risks

- "No person to ask" is judged by the model from its tools; a run that misjudges asks and stops as today (safe direction).
- A live run's cost and variance: one run each side proves the direction, not a rate; the body says so.
