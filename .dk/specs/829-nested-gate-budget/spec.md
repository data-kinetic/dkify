# Feature specification: Nested gate budget

**Feature**: `829-nested-gate-budget`   **Branch**: `829-nested-gate-budget`   **Created**: 2026-10-25
**Input**: data-kinetic/dkify#785 (feedback incident, dkify 3.8.1 build f6212586, 2026-10-18): `task verify T068`'s pnpm gate timed out at 1,200 s with vitest printing nothing after start, while the same suite ran green in 6.5 min outside the gate and in 402 s on the next verify; other repositories' gates held the shared gate budget. Assessed on origin/main f87126ed (dkify 3.10.1). no product change (this repository has no `.dk/model/`).

## User scenarios

### US1 — A gate run inside another gate never queues for the budget (P1)

A project's test suite runs `dkify task verify` (or any dkify gate) inside its own tests, and that suite is itself a gate of an outer `task verify`. The outer gate holds the machine's budget slots for its own process tree. Since b6835a05 (#730, 18 Oct) a nested gate reuses that grant when both use the same gate-budget directory. When they do not — a side-by-side install, a wrapper that sets `DKIFY_HOME`, a tool that pins its own — the nested gate still queues behind every other repository's gates, silently, while the outer gate's timeout runs.

**Why this priority**: it turns a green suite into a timeout with no output, and the retry passes by luck (#785).

**Independent test**: fill the budget of one `DKIFY_HOME` with another holder, then ask that budget for a grant with `DK_GATE_SLOT_PID` naming a live ancestor of the asking process.

**Acceptance scenarios**:

1. **Given** a live ancestor process named by `DK_GATE_SLOT_PID` that holds no slot in this budget directory, and a budget whose slots are all held by others, **When** a gate asks for slots, **Then** it runs at once inside the ancestor's grant, takes no slot, and its worker count is at most the ancestor's grant (`DK_GATE_WORKERS`).
2. **Given** `DK_GATE_SLOT_PID` naming a dead process, the asking process itself, a live process that is not its ancestor, or a holder recorded for another host, **When** a gate asks for slots, **Then** it waits its turn as today.
3. **Given** the ancestor holds slots in the same budget directory, **When** a gate asks, **Then** today's reuse applies unchanged.

### US2 — A gate timeout says what the budget looked like (P2)

When a gate times out, the reader of its log cannot tell a slow suite from a starved one.

**Independent test**: time out a gate while another holder keeps slots and a waiter queues; read the gate's log.

**Acceptance scenarios**:

1. **Given** a gate that times out, **When** its log is written, **Then** it ends with one block naming the budget directory, how many slots were held and by whom (pid, project, task, gate), and how many waiters were queued (pid).
2. **Given** a gate that passes or fails without a timeout, **When** its log is written, **Then** nothing about the budget is added.

### Edge cases

- `ps` is missing (a minimal container): the ancestor check answers "not an ancestor", so the gate waits as today.
- On Linux the ancestor chain is read from `/proc` without running a process.
- `DK_GATE_WORKERS` missing or not a positive integer under an ancestor's grant: one worker.
- The gate-budget directory cannot be read when the timeout block is written: the block says so in one line; the timeout result is unchanged.

## Requirements

### Functional requirements

- **FR-001**: When `DK_GATE_SLOT_PID` names a live proper ancestor of the asking process and that pid holds no slot in this budget directory, a gate MUST run inside that grant without taking or waiting for a slot. *(US1)*
- **FR-002**: Under an ancestor's grant the worker count MUST be at most `DK_GATE_WORKERS` (one when unset or invalid) and at most what the gate asked for. *(US1)*
- **FR-003**: A pid that is dead, is the asking process, is not its ancestor, or is recorded for another host MUST NOT bypass the budget. *(US1)*
- **FR-004**: The ancestor check MUST run only on the path where the same-directory reuse found no slot, and MUST cost at most one process listing (none on Linux). *(US1)*
- **FR-005**: The reuse MUST be announced as today's reuse is (`gate.reuse` event), naming the ancestor and that its grant is held in another budget. *(US1)*
- **FR-006**: A gate timeout MUST append one budget block to the gate's log and its tail: directory, held slots with their holders, queued waiters. *(US2)*
- **FR-007**: The change MUST add no doctor code, no configuration key and no dependency, and keep `src/dkify` within `CORE_LINES`. *(all)*

### Key entities

- **Grant holder**: the dkify process whose slots a gate's children run under; exported as `DK_GATE_SLOT_PID`, with its size as `DK_GATE_WORKERS`.
- **Budget block**: the snapshot of one gate-budget directory at a gate's timeout.

## Success criteria

- **SC-001**: The reproduction (`research/repro_785.py`) gets a grant at once; on f87126ed it raises `TimeoutError: no slot in the machine's gate budget (1) within 2s` (`research/repro-785.log`).
- **SC-002**: `test_a_stale_slot_pid_never_bypasses_the_budget` and `test_a_nested_gate_runs_inside_its_live_holders_grant` pass unchanged.
- **SC-003**: A timed-out gate's log names the budget's holders and waiters.
- **SC-004**: `src/dkify` stays within `CORE_LINES`; the full configured gate passes.

## Assumptions

- The ancestor's grant covers its whole process tree: whatever budget directory the nested gate uses, its CPU is already counted by the outer grant, so running inside it keeps the machine-wide bound.
- An uncapped gate taking the whole budget, and how lane gates share it (#870, #846, #832), are separate open issues and not part of this feature.
- The 3.8.1 incident itself was #730 (same budget directory), fixed on main by b6835a05; this feature closes the remaining path and the missing diagnosis, which together are what #785 reports.

## Clarifications

### Session 2026-10-25

- Q: Is #785 already fixed on main? → A: Partly. b6835a05 (#730 nested reuse, #734 FIFO waiters, a preset's share of the budget) landed the day of the incident and after its build; the nested gate still queues when the outer grant lives in another budget directory, and a timeout still says nothing about the budget. (source: assumption, from the code and `research/repro-785.log`)
- Q: Ancestor test or a shared token? → A: A live proper-ancestor test on the pid already exported. (source: assumption) It needs no new variable, keeps the stale-pid test's guarantees, and a pid cannot be an ancestor by accident.
- Q: Snapshot on every gate or only on timeout? → A: Only on timeout. (source: assumption) It is the one result whose cause the log cannot otherwise show; adding it elsewhere is noise.
