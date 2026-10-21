# Feature memory: 674-memory-hygiene

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- Principles and active tags that bind this feature: `.dk/memory/principles.md` (plan before code, verify before done, one task one commit). This repo has no principle tags; its rules are its tests: the core line budget (`tests/acceptance/test_budgets.py`, `CORE_LINES = 13500`, 13,399 used at `f6212585`), the capability ledger (`tests/test_capabilities.py`), skill lint (9 KiB per body), the dogfood render check, the attribution check.
- The core delta must stay within the 101 free lines (FR-018). Measure with the budget test after every code task; the planning spike measured +61. No `CORE_LINES` raise: that is an owner ruling (D004, D008).
- Run this checkout's dkify (`uv run --frozen dkify …`), not the `dkify` on PATH (3.7.2). Tests: `uv run pytest -n 2 -m "not timing"`, timing tests serially (`-m timing`); shared machine, two workers at most.

## Important context

- The requirement and its sources are in `spec.md` (Input, Assumptions, Clarifications) and `research.md` (R1).
- Decisions D015 (placement: tag kinds + shipped `MEMHY`) and D016 (resolved blockers go verbatim to `memory/archive/blockers-resolved.md`, in the lead, after a wave). Contracts: `contracts/tag-kinds.md`, `contracts/memhy-tag.md`, `contracts/cli.md`, `contracts/dk-os-handoff.md`.
- Core ceiling for this feature: +95 lines (measure after T001, T002, T003). Over it: trim inside `tags.py` (plan Risks), else record a blocker for Philipp; never touch `CORE_LINES`.
- The rule is three general tag check kinds (`max_lines`, `unique`, `paths_exist`), a per-rule `scope`, `tag check --root`, and a shipped `MEMHY` definition in `src/dkify/share/data/tags.toml` that `dkify tag add MEMHY` copies (spec A-1, clarification 1).
- dk-os's own blockers use two entry shapes: `## <ID> — title` sections with `**Status**:` lines (ids like `X-2`, `STAGE-B004`, `T039-B001`) and one-line bullets `- B029 — … (Resolved)`. dkify's `report.blockers()` only knows `(T\d+-)?B\d+` ids; the tag rule does not use it.
- dk-os `main` @ `cfbc988c` fails the shipped tag with 179 violations (6+2 budgets, 145 resolved lines, 1 repeated heading, 25 dangling paths): the hand-off baseline for dk-os T037 (SC-005).

## Open questions

- [ ] Philipp: keep the tag-system placement (A-1), or rule a CORE_LINES raise of about +110 for a dedicated `dkify memory check` command? Decided as an assumption so the work is not held; reversible until merge.

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Tasks: `tasks.md` · Stages: `stage-status.md`
- Blockers: `memory/blockers.md`
