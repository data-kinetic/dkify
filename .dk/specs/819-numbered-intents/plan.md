# Implementation plan: Numbered work intents

**Feature**: `819-numbered-intents`   **Spec**: `spec.md`   **Date**: 2026-10-21

## Summary

Update the existing shared intent template and agent guidance rather than adding a command or metadata parser. Teach the branch guard and task ownership filter the canonical directory while retaining legacy support. Migrate this repo's 16 standalone notes with bodies preserved, then add the public-readiness intent from the dated audit. Feature plans and their shared template stay feature-local.

## Technical context

| Area | Choice |
|---|---|
| Runtime | Existing Python >=3.12 stdlib; no dependency or command |
| Documents | Markdown with frontmatter; agent authoring convention |
| Storage | Git-tracked `.dk/intents/`; no database |
| Tests | Existing pytest branch-gate, task-loop and scaffold suites |
| Performance | Same two git calls; no file-content parsing in hooks |
| Limits | CORE_LINES <=15,350; no release, publication or consumer-pin change |

## Principles check

1. Plan before code: this plan precedes edits; one scoped task owns the change.
2. Verify before done: focused checks followed by the configured full non-timing gate; timing separately.
3. Portable, agent-native core: numbering is an agent instruction, without services/dependencies.
4. Predictable scaffolding: edit shared sources, refresh renders via sync, preserve user drafts.
5. Consumer contracts: legacy plans remain accepted; new names have guard coverage; feature plans stay unchanged.
6. Optional integrations: no hosted service or maintainer-only policy enters consumer seeds.

No active principle tags apply; existing tests and manual review supply the stated enforcement.

## Project structure

- `src/dkify/share/templates/intent.md`: location, allocation instructions and metadata.
- `src/dkify/share/commands/dk-auto.md`, `dk-plan.md`: brief identity and feature-plan distinction.
- `src/dkify/share/memory/principles.md`, `src/dkify/share/config.defaults.toml`: current default guidance.
- `src/dkify/hooks.py`, `src/dkify/taskrun.py`: branch evidence and pipeline ownership.
- `tests/acceptance/test_plan_gate_branch.py`, `test_task_loop.py`: guard and declared-file commit regressions.
- `tests/unit/test_taskrun_units.py`, `test_skill_lint.py`: ownership and rendered-guidance checks.
- `.dk/plans/` -> `.dk/intents/001-…` through `016-…`: unchanged bodies; `README.md` maps paths.
- `.dk/intents/017-public-readiness-and-repository-cleanup.md`: cleanup intent; no cleanup performed.
- `docs/intents.md`, `docs/agent-onboarding.md`, `.dk/memory/decisions.md`: convention and compatibility.

## Design

### Components

The template instructs agents to inspect working-tree and known local/remote branch IDs, choose max +1 (minimum three digits), create a meaningful kebab slug and recheck collisions before merge. Never overwrite an existing document. This is not an atomic allocator across distributed clones.

The branch guard adds `.dk/intents` to its existing pathspec and recognizes `NNN-slug.md` (positive decimal, at least three digits; lowercase kebab slug). README, malformed names and unrelated intents already on main do not satisfy the guard. Legacy `.dk/plans/*.md` and bug reports keep their semantics. Intents join task pipeline ownership so only declared changes land.

### Data model / interfaces

See `contracts/intents.md`: id, title, document version, created/updated dates, status and owner; optional baseline, feature and legacy path. Metadata is not runtime-validated. `/dk-auto <intent-path>` accepts the brief; `/dk-plan` still writes feature-local `plan.md`.

### Error handling

Resolve concurrent ID collisions by renumbering the unmerged brief and references; never replace an existing one. Report unavailable refs; recheck against target before merge. Preserve original note bodies and historical logs/spec narratives.

## Testing strategy

- FR-001/002, SC-001: template/skill inspection, path lint and isolated init/sync checks.
- FR-003, SC-002: new untracked/committed intents, legacy plans, stale main intents, malformed/deleted names, default-branch provenance and unchanged feature behavior.
- FR-004: extend declared-plan commit regression to intents and undeclared scratch exclusion; unit ownership checks.
- FR-005/006, SC-003: compare all migrated body bytes to baseline; review readiness coverage and preserve root drafts.
- Full gate: `PYTEST_XDIST_AUTO_NUM_WORKERS=2 uv run dkify task verify T001`; serial targeted timing check separately. No budget increase.

## Rollout

New authoring defaults change; consumer repositories are not automatically migrated. This repo migrates notes in the same task. No machine setup, feature-plan rename or destructive cleanup. Reverting restores the old convention without data migration.

## Decisions

| Choice | Reason | Alternative rejected |
|---|---|---|
| Numbered intents and frontmatter | Owner requested clean names and in-file metadata | Date-prefixed plans |
| Legacy reader support | Preserve existing consumers | Immediate hard removal |
| Agent allocation | Keep scaffold small | New numbering CLI/service |
| Preserve imported bodies | Retain evidence and honest status | Rewrite or discard notes |

## Risks

- Parallel clones can choose one ID: recheck before merge; no runtime uniqueness guarantee.
- Migrated history still needs publication review under the cleanup intent.
- Core budget is nearly full: extend current expressions without raising it.

## Owner-authorized follow-up: working artifact removal (2026-10-21)

Nick explicitly authorized deleting root `briefs/`, then requested excluding `_research/`, agent folders and Archify artifacts from public source. T002 owns the four brief and 31 research deletions, removal of `.codex/hooks.json` from tracking, root-anchored `.gitignore` entries for those folders and local agent/editor/diagram outputs, `AGENTS.md`, `README.md`, `docs/development.md`, `docs/intents.md`, readiness intent 017, decisions.md and this feature's changelog. Replace live research links in the guides and the watcher/CI comments (`src/dkify/watch.py`, `tests/unit/test_watch.py`, `.github/workflows/ci.yml`). Preserve historical feature inputs/checkpoints and document immutable Git retrieval at baseline e8fa348e79eab9cd6c6adf31071e58a026b08289. No runtime/build code or test reads the retired research or brief files; only documentation references them.

Packaged `src/dkify/share/agents/`, commands, agent-rendering code and synthetic fixtures remain product inputs. Keep local generated files, except temporarily remove the tracked hook file while its deletion commits; regenerate it locally with sync afterward, under the new ignore. Test a clean archived tree with an isolated home to prove sync recreates these surfaces without changing tracked files. T002 was abandoned before edits when the owner expanded scope; that attempt is preserved. Re-begin against the expanded declaration.

Update intent 017 to document this completed preparation without claiming history has been scrubbed. Run task verification and existing context-mode/watch/scaffold checks; do not add tests for document deletion. Build identity, other folder reorganization and public cutover remain future work.
