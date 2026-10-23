# Feature memory: 742-product-model

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- Principles: plan before code, verify before done, small changes, say what you could not do, leave the tree clean (`.dk/memory/principles.md`). No principle tags are active in this repo; its rules are its tests (core line budget, capability ledger, skill lint, Codex guards, dogfood).
- AGENTS.md conventions: stdlib only; `emit` for every answer; `--json` works; git through `paths.git`; exit codes 0, 1, 2, 3.
- Core line budget: `CORE_LINES = 15100`, `src/dkify` at 15,075 on origin/main 36690320. 25 lines are free for the whole 739–743 stack and Nick's #792 ("over budget means trim, not raise", D-20261018-core-budget-15000). This feature: +6 measured on a prototype, hard cap 8. T020 stops with a blocker rather than land over. Never edit `CORE_LINES`.
- Open source: no name from the repository behind #711's example may land in dkify (code, tests, fixtures, specs, decisions, commit messages). The fixture in `research/model-fixture/` is neutral; grep before every commit.
- Never run a plain `dkify sync` (it installs a commit-msg hook into the shared `.git/hooks`); T012 uses the guarded two-line form.

## Important context

- Re-scoped on 2026-10-20 against v3.9.0: origin/main 36690320 was merged into this branch at 041fb22f. v3.9's `src/dkify/ground.py` (005 T015, `4d7415b4`) already has the node files, the drift rule, the overlap scan and `dkify model init|render|show`. This feature adds three changes to it (T020), the fixture (T003), and the guidance (T012).
- Not stacked: no row needs 740-requirement-trace or 741-grounding-notes. 741 touches `ground.py`, `test_skill_lint.py`, `codex-dkify.rules` and some bodies too: keep both sides when merging.
- The merge of origin/main is NOT VERIFIED until a full `dkify gates run` passes on a later head; T016 runs it.
- Decisions: D-20261020-model-builds-on-v39, D-20261020-model-generated-by-project, D-20261020-dk-model-command-body (`.dk/memory/decisions.md`).
- Generated lines come from the project's renderer and a `command` tag, not from dkify (research.md R3). The dkify-render route (about 17 to 24 lines) is on file if the budget gets room.

## Open questions

- [ ] Generated lines: the project's renderer and a tag (chosen, 0 core lines), or `dkify model render` running `dk:render` sections (about 17 to 24 lines)? Decided for the budget; Philipp or Nick can reopen it.
- [ ] T017 reads the private repository behind #711's example: Philipp starts it, or says not now.

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Tasks: `tasks.md` · Research: `research.md` · Contracts: `contracts/` · Data model: `data-model.md` · Fixture: `research/model-fixture/`
- Blockers: `memory/blockers.md`
