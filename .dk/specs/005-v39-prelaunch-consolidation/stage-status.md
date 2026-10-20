# Feature 005-v39-prelaunch-consolidation — Stage Status (as of 2026-10-18)

**Branch**: 738-v39-prelaunch-consolidation
**Feature dir**: .dk/specs/005-v39-prelaunch-consolidation/
**Pipeline state**: done
**Current stage pointer**: Stage 4
**Last updated by**: 2026-10-19 review (CI fixes, codex alignment)

<!-- One branch, four stages (owner, 2026-10-18): each stage closes locally on green gates and a green
`dkify check` ([build] autoclose = "local" in .dk/config.local.toml for this run), recorded as
"local: gates and check green, not merged". After Stage 4 the branch is pushed and each stage
becomes one stacked draft PR for review; the agent never merges. -->

## Dashboard

Stage 1 ✅  Stage 2 ✅  Stage 3 ✅  Stage 4 ✅

---

## Stage 1 — Merge 674-memory-hygiene and the legacy purge (US1) ✅

**Entry gate**: spec, plan and tasks analysed (/dk-analyze: no critical or high); baseline suite green on main f6212585
**Exit gate type**: code-only-safe
**Exit gate**: full pytest green; test_core_line_budget ≤ 15,000; `dkify sync`, `doctor`, `check` pass beside an app-owned .dk/manifest.json; `dkify clean --legacy` proven in a temp DKIFY_HOME; local close, PR stacked later
**Task range**: T001-T003,T021
**Delegated via**: /dk-build (serial: lane or self)
**Exit gate result**: local: gates and check green, not merged (T001 c290ae8a, T002 5d59a5b3, T021 ada0f315, T003 a11e3477; CORE_LINES 13,007 after adopt left; `dkify check` pass)
**PR**: #743 (draft, 738-s1-legacy-purge → main)
**Merge sha**: —

- ✅ T001 — merge origin/674-memory-hygiene, raise CORE_LINES to 15,750
- ✅ T002 — retire adopt.py and legacy renders, #733 manifest, pre-#546 Jev readers
- ✅ T021 — CORE_LINES to 15,000 (#740)
- ✅ T003 — dkify clean --legacy and the setup purge

## Stage 2 — The 7-day feedback backlog (US2) ✅

**Entry gate**: Stage 1 closed locally
**Exit gate type**: code-only-safe
**Exit gate**: every incident #713–#737, #704–#706, #708 has a regression test that failed before its fix; full pytest green; hook stop and plan-gate under 80 ms on a 10 MB events.jsonl; local close
**Task range**: T004-T009,T018-T019,T022
**Delegated via**: /dk-swarm (parallel waves)
**Exit gate result**: local: gates and check green, not merged (T004 48d4201b, T005 7b9fb9dc, T006 1094b4ec, T008 2dad8034, T007 25823a6f, T009 6db348df, T018 84b9bc96, T019 da1cacec, T022 64a2eef5; timing suite 46/46 incl. stop + plan-gate on 10 MB events.jsonl; CORE_LINES 13,346)
**PR**: #744 (draft, 738-s2-feedback-backlog → s1)
**Merge sha**: —

- ✅ T004 — sync --check and the harness leg fail closed (#731, #721, #722)
- ✅ T005 — gate budget fairness, nested re-entrancy, pnpm preset, pipe drain (#730, #734, #727, #720)
- ✅ T006 — tail reads and truthful nudges (#715, #716, #723, #735, #736)
- ✅ T007 — plugin runtime files, changed-files delta, rollback -f (#729, #714, #728, #726)
- ✅ T008 — swarm mirror, graph waves --stage, PR URLs, paths with spaces (#718, #719, #717, #713, #724, #737)
- ✅ T009 — feature numbers on every ref, feature rename (#704, #705)
- ✅ T018 — cold-cache plugin hydrate (#725, #732)
- ✅ T019 — date-slug decision/lesson ids, full gates after a default-branch merge (#706, #708)
- ✅ T022 — cold-cache hydrate for dir: sources (review of T018)

## Stage 3 — Tag dictionary, constitution, usage, contracts, Status UI (US3) ✅

**Entry gate**: Stage 2 closed locally
**Exit gate type**: code-only-safe
**Exit gate**: `dkify tag check --self-test` green for 8 tags; `dkify constitution show --scores` prints C-01..C-10; `task verify` captures task.usage from packaged dkify; contract schemas and vectors pinned and their sha posted on dkify#738; dashboard renders the new keys; local close
**Task range**: T010-T013,T020,T023
**Delegated via**: /dk-swarm (parallel waves)
**Exit gate result**: local: gates and check green, not merged (T010 2215922f, T012 a337fe4b, T011 a8c90ebd, T020 621c2b37, T023 10508e12, T013 6bd77965); tag self-test 8/8; contract sha fd3b15bf posted on dkify#738 (issuecomment-6255286856); Status UI rendered from packaged template; CORE_LINES 14,581
**PR**: #745 (draft, 738-s3-dictionary-constitution-usage-ui → s2)
**Merge sha**: —

- ✅ T010 — the 8-tag dictionary with fixtures and --self-test
- ✅ T011 — 3-tier constitution and dkify constitution
- ✅ T012 — run_usage into core (#615)
- ✅ T020 — telemetry digest, dk.incident.v1, dk.heal.patch.v1 contracts
- ✅ T023 — constitution template from the owner's draft (review of T011)
- ✅ T013 — the Status UI dashboard

## Stage 4 — Trace, grounding, product model, heal, and the release ledger (US4) ✅

**Entry gate**: Stage 3 closed locally
**Exit gate type**: code-only-safe
**Exit gate**: `dkify check --trace` clean on this feature; `dkify heal` proven green and red in a temp repo; feedback incidents marked fixed; CORE_LINES ≤ 15,000; --version < 60 ms; hooks < 80 ms; local close, then push and stacked draft PRs
**Task range**: T014-T017,T024-T026
**Delegated via**: /dk-build (lane)
**Exit gate result**: local: gates and check green, not merged (T014 7f93238b, T016 13adc025, T015 5caf0d6c, T017 fe8c2c8d, T024 b3560c40); `dkify check --trace` on 005: 36 requirements, 33 covered, 3 MANUAL, 0 uncovered; CORE_LINES 14,958 / 15,000; timing 46/46; 25 local incidents marked fixed
**PR**: #746 (draft, 738-v39-prelaunch-consolidation → s3)
**Merge sha**: —

- ✅ T014 — dkify check --trace (#709)
- ✅ T015 — grounding notes and the product model (#710, #711)
- ✅ T016 — dkify heal
- ✅ T017 — feedback incidents fixed, ledger rows, budgets confirmed
- ✅ T024 — `check --trace` clean on 005 (Stage 4 exit)
- ✅ T025 — Status UI reads DK-OS's frozen `dk.benchmarks.v1` `cohorts[]` (Track B, 2026-10-19; 46244428)
- ✅ T026 — advisories.json keyed by fingerprint; `fixed_in` a release that doctor compares with the installed dkify (Track B, 2026-10-19; 2297880e)

## Cumulative production state

| Change | Where | Reversal |
|---|---|---|
| setup deletes dkify 3.0 leftovers from DKIFY_HOME (incl. credentials.json) | every machine that runs install.sh / dkify setup | none: deleted outright (owner, 2026-10-18); a 3.0 CLI re-registers |
| no runtime state changed | Stage 2 | — |
| no runtime state changed | Stage 3 | — |
| no runtime state changed | Stage 4 | — |

## New decisions by stage

- Stage 1: D-20261018-core-budget-15000 — CORE_LINES 15,000 for 3.9, 4.0 brings it down (#740); D-20261018-674-squash — 674-memory-hygiene landed as one squashed task commit (task verify cannot commit a merge), PR #712 superseded.

- Stage 2: D-20261018-plugin-delta-env — plugin gates get the task delta as `DK_CHANGED_FILES` (a JSON list file), not a request key, because jev's `dk.plugin-gate.v1` request forbids extras; jev must read it (dk-harnesses). D-20261018-cold-cache-fail-closed — a lock-pinned plugin missing from the cache is fetched (or rebuilt from a `dir:` folder) and hash-checked, else sync fails closed; a cold-cache CI therefore needs marketplace access.

- Stage 3: D-20261018-dkify-ops-pull — dkify-ops pulls `usage export`, `usage digest`, `feedback incidents` (frozen in schemas/contracts/dkify-ops-pull.md); dkify never writes under ops/. D-20261018-constitution-from-draft — the packaged constitution is the owner's C-01..C-10 draft, scores computed, never written.

- Stage 4: D-20261018-heal-validates-first — `dkify heal` never runs an agent: it applies a recipe or the agent's `--patch` in `.dk/runs/<run>/heal-wt`, runs the full gates, and writes `dk.heal.patch.v1` / lands the commit only when green (and only with `--apply`).

## Replan history

- 2026-10-19: T025 added to Stage 4 after close. Track B froze `dk.benchmarks.v1` as `cohorts[]`, matched on (stack, lane); dkify adapted, no contract byte changed, pin fd3b15bf unchanged.
- 2026-10-19: T026 added after Track B's sync answer. dkify's advisories reader read an array and treated `fixed_in` as opaque, but the seam (D165) keys advisories by fingerprint and `fixed_in` is a release. dkify adapted, since the reader was unmerged.

- 2026-10-19: CI red on #744–#746, all Pythons: gate preflight looked up `cd` on PATH (macOS ships /usr/bin/cd, Linux does not). Fixed on 738-s2 (e5bf636d) and merged up s2 → s3 → this branch. #746 also failed on 3.12.3 only: argparse rejected `feedback add --command c words…`; options now go first (d3a010bc).
- 2026-10-19: Local review fixes (no tasks.md rows; dkify's own incidents): swarm worktrees never registered in projects.txt (f19991c6); doctor names missing skills/hooks and an unregistered project (d55d2b85); tests no longer leak events into the repo's events.jsonl (7c0fe213). Root cause of the review: this repo's .claude/ had been emptied around 2026-10-09 and it was not registered, so no sync restored it.
- 2026-10-19: Codex alignment (owner ask): lanes pin codex model + reasoning effort (fast/docs gpt-6-luna medium, mid gpt-6.1-sol medium, premium gpt-6-astra high, judge gpt-6.1-sol high), Codex gets SessionEnd/UserPromptSubmit and `$dk-build` nudges, skills name `spawn_agent` (6a1de8e7); rules allow --json reads, doctor flags one model on every lane (7aef7a2f, dkify#765, #763); codex enabled in this repo (b3019636). Codex's workspace-write sandbox keeps .git read-only, so verify/merge/prepare prompt for approval (owner: keep the prompts); `build.codex_sandbox = "danger-full-access"` lets /dk-build run Codex unattended after a relaunch (4b6826db).
- 2026-10-19: dk-os's #760–#764 fixed (1d0f20c7, 0ec2e228; #763 names the config layer, d654151f). CORE_LINES 15,000 → 15,100 (owner, D-20261019-core-budget-15100). Incidents fixed: #779/#777/#774 (8aaf1f7f), #773 (bfceb510), #782/#784/#781 (2f83a171), #771/#776 (5f445da2), #786 (77e1cec4); #775/#772 (2d38df91) and #770/#778 (b6835a05) were already fixed here. Left for after launch: #769, #753, #780, #783, #785.
- 2026-10-19: Owner: codex model ids are not dkify defaults (b07f7bf9). dkify ships each lane's codex_effort; ids come from DK-OS's server layer for an org, else the machine. A public read-only DK-OS model manifest for unconnected installs is a DK-OS follow-up.

**Next action**: Push 738-s2, 738-s3 and this branch so #744–#746 re-run CI; then review the four stacked draft PRs (one per stage) and merge them in order; then run the joint E2E on dkify#738 once Track B posts DK-OS LOCAL DOCKER READY.
