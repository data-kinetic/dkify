# Implementation plan: Uncapped gate share

**Feature**: `833-uncapped-gate-share`   **Spec**: `spec.md`   **Date**: 2026-10-25

## Summary

Today an `[gates] extra` gate with no `workers` asks the machine's gate budget for every slot, and the preset's test gate asks for `min(4, budget)`, which is every slot on budgets of 4 or fewer. This feature gives every gate that declares no worker count one default share, `min(4, ⌈budget/2⌉)`, chosen in `gates.configured()` where #734 already sizes the preset gates. The allocator (`budget.hold()`), its file protocol and its reuse paths stay as they are, so the share applies when a gate takes slots and a nested gate keeps running inside its grant with the lesser of its request and that grant. `dkify gates list` names each gate's slots, and the upgrade guide says what changed and how to keep the old grant.

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12, stdlib |
| Primary dependencies | none new |
| Storage | the existing `dk.gate-budget.v1` files under `<dk home>/gate-budget/`; no format change |
| Testing | pytest: `tests/unit/test_gates.py` (configured requests), `tests/acceptance/test_gate_budget.py` (black-box, two sessions on one `DKIFY_HOME`) |
| Target platform | macOS and Linux |
| Performance goals | none: the share is arithmetic on a value `configured()` already computes |
| Constraints | `CORE_LINES` 20,000 (18,397 used on f87126ed; 18,436 with #906); no doctor code; no config key; `budget.py` and the `dk.gate-budget.v1` protocol unchanged |

## Principles check

- **1 Plan before code**: seven rows, one stage, one PR.
- **2 Verify before done**: the red-first tests fail on f87126ed by assertion (the undeclared gate is granted 4 of 4; its request is `None`); the existing nested, FIFO and declared-request tests are controls. The local proof measures this repository's own gate at the new share.
- **3 Portable core**: no new process, file or platform branch.
- **4 Predictable scaffolding**: the packaged config text changes; no user file is rewritten.
- **5 Consumer contracts**: `gates list --json` reports a number where it reported `null` for an undeclared extra gate (additive narrowing) and gains a `budget` key; the text line gains its slots at the end; the grant an undeclared gate gets is smaller, which the changelog and upgrade guide state with the fix. The `dk.gate-budget.v1` file protocol shared with dkify 3.0 is unchanged.
- **6 Optional integrations**: untouched.
- **Non-negotiable — truthful enforcement**: the share bounds slots, not CPU; the spec, the upgrade guide and the config text say so.
- Tags: none active (`check.require_tags = false`).

## Project structure

```
src/dkify/gates.py                       configured(): one default share for the preset's test gate and every extra gate
                                         without `workers` (:213-215); cmd_list(): "<n> of <budget> slots" on each text line,
                                         "budget" in its JSON (:630-657); module docstring (:23-27), SERIAL_PRESETS comment (:51),
                                         Gate.workers (:81)  [line numbers: f87126ed]
src/dkify/share/config.defaults.toml     [gates] `extra` and `budget` comments: the default share
tests/unit/test_gates.py                 the share over budgets 1-16; declared requests kept; #734's test expectations
tests/acceptance/test_gate_budget.py     two undeclared sessions side by side; an undeclared nested gate in a larger grant, in
                                         the same home and (with #906) in another; gates list names slots; three tests that
                                         relied on the old default made explicit
.dk/config.toml                          pytest timeout_s, only when the measured gate needs it (T007)
CHANGELOG.md, UPGRADING.md, capabilities.toml
.dk/ground/gate-budget.md                re-grounded after the change (T006)
.dk/specs/833-uncapped-gate-share/research/{baseline.md, red-first-T002.md, red-first-T003.md, local-proof.md}
```

## Design

### Components

- **`configured()`** (`gates.py:202-220`) — `share = min(4, (budget.size(cfg) + 1) // 2)` replaces `min(4, budget.size(cfg))` at :213. Preset gates keep `1 if g.name in SERIAL_PRESETS else share`. The extra gates are appended as `replace(g, workers=g.workers or share)` (:215), so every gate `configured()` returns carries a request. The comment names #734 and #870.
- **`Gate.workers`** (`gates.py:81`) — comment: the request; `None` only until `configured()` gives it the default share.
- **Module docstring** (`gates.py:23-27`) and **`SERIAL_PRESETS` comment** (:51) — the share replaces "min(4, budget)" and "unset = all".
- **`cmd_list`** (`gates.py:630-657`) — each text line ends with `  <min(workers, budget)> of <budget.size(cfg)> slots`, after `[<source>]`, so `test_gate_lanes.py`'s substring still matches and a request above the budget shows what the budget can grant. The JSON result gains `"budget"` beside `gates`; each gate is `as_dict()` as today, now with a number for every gate's `workers` (its request).
- **`budget.hold()`** — unchanged. `want=None` still means the whole budget at the allocator; no configured gate passes it. Both reuse paths (#730's same-directory reuse, #906's ancestor grant) keep `min(want, reused)`, which gives FR-005.

### Data model

No change to slot or ticket files. `gates list --json`: `workers` is an integer for every gate, and the result has `budget`.

### Interfaces

- `dkify gates list` text: `  <name> <run>  (timeout <t>s)[scope][policy]  [<source>]  <n> of <budget> slots`, `<n>` = `min(workers, budget)`. JSON: `{"preset", "gates", "budget", "verify_timeout_ms"}`.
- `DK_GATE_WORKERS` for an undeclared gate: its grant under the share (at most the share).
- `[gates] extra` without `workers`: asks for the share. With `workers = N`: as today, capped at the budget.

### Error handling

No new failure mode. A budget of 1 gives a share of 1. `[gates] budget = 0` or unset: half the cores, then the share. A wrong `workers` type is refused as today (`gates.py:187-189`).

## Testing strategy

| Requirement | Test (file) | Gate |
|---|---|---|
| FR-001, FR-002, FR-004, SC-002 | `test_a_gate_without_workers_asks_for_a_bounded_share` (parametrized budget 1-16: the python preset's pytest gate and an undeclared extra gate both ask for `min(4, ⌈b/2⌉)`, an integer in [1, 4], below `b` when `b ≥ 2`; ruff and mypy ask for 1) (`tests/unit/test_gates.py`) | pytest |
| FR-003 | control `test_a_declared_request_is_kept_even_above_the_share` (`workers = 9` on budget 9 stays 9, `workers = 1` stays 1; passes on main) (`tests/unit/test_gates.py`); `test_two_sessions_share_the_budget` unchanged; `test_a_second_session_waits_visibly_until_the_first_gives_the_budget_back` with both sessions declaring `workers = 4` | pytest |
| FR-004, SC-003 | `test_two_sessions_whose_gates_declare_no_workers_run_side_by_side` (budget 4: session a's gate writes grant `2`, session b's gate writes `2` while a still holds, b prints no "needs a slot"; a `finally` releases both marks and reaps whichever process started) (`tests/acceptance/test_gate_budget.py`) | pytest |
| FR-005 | `test_an_undeclared_gate_inside_a_larger_grant_runs_with_its_share` (outer gate `workers = 4` on budget 4 runs `dkify gates run` in an inner project whose gate is undeclared on budget 4: the outer log names the grant of 4 slots, the inner gate writes `inner got 2`, nobody waits); `test_an_undeclared_gate_in_another_home_runs_with_its_share_inside_its_ancestors_grant` (the same through #906's ancestor grant: another `DKIFY_HOME` whose four slots a protocol holder keeps; skipped until `budget._ancestor` exists, so it runs once #906 is on the branch); `test_a_dkify_run_inside_a_gate_runs_inside_that_gates_grant` with inner and outer `workers = 2` | pytest |
| FR-006 | `test_gates_list_names_each_gates_slot_request` (budget 4, `docs` with `workers = 1`, undeclared `e2e`, `big` with `workers = 9`: text lines end `1 of 4 slots`, `2 of 4 slots`, `4 of 4 slots`; `--json` gives `workers` 1, 2, 9 and `budget` 4) (`tests/acceptance/test_gate_budget.py`) | pytest |
| FR-007 | UPGRADING.md and CHANGELOG.md reviewed in T006 against the spec | review |
| FR-008, SC-005 | `test_core_line_budget` and the delta from `git merge-base HEAD origin/main`; `git log --oneline origin/main..HEAD -- src/dkify/budget.py src/dkify/doctor.py src/dkify/config.py` empty (true whether or not #906 was merged in); the full gate on the final head (T007) | pytest, local proof |
| SC-001 | `research/repro_uncapped.py` rerun in T007: 2 of 4 held, the 1-slot gate starts beside it | local proof |
| SC-004 | the unchanged nested, FIFO and protocol tests in `tests/unit/test_budget.py` and `tests/acceptance/test_gate_budget.py` | pytest |

Red-first as in 829: new behaviour tests carry `@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T00N: …")` and each test row records its red run. On f87126ed the unit test fails on `None` (asserted as an integer request, never compared), the two-session test on its first grant (`"4" != "2"`), the nested test on `inner got 4`, the list test on the missing slots text; the other-home test is skipped there and fails on `inner got 4` on a tree that has #906 but not T004. The three existing tests that relied on the old default are made explicit in T004, the row that changes the default.

## Rollout

One PR to main, refs #870, #846, #832 (each keeps an open part, R7). No migration. Consumers who want an undeclared gate's old grant declare `workers`. Reversal: revert. Merge order with #906: either first; the second takes main in (shared files are textual neighbours, research R4).

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 1 | D-20261025-uncapped-gate-share: every gate that declares no `workers` asks for `min(4, ⌈budget/2⌉)`, the preset's test gate included | below the budget for every budget ≥ 2; equal to today's preset share on budgets ≥ 7; one rule | fixed 4 (still every slot on budgets ≤ 4); `⌈b/2⌉` uncapped (raises presets on big machines); 1 (serialises undeclared suites, dkify's own gate would time out); a `[gates] share` key (a new contract for a knob `budget` and `workers` already give) |
| 2 | The share is chosen in `gates.configured()`; `budget.hold()` is unchanged | every running gate comes from `configured()`; `gates list` shows the real request; the allocator and #906's edits to it stay untouched | `hold(want=None)` → share (allocator contract change, five protocol tests rewritten, #906's function edited); resolving in `run_one` (`gates list` keeps `null`) |
| 3 | Base on main, not stacked on 829 | no line needs 829's code; shared files are textual neighbours placed apart (R4) | stacking on `829-nested-gate-budget` (couples the merge order for no code reason) |
| 4 | No doctor code, no warning; the upgrade guide, the changelog and `gates list` carry the change | an undeclared gate is valid; a doctor warning exits 1 and would fire for nearly every project | doctor info line (core lines for a one-time note); doctor warning (fails doctor for valid configs) |
| 5 | dkify's own gate keeps the default share; T007 raises its `timeout_s` to twice the measured time only if needed | the reference project dogfoods the default; the timeout follows a measurement, not a guess | declaring `workers = 7` (keeps the old grant, hides the change from the project most likely to notice) |

## For Philipp (the PR asks)

- None required to build. To decide after merge: whether to schedule lane gate settings (#846, #832) and load-aware grants (#870) as their own features (R7), and whether dk-web-v3, when it moves past dkify 3.7.2, declares `workers` on its build and e2e gates (their commands read no worker variable, R5).

## Risks

- A gate whose command ignores `DK_GATE_WORKERS` can now run beside another heavy gate — documented in the upgrade guide with the fix; the slots never did bound CPU.
- Undeclared parallel suites run with fewer workers (dkify's own gate: 7 → 4 here) — T007 measures and adjusts the timeout; consumers declare `workers` to keep the old width.
- Preset test gates on budgets of 2-6 lose workers (4 → 2 on an 8-core machine) — stated in the upgrade guide; `[gates] budget` raises the share.
