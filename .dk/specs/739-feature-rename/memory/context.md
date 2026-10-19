# Feature memory: 739-feature-rename

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- Principles: plan before code, verify before done, small changes, say what you could not do, leave the tree clean (`.dk/memory/principles.md`). No principle tags are active in this repo; its rules are its tests (budgets, capability ledger, skill lint).
- AGENTS.md: stdlib only; `emit` for every state change; features through `features.resolve`; attempts add fields and never rename them; writes temp then `os.replace`; a git call that runs hooks goes through `proc.run` (here `taskrun.git`); exit codes 0, 1, 2.
- Core budget: `src/dkify` is 13,489 at 07e8476b against `CORE_LINES = 13500`. This feature adds about 100 lines (research R9), so `test_core_line_budget` fails on this branch until #743 raises the budget to 15,000. Philipp accepted that on 2026-10-20. Never edit the budget here.
- The branch stacks on PR #750 (`678-merged-head-gates`, 07e8476b), which stacks on #749 and #739. Use this checkout's dkify (`uv run --frozen dkify`), never `dkify sync`.

## Important context

- 3.8 has no graph adoption. What a renamed folder loses are the per-checkout records keyed on the name (research R1):
  - attempts in `tasks.jsonl`;
  - full-gates runs (#708);
  - swarm manifests (#666);
  - open task pointers;
  - the active feature.

  The rename carries the first three and the active feature, and refuses while a task is open or a swarm run of the feature is prepared.
- The line rule (D-2026-10-20-rename-rewrites-structural-refs): rewrite a first-line title, the `**Feature**:` value (never `**Branch**:`), dkify's JSON in the folder, and unquoted paths `.dk/specs/<old>`. Never touch a fixture path. List everything else by group.
- The records and the commit (D-2026-10-20-rename-carries-records): one commit through `taskrun.git` with the attribution; records are rewritten in place with `renamed_from`; the already-moved path serves other checkouts.
- 742 (#711) should cite the spec that changed a node by its `.dk/specs/<name>/` path, so that a rename follows it (research R10).

## Open questions

- [ ] Confirm that the rename should commit, rather than leave the move staged (spec Clarifications). Philipp or Nick.
- [ ] Confirm that no `--dry-run` is wanted (plan Decisions 5). Philipp or Nick.

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Tasks: `tasks.md` · Research: `research.md` · Contract: `contracts/cli.md` · Data model: `data-model.md` · Quickstart: `quickstart.md`
- Blockers: `memory/blockers.md`
