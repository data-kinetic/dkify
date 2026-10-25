# Research: Nested gate budget

Line references are origin/main f87126ed (dkify 3.10.1), measured 2026-10-25.

## R0 — What main already fixed, and what still reproduces

- The incident build (3.8.1, f6212585, 14 Oct) had no nested reuse: a nested `dkify task verify` inside a gate waited for slots its own parent held, until `budget_timeout_s` (3,600 s) outlived the outer gate's 1,200 s timeout. The retry passed when other repositories' gates happened to free a slot. That is #730.
- b6835a05 (18 Oct, first released in v3.9.0) added the nested reuse (`budget.py:162-170`: `DK_GATE_SLOT_PID` alive and holding slots in this directory → run inside its grant), FIFO waiter tickets (#734) and a preset's bounded share of the budget (`gates.py:213`). So the incident as built no longer reproduces with one `DKIFY_HOME`.
- Still reproduces (`research/repro_785.py`, log `research/repro-785.log`): `_granted(directory, holder)` counts only slots in **this** budget directory (`budget.py:93-106`). When the outer gate's grant lives under another `DKIFY_HOME` — a side-by-side install (`~/.dk-3.7.2/bin/dkify` sets its own home), a wrapper, a tool that pins one — the nested gate finds 0, falls through to the queue, and waits behind every other gate of that directory while the outer gate's timeout runs: `TimeoutError: no slot in the machine's gate budget (1) within 2s; held by pid … (T9 vitest)`.
- The outer gate's timeout starts after its own slot is granted (`gates.py:489-491`), so nothing in its log shows that a child queued, and a timeout's log holds only `TIMEOUT after Ns` (`gates.py:500-502`).

## R1 — Telling an ancestor from any other live pid

- `DK_GATE_SLOT_PID` is exported by `budget_env` (`gates.py:462-470`) to the gate's whole process tree. A proper ancestor of the asking process with that pid is the outer dkify itself; whatever budget directory the child uses, the child's CPU is already inside the outer grant.
- `test_a_stale_slot_pid_never_bypasses_the_budget` (`tests/unit/test_budget.py:288-297`) asserts that a dead pid, the test process's own pid, a live non-holder child and another host's holder all wait. "Proper ancestor" keeps all four: self is excluded, the child is not an ancestor, the dead pid is not alive.
- Linux: walk `/proc/<pid>/stat` from `os.getppid()` (the pattern `proc.alive` already uses, `proc.py:60-66`). Other platforms: one `ps -axo pid=,ppid=` (the pattern `taskrun._verifying` uses, `taskrun.py:1098`). Gates run as session leaders (`proc.run`), which changes the session, not the parent chain.
- Rejected: a new shared token variable (another contract to keep); trusting any live `DK_GATE_SLOT_PID` (breaks the stale-pid guarantee: a leaked variable would bypass the budget); making every dkify use one budget directory regardless of `DKIFY_HOME` (breaks test isolation, which relies on a private home, DKOSPLAT-101).

## R2 — The timeout block

- At a timeout, read the gate's budget directory without the turnstile (a diagnostic, not a decision): each `slot-*.lock` that is locked (held) with its JSON record, and each `wait-*.lock` that is locked (a live waiter), pid from its name. `_who` (`budget.py:137-146`) already formats records.
- Appended to the log's stderr after `TIMEOUT after Ns` and therefore to the redacted tail. Never on pass or fail.

## R3 — Core lines

18,397 of 20,000 on f87126ed. Estimate +24 (`budget.py` ancestor check and reuse ~15, snapshot ~7; `gates.py` 2). No doctor code, no config key.

## R4 — Interactions

- 828 does not touch `budget.py` or `gates.py`. #870/#846/#832 (lane gate concurrency, uncapped gates) touch `gates.py` policy, not `budget.hold`'s reuse path; the timeout block is two lines in `run_one`, a likely textual neighbour of their changes but not a semantic one.
