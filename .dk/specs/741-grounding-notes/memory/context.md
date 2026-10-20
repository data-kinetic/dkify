# Feature memory: 741-grounding-notes

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- Principles: plan before code, verify before done, small changes, say what you could not do, leave the tree clean (`.dk/memory/principles.md`). No principle tags are active in this repo; its rules are its tests (core line budget, capability ledger, skill lint, dogfood).
- Core line budget: `CORE_LINES = 15100`, `src/dkify` at 15,075 on 36690320, 25 free for the whole 739–743 stack and #792. Owner rule: over budget means trim, not raise (D-20261018-core-budget-15000). This feature adds 0 lines to `src/dkify`; a row that would add one stops and reports. Never edit `CORE_LINES`.
- Command bodies stay under 9 KiB (`tests/unit/test_skill_lint.py:16`); command descriptions do not change (AGENTS.md block budget).
- Do not touch `image/`, `.github/workflows/`, `scripts/bump_version.py` or `scripts/release_image.py` (#748).

## Important context

- Re-scoped on 2026-10-20 against dkify 3.9.0: this branch merges `origin/main` 36690320 at f38b5d62. v3.9 already has the note format, #710's staleness rule and `dkify ground status` (005 T015, 4d7415b4; `src/dkify/ground.py`). This feature builds only the planning half: guidance, templates, `/dk-auto`'s commit step, Codex rules, the measurement script, the held live proof.
- Facts are v3.9 bullets: `- <fact> [src: path @ <sha>]` or `[probe: fixture @ <sha>]`. Planning cites the merge-base with the default branch when the cited paths are unchanged on the branch, else HEAD (D-20261020-ground-cite-default-branch). There is no `dkify ground pin`.
- `/dk-auto`'s commit step stages only `.dk/specs/<feature>/` on v3.9, so `/dk-plan`'s `.dk/memory/decisions.md` entries stay uncommitted. T008 fixes it, adding `.dk/ground/` only when notes were written (`git add` refuses a missing path). #749's fix (aafc3d25) was for a layout v3.9 did not adopt: #749 is superseded, and its precondition is gone.
- Decisions live in `.dk/memory/decisions.md` (date-slug ids, `merge=union`), not in a `decisions/` directory.
- The grounding cost is measured by repository-only `scripts/ground_cost.py` on core `dkify.usage` (D-20261020-ground-cost-measurement). `feature.new` is unchanged.
- Feature 742 must not rely on a `ground.check`/`ground.pin` seam from this feature: the first plan's `contracts/seam.md` is deleted. v3.9's seam is `ground.facts()`, and the product model's check is `ground.findings()`.
- This branch merges the default branch, so `dkify tasks` says NOT VERIFIED and `stage close` refuses until `dkify gates run` is green on a later head (#708); T013 runs it.
- No name from the example repository behind #710 goes into a file or commit message: example facts use neutral names (`scheduler`, `jobs.update`, `tracker`).

## Open questions

- [ ] T014, the live comparison of three planning runs, stays held: all on Sonnet, A through `/dk-specify` and `/dk-plan`, B and C through `/dk-specify` only, about 0.2–0.45M tokens. Whether it runs is Philipp's call on plan usage.
- [ ] For Nick in the PR ("Needs your decision"): `dkify check` gets no grounding leg (D-20261020-no-ground-check-leg).
- [ ] For the PR: no `dkify ground pin`. A fixture added on a squash-merged branch turns unverifiable after the merge and is re-checked on next use (D-20261020-ground-cite-default-branch). Claude Code runs only are measured.

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Tasks: `tasks.md` · Research: `research.md` (R11 is the re-scope) · Contracts: `contracts/` · Data model: `data-model.md`
- Blockers: `memory/blockers.md`
