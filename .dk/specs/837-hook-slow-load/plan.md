# Implementation plan: hook_slow reports say how slow and how loaded

**Feature**: `837-hook-slow-load`   **Spec**: `spec.md`   **Date**: 2026-10-26

## Summary

In `hooks.py`, where `hook_slow` is recorded (only when the budget is exceeded), read `os.getloadavg()[0]` (guarded) and put the numbers in the message and the data. About +4 core lines.

## The budget question

None: +4 against the 20,000 cap.

## Technical context

| | |
|---|---|
| Language | Python ≥ 3.12 stdlib (`os.getloadavg`) |
| Testing | `tests/unit/test_feedback.py` (it already forces slow hooks with `HOOK_BUDGET_MS = -1` and reads incidents) |
| Constraints | fingerprint unchanged (`feedback.fingerprint` ignores the message for non-friction kinds); the happy path pays nothing |

## Principles check

- **2 Verify before done**: the test fails on main. **5 Consumer contracts**: the incident contract fixtures stay valid; only free text and `detail` change.

## Project structure

```
src/dkify/hooks.py              the hook_slow record
tests/unit/test_feedback.py     the numbers, load unknown
CHANGELOG.md, capabilities.toml
```

## Design

```python
try: load = f"{os.getloadavg()[0]:.1f}"
except (AttributeError, OSError): load = ""
message = f"hook {name} took {round(elapsed)} ms (budget {HOOK_BUDGET_MS} ms), " + (f"1-minute load {load}" if load else "load unknown")
```
and `budget_ms=HOOK_BUDGET_MS, **({"load1": float(load)} if load else {})` in the record call.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| 1 | D-20261026-hook-slow-numbers: the hook_slow message and data carry measured ms, budget and 1-minute load | a slow-hook report must tell a regression from a busy machine | skip reports under load (hides real regressions); a new incident kind (breaks counting) |

## Risks

- A summary is stored at an incident's first occurrence only; later occurrences update `detail` (ms, load1). Both are visible to `feedback show`; only the summary leaves the machine.
