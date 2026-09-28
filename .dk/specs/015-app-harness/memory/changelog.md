# Changelog

## Session 2026-09-28T02:34:38Z
- Feature created: app-harness

## 2026-09-27 — /dk-specify
- Wrote `spec.md` from `.dk/briefs/015-app-harness.md` (9 user stories, 30 FRs, 9 SCs, 0 clarification markers), kept on the current branch (`--no-branch`).
- Wrote `checklists/requirements.md` with #439 acceptance coverage and story → FR traceability.
- Filled `memory/context.md` with constraints, scope, autonomous policy decisions and open questions.

<!-- dkify:auto:2026-09-28T02-33-44Z-dk-specify-c857d02db202:begin -->
## dk-specify: done

Attempt: 2026-09-28T02-33-44Z-dk-specify-c857d02db202

Specified the repo-local App Harness (dkify#439, 3.1) as .dk/specs/015-app-harness/spec.md: 9 user stories, 30 functional requirements, 9 success criteria, 0 clarification markers, kept on the current branch.
<!-- dkify:auto:2026-09-28T02-33-44Z-dk-specify-c857d02db202:end -->

## 2026-09-27 — /dk-clarify (auto)

- Run `2026-09-28T02-38-04Z-dk-clarify-c857d07c8580`. Resolved 5 questions as autonomous assumptions: Q1 verify strictness versus `upgrade --check`, Q2 untracked files at render paths, Q3 the describe JSON shape, Q4 how a skill names a CLI command, Q5 the describe timeout.
- Updated FR-002, FR-008, FR-024(c), FR-024(d) and FR-027, and added a `## Clarifications` session to `spec.md`.
- No blockers. The dotted-name check for each agent stays a planning task, as the spec's Assumptions say.

<!-- dkify:auto:2026-09-28T02-38-04Z-dk-clarify-c857d07c8580:begin -->
## dk-clarify: done

Attempt: 2026-09-28T02-38-04Z-dk-clarify-c857d07c8580

Resolved 5 ambiguities in 015-app-harness as recorded autonomous assumptions (verify strictness vs upgrade --check, untracked files at render paths, describe JSON shape, CLI-command matching, describe timeout); updated FR-002, FR-008, FR-024(c), FR-024(d), FR-027.
<!-- dkify:auto:2026-09-28T02-38-04Z-dk-clarify-c857d07c8580:end -->

## 2026-09-27 — /dk-plan (auto)

- Run `2026-09-28T02-40-05Z-dk-plan-c857d0d0e1eb`. Wrote `plan.md`, `research.md` (R1–R10), `data-model.md`, `quickstart.md`, `amendments.md` (A001) and four contracts: `dk.app-harness.v1`, `dk.app-harness-cli.v1`, `harness-verify-cli` and `ledger-app-command-ids`.
- A001 (then D027, now D028): the planning proposal kept a dotted command ID with a dashed render slug. Superseded by the 2026-09-27 owner ruling below.
- D029 (`dkify runs list`), D030 (`[FROZN]` active, `[NOHRN]` defined), D031 (a pre-write `app_harnesses` step, with schemas generated from the validator). These were numbered D028–D030 before the rebase onto the D027 renumbering.
- Updated `.dk/memory/stack.md`, `.dk/tags.yaml` and `.dk/memory/tags.md`. `dkify tag check` passes.

<!-- dkify:auto:2026-09-28T02-40-05Z-dk-plan-c857d0d0e1eb:begin -->
## dk-plan: done

Attempt: 2026-09-28T02-40-05Z-dk-plan-c857d0d0e1eb

Planned 015-app-harness: plan, research R1-R10, data model, 4 contracts, quickstart and amendment A001 (command ID <name>.<verb>, render slug <name>-<verb>, because dotted skills fail in Codex/goose and the Agent Skills spec); decisions D027-D030; [FROZN] tag activated, [NOHRN] defined.
B001 — Dotted command names (<name>.<verb>) are not explicitly invocable in Codex nor bare-name resolvable in goose; resolved by amendment A001 (render slug <name>-<verb>), flagged for user review (Resolved)
<!-- dkify:auto:2026-09-28T02-40-05Z-dk-plan-c857d0d0e1eb:end -->

<!-- dkify:auto:2026-09-28T02-50-38Z-dk-tasks-c857d0073754:begin -->
## dk-tasks: done

Attempt: 2026-09-28T02-50-38Z-dk-tasks-c857d0073754

Generated .dk/specs/015-app-harness/tasks.md: 28 tasks in 12 phases covering FR-001..FR-030 and US-1..US-9; dkify graph declarations is clean and there are no cycles.
B001 — Initial waves table assumed cross-phase parallelism; dkify graph chains every phase to the previous one (graph/build.py phase-order rule), so the real plan is 21 waves. Waves section corrected to the verified schedule, and the independent ledger track flagged for /dk-stage. (Resolved)
B002 — Plan names a CHANGELOG 3.1 entry but the repo has no CHANGELOG.md; mapped to docs/releases-3.1.md following the releases-3.0.md convention. (Resolved)
<!-- dkify:auto:2026-09-28T02-50-38Z-dk-tasks-c857d0073754:end -->

<!-- dkify:auto:2026-09-28T02-55-20Z-dk-graph-c857d05cf3aa:begin -->
## dk-graph: done

Attempt: 2026-09-28T02-55-20Z-dk-graph-c857d05cf3aa

Rebuilt .dk/graph/graph.json: 258 tasks, 1158 declared dependencies, 60 inferred file conflicts; no errors, no GRAPH-SPARSE warning, no cycles.
<!-- dkify:auto:2026-09-28T02-55-20Z-dk-graph-c857d05cf3aa:end -->

<!-- dkify:auto:2026-09-28T02-55-52Z-dk-analyze-c857d0e229d4:begin -->
## dk-analyze: done

Attempt: 2026-09-28T02-55-52Z-dk-analyze-c857d0e229d4

Audited 015-app-harness spec/plan/tasks: graph checks clean, all 30 FRs mapped to tasks; 1 high (render slug `dataset-onboard` silently normalizes to a dk- ID and no task defines how an app run enters the ledger), 1 medium, 3 low, 3 info. No files edited (no --fix).
B001 — `dkify graph cycles`/`orphans` reject --feature; `graph build --feature` overwrote the committed whole-repo .dk/graph/graph.json — restored with git checkout after the checks ran (Resolved)
B002 — Jev coverage pre-pass looked for tasks.md under the main checkout, not this worktree; full manual coverage pass done instead (Resolved)
<!-- dkify:auto:2026-09-28T02-55-52Z-dk-analyze-c857d0e229d4:end -->

## 2026-09-27 — owner rulings applied (manual revision)

- Rebased onto `origin/docs/plugin-harness-split` (0d46683), which renumbered the plugin/harness decision to D027. This feature's decisions are now D028–D033.
- Ruling 1, dashed IDs everywhere: A001 rewritten; spec US-1/2/4/5/7/8 reworded, US-10 added (pack-ID migration), FR-006–FR-012, FR-022, FR-026, FR-028 updated, FR-031–FR-035 added (registry, disjoint namespaces, pack migration, invocation), SC-010 added. Research R1/R2/R5 revised; R11 (registry), R12 (migration) and R13 (goose rendering) added. Tasks T003, T007, T008, T010, T011, T017, T019–T022 revised; T029–T034 added.
- Ruling 2, DK-OS v3 supersedes Carbon: A002 added; every control-plane handoff now reads "DK-OS handoff, deferred until after 016"; one named refusal, `app-command-local-only`.
- Analyze findings cleared: A1 (registry resolution and the invocation path: T003, T030), A2 (T008 names the real `render_command`; goose brace escaping in T029), A3 (override-warning tests in T009/T010), A4 (`init` blocking on `requires` in T010), A5 (plan names `docs/releases-3.1.md`), and the INFO items (spec wording, FR-026 exit code 2).
- New autonomous decisions: D032 (goose `escape_body_braces`), D033 (per-row pack-ID migration and its fixture).
