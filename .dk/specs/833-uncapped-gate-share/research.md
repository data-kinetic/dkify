# Research: Uncapped gate share

Line references are origin/main f87126ed (dkify 3.10.1), measured 2026-10-25. Grounding: `.dk/ground/gate-budget.md`.

## R0 — What reproduces on main

- `gates.configured()` leaves an `[gates] extra` gate's `workers` at `None` when the project set none (`gates.py:187-197, 215`), and `budget.hold()` reads `None` as the whole budget (`budget.py:156`). `research/repro_uncapped.py` (private `DKIFY_HOME`, no gate command run) configures one undeclared and one `workers = 1` gate on a 4-slot budget: the undeclared gate holds 4 of 4 and the 1-slot gate times out beside it (`research/repro-uncapped.log`).
- The preset's test gate already asks for `min(4, budget)` (#734, b6835a05, `gates.py:213`), so on budgets of 4 or fewer it also takes every slot.
- The FIFO queue (#734) makes the waiters take turns; it cannot help while one gate holds every slot for its whole run.

## R1 — Who is affected

- On this machine every consumer gate is undeclared: dk-web-v3 (lint, typecheck, build, e2e), dk-harnesses (ruff, mypy, pytest), dk-icp-personas (research, outreach), and dkify's own pytest gate (`.dk/config.toml`). The budget is 7 (14 cores). On 16 Oct a dk-alchemy-v3 pytest gate held all 7 slots for about 30 minutes while every other lane's verify waited.
- #870's data (four lanes on an 18-core Mac, each pytest gate granted up to 6 slots, load about 49) is a declared request, which this feature leaves alone; its suggestion, load-aware grants, is not part of it.
- #846 and #832 add a second cause: a swarm lane's worktree has no `.dk/config.local.toml` (gitignored, `taskrun.py:40`), so a lane loses the lead's local `[gates] lane`, budget and worker counts and runs undeclared gates. This feature bounds what those gates take; carrying local gate settings into lanes is separate.
- `dkify check` and the seeded CI workflow run no gate (`check.py`, `share/templates/github-ci.yml`). The change reaches `task verify`, `gates run` and `swarm merge` only.

## R2 — The default share

Requests for a gate that declares no `workers`, by budget size:

| budget | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 14 |
|---|---|---|---|---|---|---|---|---|---|---|
| today, extra gate | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 14 |
| today, preset test gate `min(4, b)` | 1 | 2 | 3 | 4 | 4 | 4 | 4 | 4 | 4 | 4 |
| **chosen `min(4, ⌈b/2⌉)`** | 1 | 1 | 2 | 2 | 3 | 3 | 4 | 4 | 4 | 4 |
| fixed 4 | 1 | 2 | 3 | 4 | 4 | 4 | 4 | 4 | 4 | 4 |
| `⌈b/2⌉` uncapped | 1 | 1 | 2 | 2 | 3 | 3 | 4 | 4 | 5 | 7 |
| 1 (#734's first proposal) | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 |

- **Decision**: `min(4, ⌈b/2⌉)` (in code `min(4, (size + 1) // 2)`) for every gate that declares no `workers`, the preset's test gate included; lint and typecheck presets keep 1.
- **Rationale**: it is below the budget for every budget of two or more, so a second gate always starts; it equals today's preset share on budgets of 7 or more (every 14-core-plus Mac in use here), so preset projects there see no change; and it is one rule for "a gate nobody sized".
- **Alternatives**: a fixed 4 leaves budgets of 4 or fewer taking every slot (an 8-core machine keeps the starvation). `⌈b/2⌉` uncapped raises the preset share on large machines, a change nobody asked for. A default of 1 is fairest but serialises every undeclared parallel suite: dkify's own gate (4,143 tests, 215 s at 7 workers) would run past its 600 s timeout. A `[gates] share` key adds a contract, a type check and docs when `[gates] budget` and per-gate `workers` already steer the result.

## R3 — Where the rule lives

- **Decision**: in `gates.configured()`, where #734 put the preset share: one `share` for the preset's test gate and for every `extra` gate whose `workers` is unset. `budget.hold()` is unchanged.
- **Rationale**: every gate that runs comes from `configured()` (`taskrun.py:878`, `swarm.py:426, 685`, `gates.py:636, 666`; `lane_gates` copies them), so no gate reaches `hold()` without a request. `gates list --json` then reports each gate's real request, as it already does for preset gates. The allocator, its file protocol shared with dkify 3.0, and #906's changes to it stay untouched.
- **Alternatives**: `hold(want=None)` → share. It covers a caller that builds a `Gate` by hand, but no production caller does; it changes the allocator's contract, rewrites five protocol tests that use `None` for "the whole budget", and edits the function #906 is changing. Resolving in `run_one`: the same request, but `gates list` would keep showing `null`.

## R4 — The nested gate budget (#730 on main, #785 in PR #906)

- Read: `gh pr diff 906` and branch `829-nested-gate-budget` (6fa994f4). #906 changes `budget.hold()`'s reuse path (a live proper ancestor's grant, capped by `DK_GATE_WORKERS`), adds `_parents`, `_ancestor` and `snapshot` to `budget.py`, and one timeout line in `gates.run_one` (`gates.py:502`).
- Both reuse paths yield `min(want, reused)`. With the share chosen in `configured()`, a nested gate that declares no `workers` runs with the lesser of its share and the grant, and takes no slot. Since an undeclared outer gate's grant is at most its share, the share never compounds. Today such a nested gate runs with the whole grant; when its outer gate runs several test workers that each start a nested verify, the smaller width means less oversubscription inside the grant, not more.
- #906's tests call `budget.hold()` directly and never through `configured()`, so none of them changes meaning. Its acceptance test `test_a_dkify_run_inside_a_gate_with_another_home_runs_inside_that_gates_grant` uses undeclared gates on budgets 2 and 1 and asserts no worker count; it passes with either branch merged first, and for the same reason it cannot show FR-005 through the ancestor grant. This feature adds that case (inner budget 4 undeclared, outer `workers = 4`: `inner got 2`), skipped until `budget._ancestor` exists, so it runs on whichever branch first holds both changes.
- **Decision**: base on main, not on 829. No line of this feature needs 829's code. The shared files are textual neighbours only: `tests/acceptance/test_gate_budget.py` (this feature edits f87126ed's lines 89, 143, 202 and 204 and inserts after `test_two_sessions_share_the_budget`, which ends at line 139; #906 inserts after 157 and appends after 211), `CHANGELOG.md` (#906 appends to `## Unreleased`; this feature's bullet goes first in that list), `capabilities.toml` (#906 inserts before `[product-model]`; this feature appends after the last row), `.dk/memory/decisions.md` (`merge=union`). `src/dkify/gates.py` changes are at lines 23-27, 51, 81, 213-215 and 630-657, away from #906's line 502. An independent review (2026-10-25) checked that either merge order is clean.

## R5 — Existing configurations and this repository's gate

- An undeclared gate is a valid configuration, so no doctor finding: a doctor warning exits 1 (D-20261021-zero-tags-told-early) and would fire for nearly every project on this machine. The upgrade guide and changelog give the change and the fix (`workers = N`, up to the budget size); `gates list` shows each gate's slots.
- This repository's own gate ran 4,143 tests in 215 s at 7 workers (`829-nested-gate-budget` runs of 2026-10-25, budget 7). At the share of 4 a linear estimate is about 375 s, inside its 600 s timeout but not by twice. The local-proof row measures it and raises `timeout_s` to twice the measured time, rounded up to a minute, when twice the measurement exceeds 600 s. It keeps the default share: the reference project dogfoods the default.
- A gate whose command reads no worker variable (dk-web-v3's `next build`, its Playwright suite) used to run alone because it asked for everything. With the share two of them can run at once. The upgrade guide tells such projects to declare the worker count the command really uses.

## R6 — Core lines

18,397 of 20,000 on f87126ed; 18,436 with #906 (+39). Estimate +2 (range 0–4): the share is the same line with a new formula, the extra gates' request reuses the line that appends them, and `gates list` gains one line for the budget size, which its JSON result reuses on its existing line. About 18,438 with both merged. No doctor code, no config key, `budget.py` and `config.py` unchanged.

## R7 — Not in this feature

- Lane gate settings (#846, #832): lanes do not inherit `.dk/config.local.toml`.
- Load-aware grants or one full-suite gate at a time across lanes (#870).
- One budget across `DKIFY_HOME`s: this machine has seven dk homes (`~/.dk`, `~/.dk-3.6.3` … `~/.dk-3.10.1`), each with its own `gate-budget/`.
- The 17 Oct herd (load 80–130, mostly swap and disk wait as lanes started together) was not slots: with every gate undeclared, gates under one home ran one at a time. The share fixes the 16 Oct starvation, not machine load.
