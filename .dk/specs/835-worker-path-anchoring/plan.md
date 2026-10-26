# Implementation plan: Swarm workers' edits stay in their worktree

**Feature**: `835-worker-path-anchoring`   **Spec**: `spec.md`   **Date**: 2026-10-26

## Summary

Three small changes on top of #910: the wave guard's message carries the lane worktree path; `swarm report` warns when a lane's diff is empty and the lead's tree changed a declared file; the brief and the two skill texts state the absolute-path rule. About +12 core lines.

## The budget question

None beyond the estimate: +12 against the 20,000 cap.

## Technical context

| | |
|---|---|
| Language | Python ≥ 3.12 stdlib; Markdown |
| Testing | pytest: `tests/unit/test_worker_paths.py` (message, report warning, brief and skill words); reuses `tests/acceptance/test_swarm.py` helpers as `tests/unit/test_wave_guard.py` does |
| Constraints | #910's `swarm-active.json` schema unchanged; the guard stays fail-open; the warning is advisory |

## Principles check

- **2 Verify before done**: the reproduction fails on the base and passes on the branch.
- **5 Consumer contracts**: the block message gains words; its exit code and the report's output keys do not change.

## Project structure

```
src/dkify/hooks.py       wave_guard: the worktree path in the block message
src/dkify/swarm.py       report: the leak warning; brief_text: the rule
src/dkify/share/agents/dk-worker.md, share/commands/dk-swarm.md   one sentence each
tests/unit/test_worker_paths.py
CHANGELOG.md, capabilities.toml
```

## Design

- The lane worktree path is `<root>/.dk/runs/<run>/worktrees/<task>` (as `swarm.prepare` makes it); the guard builds it from the run id and task it already has.
- Report: after recording a `done` outcome, `git -C <worktree> status --porcelain` empty and `git -C <root> status --porcelain -- <declared files>` non-empty means a leak; print the warning on stderr and in the `--json` result under `warnings`.
- Brief: one line under the Worktree line.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| 1 | D-20261026-worker-path-hint: the guard message speaks to the worker too; report-time detection for undeclared files | the hook cannot tell the actor; the tool's resolution is not ours | block all lead-checkout edits in a wave; an actor field in the payload |

## Risks

- A lane that legitimately changes nothing reports `done` with the lead's tree dirty on a declared file for another reason: the warning is advisory and says so.
