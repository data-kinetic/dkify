# Feature memory: 741-grounding-notes

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- Principles: plan before code, verify before done, small changes, say what you could not do, leave the tree clean (`.dk/memory/principles.md`). No principle tags are active in this repo; its rules are its tests (core line budget, capability ledger, skill lint, dogfood).
- AGENTS.md conventions: stdlib only; commands register through `cli.COMMAND_MODULES` with `--help` text; `emit` for every state change; `--json` works; writes are temp-then-`os.replace`; git through `paths.git`; exit codes 0, 1, 2, 3.
- Core line budget: `CORE_LINES = 13500`, `src/dkify` at 13,489 at 07e8476b. This feature adds about 100 lines. Philipp accepted (2026-10-20) that the stacked PRs fail `test_core_line_budget` until Nick's #743 raises it to 15,000. Never edit `CORE_LINES`.
- Command bodies stay under 9 KiB (`tests/unit/test_skill_lint.py:16`).

## Important context

- Stacked on PR #750 (`678-merged-head-gates`, 07e8476b), which carries #749 (677, decision files) and #739 (676). Decisions are files (`sh "$(dkify path --packaged scripts/decisions.sh)" new`).
- The staleness seam is `ground.check(project, cites)` in `src/dkify/ground.py`: one `git cat-file --batch-check` and one `git status`, whatever the number of facts. Feature 742 (#711, product model) reuses it unchanged for its nodes (`contracts/seam.md`).
- dkify's `main` is squash-merged, so branch commits vanish on merge; `dkify ground pin` adds a content digest so a fact survives that (research R3, spike in research.md).
- `.dk/ground/` is an ordinary committed path: the plan gate lets it through (`hooks.py:498`), and `task verify` commits a note a task writes (`taskrun.py:338-341`).
- The grounding cost is measured by repository-only tooling, `scripts/run_usage ground` (D008). Core only adds `agent_session_id` to `feature.new`.
- `/dk-auto`'s commit step leaving `.dk/memory/decisions/` uncommitted is #749's bug, fixed there (aafc3d25) and merged into 678 at 7418fc0c. T008 checks the fix is in this branch and adds only `.dk/ground/`.
- No name from the example repository behind #710 goes into a file or commit message here: example facts use neutral names (`scheduler`, `tracker`, `jobs.update`).

## Open questions

- [ ] T014, the live comparison of three planning runs, stays held: all on Sonnet, A through `/dk-specify` and `/dk-plan`, B and C through `/dk-specify` only, about 0.2–0.45M tokens. Whether it runs is Philipp's call on plan usage; the coordinator puts it to him before the build reaches it.
- [ ] For Nick in the PR ("Needs your decision"): `dkify check` gets no grounding leg. A stale fact is a cache miss to re-check on use, not a defect; a failing leg would tax every change to cited code, and a warning-only leg would always pass (D-2026-10-20-no-ground-check-leg). The coordinator agreed on 2026-10-20.
- [ ] For the PR: the grounding cost is measured for Claude Code runs only; Codex and OMP runs are recorded as unmeasured.

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Tasks: `tasks.md` · Research: `research.md` · Contracts: `contracts/` · Data model: `data-model.md`
- Blockers: `memory/blockers.md`
