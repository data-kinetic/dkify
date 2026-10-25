# Implementation plan: Nested gate budget

**Feature**: `829-nested-gate-budget`   **Spec**: `spec.md`   **Date**: 2026-10-25

## Summary

`budget.hold` already lets a nested gate run inside its holder's grant when the holder's slots are in the same budget directory (#730). This feature extends the same rule to a holder that is a live proper ancestor of the asking process, wherever its slots are: its process tree is already inside its grant. The check runs only where today's reuse found nothing and costs one process listing (none on Linux). A gate that times out also gets the budget's state appended to its log, so a starved gate is told apart from a slow one.

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12, stdlib |
| Primary dependencies | none new |
| Storage | the existing `dk.gate-budget.v1` files under `<dk home>/gate-budget/`; no format change |
| Testing | pytest: `tests/unit/test_budget.py` (protocol-level, private `DKIFY_HOME`), `tests/acceptance/test_gate_budget.py` (black-box) |
| Target platform | macOS and Linux |
| Performance goals | no added cost on the common path (a gate with no `DK_GATE_SLOT_PID`, or reuse found) |
| Constraints | `CORE_LINES` 20,000 (18,397 used); no doctor code; no config key; children via the existing helpers; the stale-pid guarantee kept |

## Principles check

- **2 Verify before done**: the red-first test is the reproduction; the existing nested and stale-pid tests are controls.
- **3 Portable core**: Linux reads `/proc`; elsewhere one `ps`, and without `ps` the gate waits as today (fail safe, never a bypass).
- **5 Consumer contracts**: the `dk.gate-budget.v1` file protocol, shared with dkify 3.0, is unchanged; the `gate.reuse` event gains an `ancestor` field; a timeout log gains a block (additive).
- **Non-negotiable — truthful enforcement**: the budget still bounds the machine: a gate bypasses the queue only inside a grant that already counts its CPU.
- Tags: none active.

## Project structure

```
src/dkify/budget.py   + _ancestor(pid) -> bool; hold(): ancestor reuse after the same-directory reuse; snapshot(cfg) -> str
src/dkify/gates.py    run_one(): on timeout, append budget.snapshot(cfg) to err
tests/unit/test_budget.py              ancestor reuse, worker cap, no-ps fallback, snapshot
tests/acceptance/test_gate_budget.py   a timed-out gate's log carries the budget block
CHANGELOG.md, capabilities.toml
.dk/specs/829-nested-gate-budget/research/{baseline.md, red-first.md, local-proof.md}
```

## Design

### Components

- **`_parents()` and `_ancestor(pid)`** (`budget.py`) — `_parents()` maps pid → parent pid: every `/proc/<n>/stat` on Linux, or one `ps -axo pid=,ppid=` listing elsewhere (a 5 s timeout); any error or missing `ps` → `{}`. `_ancestor(pid)` is True when `pid` is on the chain from this process's parent upward (itself excluded), at most 64 steps.
- **`hold()`** (`budget.py:150-203`) — after the same-directory reuse (`:163-170`) finds 0: when `_ancestor(int(holder))`, yield `Grant(min(want, workers), int(holder))` with `workers` = `int(context["DK_GATE_WORKERS"])` when a positive integer, else 1; emit `gate.reuse` with `ancestor=True` and the text "runs inside the grant of its ancestor pid N (N workers, held in another gate budget) and takes none of its own". Nothing is locked or written.
- **`snapshot(cfg)`** (`budget.py`) — one line per held slot (its record through `_who`'s formatting) and the count and pids of live waiters, prefixed by the directory; read without the turnstile; an `OSError` gives one line saying the directory could not be read.
- **`run_one`** (`gates.py:500-502`) — on `timed_out`, `err += "\nTIMEOUT after …s" + "\n" + budget.snapshot(cfg)`.

### Data model

No change to the slot or ticket files. `gate.reuse` event: + `ancestor: true` on the new path.

### Interfaces

No CLI change. Log text only (the timeout block).

### Error handling

- `ps` missing, failing or slow → not an ancestor → today's queue.
- `/proc` unreadable entry → walk stops → not an ancestor.
- Snapshot read error → one line, timeout result unchanged.

## Testing strategy

| Requirement | Test (file) | Gate |
|---|---|---|
| FR-001, FR-002 | `test_a_nested_gate_inside_a_live_ancestors_grant_never_queues` (the reproduction: another holder fills the budget, `DK_GATE_SLOT_PID` = this process's parent, `DK_GATE_WORKERS=2`, budget 1: grant at once, holder = the parent, workers ≤ 2 and ≤ want), `test_an_ancestor_grant_caps_workers` (parametrized `DK_GATE_WORKERS` unset, `x`, `0`, `3` with want 2 → 1, 1, 1, 2) (`tests/unit/test_budget.py`) | pytest |
| FR-003 | controls `test_a_stale_slot_pid_never_bypasses_the_budget`, `test_a_nested_gate_runs_inside_its_live_holders_grant` (unchanged); new `test_the_parent_map_knows_this_process`, `test_unknown_parents_wait` (`_parents()` empty, as without `ps`: waits and times out) | pytest |
| FR-004 | `test_the_common_path_never_lists_processes` (monkeypatched `_ancestor` that fails when called: no `DK_GATE_SLOT_PID`, and same-directory reuse, both succeed without calling it) | pytest |
| FR-005 | the reuse event assertions in the first test (`said` fixture) | pytest |
| FR-006 | `test_a_timed_out_gate_logs_the_budget` (black-box: a gate `sleep 5` with `timeout_s = 1`, a protocol holder keeping a slot: the gate log ends with the block naming the holder), `test_snapshot_lists_holders_and_waiters` (unit) | pytest |
| FR-007, SC-004 | `test_core_line_budget`; `git diff f87126ed -- src/dkify/doctor.py src/dkify/config.py` empty | pytest, local proof |

Red-first as in 828: `xfail(strict=True, raises=AssertionError)` until the code row; tests of `snapshot` first assert `hasattr(budget, "snapshot")`.

## Rollout

One PR, closes #785. No consumer action. Reversal: revert.

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 1 | D-20261025-ancestor-grant: a live proper ancestor's grant covers a nested gate in any budget directory | its tree is already counted; keeps the stale-pid guarantee | new token variable; any live pid; one global budget directory |
| 2 | D-20261025-timeout-budget-block: a gate timeout logs the budget's holders and waiters | the one result whose cause the log cannot show today | on every gate (noise); an event only (not in the log the reader opens) |

## For Nick (the PR asks)

- None required. Optional: whether an uncapped gate may still take the whole budget (#870/#846/#832) is the open policy question this feature does not answer.

## Risks

- A process tree that daemonizes (re-parents to init) loses the ancestor link — the gate then waits as today: never worse than main.
- `ps` latency on a loaded Mac (tens of ms) — only on the rare nested path, never on hooks.
