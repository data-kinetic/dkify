# Feature memory: 827-tag-catalog

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- Principles 2 (verify before done), 3 (stdlib only; `--version` < 60 ms, hooks < 80 ms), 4 (atomic writes), 5 (CLI, NDJSON, schemas and templates are public contracts) and the non-negotiables: budget, merge and release authority are the owner's; enforcement must be truthful.
- Core lines: `CORE_LINES` 18,350, `src/dkify` 18,324 on 75c944f1 (26 free). No production code before Nick's ruling on the Stage 1 measurement (T007 is held for it). Packaged parsers count (N9).
- Consumer defaults do not change: full on every PR until a consumer opts in; collisions only warn in 3.11 (N1 pending); every error falls back to more checking; every new mode ships a planted failure.
- Synthetic fixtures only (the repository is being prepared for publication): no internal hostname, customer name, Plane id or private repository content in any file or commit message.
- Use this checkout's dkify (`uv run --frozen dkify`); never a plain `dkify sync` (it installs a commit-msg hook into the shared `.git/hooks`).
- Commits: author and trailer from `.dk/memory/attribution.md`; no AI co-author or "Generated with" lines; never `--no-verify`; never push (Philipp opens the PRs).

## Important context

- Philipp decided (2026-10-23): N5 JUnit only; N9 parsers count; N11 C1+C2 ship together as 3.11.0, Nick cuts it; N12 C3, C2b, C7-for-dkify after 827; NOENV seeded from dk-data; ENVSEP = non-production → production (dk-alchemy-v3 keeps its branch rule as an override); TYPED = strict typecheck + no explicit any, the annotation grep retires; NODUP keeps its name.
- Design defaults N3, N4, N6, N8, N10, N13 stand as recorded defaults (spec Clarifications).
- 827 is the reserved number; `dkify feature new` would have taken 828 because the reserved branch already existed, so the directory was created at 827 directly.
- `decisions.md` is appended only by T007 (the budget ruling) and the last Stage 6 row, rebased that day: 823 appends at every stage, and a conflicting PR is sent back to In Progress.
- RUNNER_TEMP on the self-hosted pool is per job by construction (just-in-time runner, `--rm` container, tmpfs `_work`; `.dk/ground/tag-catalog.md`); T005 observes it in a run once Philipp allows the probe branch to be pushed.
- A deleted or renamed changed path forces a full run (a deletion leaves nothing to scope by) — added to the design's force-full conditions.
- TYPED moves to Stage 2 as the entry that proves parameters end to end, so `constitution apply C-08` never points at a missing entry between stage merges.
- S3 and S4 share no file; they can run as two worktrees from the Stage 2 merge (plan.md, Rollout). S3's three entry batches are serial: they all edit `share/data/tags.toml`.
- Workflow templates are copied into a project once (`scaffold.seed_ci` writes `dk.yml` only when missing; sync never rewrites it): the new check step, cache and pins reach new projects only, and UPGRADING gives existing ones the edit.
- The AGENTS block's tag table (`context.py`) must read resolved tags, or every `use` reference renders an empty title (T011).
- Tests of proof and modes clear every inherited `GITHUB_*`/`RUNNER_*` variable first: dkify's own CI sets `GITHUB_ACTIONS` and `GITHUB_EVENT_NAME=pull_request`.
- Red-first records are one file per stage (`research/red-first-s<N>.md`) so Stage 3 and Stage 4 declare no common file.
- Stage 0 has no rows; after the planning PR merges the pointer moves to Stage 1 by a Replan history entry.

## Open questions

- [ ] N1 collision transition (Nick)
- [ ] N2 core line raise, from T006's measured ask (Nick)
- [ ] PRRUNNER runner policy (Nick)
- [ ] C7 for dkify in scope of #759 (Nick)
- [ ] N14 contract departures, GITOP verb list, NODUP meaning, VERLOG seed (dk-alchemy-v3 lead; `contracts/dkav3-deviations.md`)
- [ ] T005: may the runner-temp probe branch be pushed? (Philipp)

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Tasks: `tasks.md` · Stages: `stage-status.md`
- Contracts: `contracts/catalog-v1.md`, `contracts/cli.md`, `contracts/proof-envelope.md`, `contracts/ci-template.md`, `contracts/dkav3-deviations.md`
- Grounding: `.dk/ground/tag-catalog.md` · Blockers: `memory/blockers.md`
