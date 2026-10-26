# Feature specification: hook_slow reports say how slow and how loaded

**Feature**: `837-hook-slow-load`   **Branch**: `837-hook-slow-load`   **Created**: 2026-10-26
**Input**: data-kinetic/dkify#836, #837 and #842 (feedback incidents, 2026-10-22 to 2026-10-23): "hook tag-gate took over 80 ms", "hook plan-gate took over 80 ms", "hook stop took over 80 ms". Each report says only that the handler passed the 80 ms budget. It does not say by how much or on what kind of machine, so a real regression cannot be told from a loaded machine. Owner instruction (Philipp, 26 Oct): the hook_slow report records the measured milliseconds and the load average. Neither spec number nor issue number is the other: this is spec 837, not issue #837.

## User scenarios

### US1 — A hook_slow report carries its numbers (P1)

**Acceptance scenarios**:

1. **Given** a hook whose handler takes longer than `HOOK_BUDGET_MS`, **When** the incident is recorded, **Then** its message reads `hook <name> took <ms> ms (budget <budget> ms), 1-minute load <load>`, where `<ms>` is the measured handler time and `<load>` the machine's 1-minute load average to one decimal, and its data holds `ms`, `budget_ms` and `load1`.
2. **Given** the load average cannot be read (a platform without `os.getloadavg`, or it raises), **Then** the message says `load unknown`, `load1` is absent, and the incident is still recorded.
3. **Given** any hook_slow incident, **Then** its fingerprint is unchanged (the message is not part of a hook_slow fingerprint), so existing incidents keep counting.

### Edge cases

- Time a tag's own command or a nudge's model call took is still excluded from the measured `ms`, as today.
- The load figure is a machine fact; it carries no project name, path or occurrence detail, so nothing new leaves the machine in a send draft beyond the summary text.

## Requirements

- **FR-001**: The hook_slow message MUST state the measured handler milliseconds, the budget and the 1-minute load average. *(US1)*
- **FR-002**: The record's data MUST include `ms`, `budget_ms` and `load1` (the last only when readable). *(US1)*
- **FR-003**: The fingerprint of a hook_slow incident MUST NOT change. *(US1)*
- **FR-004**: No doctor code, no configuration key, no dependency; `src/dkify` within `CORE_LINES` (estimate +4); the hook's fast path is unchanged (the load is read only when the budget is exceeded). *(all)*

## Success criteria

- **SC-001**: A test forcing a slow hook finds the numbers in the stored incident's summary and detail; the same test fails on main.
- **SC-002**: A test with `os.getloadavg` raising records `load unknown`.
- **SC-003**: The full gate passes; the incident contract fixtures (`incident.v1/v2`) are unchanged and pass.

## Clarifications

### Session 2026-10-26

- Q: Make the hooks faster? → A: No: this records enough to tell a real overrun from a loaded machine, which is the ask; the three issues are Refs, not closed. (source: assumption)
- Q: Skip recording when the machine is loaded? → A: No: record always, with the load; a reader decides. (source: assumption) Dropping them would hide a real regression that happened to coincide with load.
