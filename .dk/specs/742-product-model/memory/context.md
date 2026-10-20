# Feature memory: 742-product-model

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- Principles: plan before code, verify before done, small changes, say what you could not do, leave the tree clean (`.dk/memory/principles.md`). No principle tags are active in this repo; its rules are its tests (core line budget, capability ledger, skill lint, Codex guards, dogfood).
- AGENTS.md conventions: stdlib only; commands register through `cli.COMMAND_MODULES` with `--help` text; `emit` for every state change; `--json` works; writes are temp-then-`os.replace`; git through `paths.git`, child processes through `proc.run`; exit codes 0, 1, 2, 3.
- Core line budget: `CORE_LINES = 13500`, `src/dkify` at 13,489 at 07e8476b. This feature adds about 220 lines on top of 740's (about 84) and 741's (about 101). Philipp accepted (2026-10-20) that the stacked PRs fail `test_core_line_budget` until Nick's #743 raises it to 15,000. Never edit `CORE_LINES`.
- Open source: no name from the repository behind #711's example may land in dkify (code, tests, fixtures, specs, decisions, commit messages). The fixture in `research/model-fixture/` is neutral; grep before every commit.
- Never run a plain `dkify sync` (it installs a commit-msg hook into the shared `.git/hooks`); T012 uses the guarded two-line form.

## Important context

- Stacked on PR #750 (07e8476b) and on the branches `740-requirement-trace` and `741-grounding-notes`. T002 merges both by hand before `task begin`, once their code rows are done. PR order: #739, #749, #750, then 740 and 741, then 742.
- The seams used are fixed in `contracts/seam-use.md`: `ground.check`, `ground.pin`, `ground.facts` (gains `end`), `check.trace` (the areas' capitals as prefixes), `features.spec_trees` (factored out of 676's `taken_numbers`), `paths.git` with bytes.
- Decisions: D-2026-10-20-model-node-format, -model-render-in-marker, -model-invariant-prefix, -model-spec-trees-helper, -model-open-spec-overlap, -model-check-level, -dk-model-command-body.
- A node changed with its code in one commit is stale by design: commit the code, then check the node, cite HEAD, `dkify model render <area>`, commit the node.
- `dkify check` never runs a render command; only `dkify model render` does.

## Open questions

- [ ] Confirm `check.model` defaults to `error` (spec Clarifications, an assumption). Philipp or Nick.
- [ ] Confirm `/dk-model init` stays a command body, not core (an assumption). Philipp or Nick.
- [ ] T017 reads the private repository behind #711's example: Philipp starts it, or says not now.

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Tasks: `tasks.md` · Research: `research.md` · Contracts: `contracts/` · Data model: `data-model.md` · Fixture: `research/model-fixture/`
- Blockers: `memory/blockers.md`
