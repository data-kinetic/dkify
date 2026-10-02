# dkify unification plan — `015-unify-baseline`

*2026-09-28. Repo: dkify `main` @ abe65074 (3.0.0rc3), the version of record. Target: the 83-item common baseline shared with DK-OS v3 and DK Alchemy (`pres/baseline-items.json`). Where the baseline manifests and the truth ledger disagree, the truth ledger wins: lanes are `fast/docs/mid/premium/judge`, DK-OS v3 is the control plane, and run sync is `POST /v1/run-sync` with `dk.run.sync.v2`. Nothing in the repos was modified.*

This file is written to drop into `.dk/specs/015-unify-baseline/` (015 is the next free number after `014-auto-adopt`). The **Stages** section is `plan.md`, and the **Tasks** section is `tasks.md` in dkify's own format. Machine-readable twin: `dkify.json`.

## At a glance

- **Baseline items:** 83. **met 25**, **partial 32**, **missing 22**, **n-a 4**.
- **dkify-specific items:** 18 (`DK-U-01` to `DK-U-18`). These are the concrete dkify changes that several baseline items share.
- **Stages:** 13. Each stage is one PR, and they are ordered. S1 to S6 are the external-story fixes. S7 to S12 finish the standard tier, and S13 is the optional advanced tier.
- **Propagation is the constraint.** Only *generated* files spread through `dkify upgrade`. `.github/workflows/ci.yml` and `.dk/tags.yaml` are *seeded*: dkify writes them once, and after that the repo owns them. So a template fix reaches another repo in only three ways:
  - `upgrade` rewrites the repo's copy, if the copy is still byte-for-byte what dkify wrote (DK-U-04 extends that mechanism to ci.yml).
  - `dkify doctor` detects the old shape and prints the fix.
  - The repo edits its copy by hand.
  DK-OS's ci.yml, tags.yaml and tags.md have all been edited, so the CI and tag fixes need small DK-OS edits. The hook, `suites.mk`, `ci-emit.sh`, commit-msg hook and command fixes arrive automatically.

### Propagation legend

| Value | Meaning |
|---|---|
| `upgrade` | generated file: reaches every repo on its next `dkify upgrade` |
| `upgrade-if-pristine` | seeded file: refreshed only where the repo's copy is byte-for-byte what dkify wrote (REFRESH_UNTOUCHED_SEEDS); otherwise `dkify doctor` flags it and the repo edits its own copy |
| `tool` | behaviour of the dkify binary / runner image: reaches a repo when it bumps its dkify version or CI image pin |
| `per-repo` | project-owned: each repo applies it itself |
| `dkify-only` | dkify's own repo only |
| `n/a` | nothing ships |

## Summary: all 83 baseline items

| Id | Tier | Item | State | Stage | Effort | Propagates |
|---|---|---|---|---|---|---|
| BL-REPO-01 | minimum | context: AGENTS.md | **partial** | S7 | S | dkify-only |
| BL-REPO-02 | minimum | context: CLAUDE.md | **partial** | S7 | S | tool |
| BL-REPO-03 | standard | .goosehints / .codex / other agent surfaces | **partial** | S7 | S | upgrade-if-pristine |
| BL-REPO-04 | minimum | .dk/memory/principles.md | **met** | S7 | S | upgrade-if-pristine |
| BL-REPO-05 | minimum | .dk/memory/lessons.md | **partial** | S8 | M | tool |
| BL-REPO-06 | minimum | .dk/memory/decisions.md | **partial** | S8 | S | tool |
| BL-REPO-07 | standard | .dk/memory/attribution.md | **met** | — | — | upgrade |
| BL-REPO-08 | standard | .dk/memory/tags.md | **partial** | S5 | M | upgrade |
| BL-REPO-09 | advanced | .dk/memory/constitution.md | **missing** | S5 | S | upgrade-if-pristine |
| BL-REPO-10 | minimum | .dk/plans/YYYY-MM-DD-<topic>.md | **partial** | S8 | S | tool |
| BL-REPO-11 | standard | .dk/specs/<NNN-feature>/{spec,plan,tasks}.md | **met** | — | — | n/a |
| BL-REPO-12 | standard | .dk/specs/<NNN-feature>/stage-status.md | **partial** | S10 | M | tool |
| BL-REPO-13 | advanced | .dk/specs/<NNN-feature>/memory/{context,blockers,changelog}.md | **met** | — | — | upgrade |
| BL-REPO-14 | advanced | .dk/plans/work-orders/ | **missing** | S8 | S | per-repo |
| BL-REPO-15 | minimum | .dk/tags.yaml | **met** | S5 | S | tool |
| BL-REPO-16 | standard | .dk/gates.yaml | **met** | — | — | n/a |
| BL-REPO-17 | standard | .dk/models.yaml | **met** | — | — | upgrade-if-pristine |
| BL-REPO-18 | minimum | .claude/settings.json | **partial** | S1 | S | upgrade |
| BL-REPO-19 | standard | .dk/manifest.json | **met** | — | — | n/a |
| BL-REPO-20 | standard | Scaffold/install commits contain only scaffold-owned files and land as their own PR (dkify | **partial** | S2 | M | upgrade-if-pristine |
| BL-REPO-21 | standard | Put .dk/memory under the freshness gate (Alchemy exempts it today, alch-C-05). | **missing** | S8 | L | tool |
| BL-REPO-22 | standard | .dk/** except .dk/*.sqlite, raw run logs, .venv | **met** | — | — | upgrade |
| BL-HOOK-01 | minimum | An edit under .dk/specs/<feature>/ needs that feature's plan.md; pre-plan artifacts (spec. | **partial** | S1 | M | upgrade |
| BL-HOOK-02 | standard | Warn when a write lands outside the session's project; a hook cannot judge whether that is | **partial** | S1 | S | upgrade |
| BL-HOOK-03 | minimum | Run `dkify tag check --changed --severity error`; on failure tell the agent to fix the vio | **partial** | S1 | S | upgrade |
| BL-HOOK-04 | standard | Name the session for its mandate (<org>/[<program>/]<project>/<focus>); append spawn to ~/ | **met** | — | — | upgrade |
| BL-HOOK-05 | standard | The harness, not the agent, records session close (P7). Alchemy defines no SessionEnd hook | **met** | — | — | upgrade |
| BL-HOOK-06 | standard | sed -i / shell writes bypass Edit\|Write matchers -> CI tag check over the whole tree | **partial** | S2 | S | upgrade-if-pristine |
| BL-HOOK-07 | standard | Codex and Goose have no hooks -> same CI gates apply to every PR regardless of author | **partial** | S2 | S | upgrade-if-pristine |
| BL-HOOK-08 | standard | hooks exit 0 when dkify is missing -> CI runs dkify from a pinned image | **partial** | S2 | S | upgrade-if-pristine |
| BL-HOOK-09 | standard | Hooks are plain bash, read the JSON payload from stdin, and never discard it (the old hook | **partial** | S1 | S | upgrade |
| BL-HOOK-10 | standard | Each hook's header states what it cannot catch. | **partial** | S1 | S | upgrade |
| BL-HOOK-11 | standard | Tests assert the blocking exit code (today tests pin 1 — change to 2). | **partial** | S1 | S | dkify-only |
| BL-CI-G-01 | minimum | A pull_request trigger is never restricted by base branch. | **met** | S4 | S | tool |
| BL-CI-G-02 | minimum | Workflows that provide a required check carry no `paths:` filter; never rename them (add j | **met** | S4 | S | tool |
| BL-CI-G-03 | minimum | group: ${{ github.workflow }}-${{ github.ref }}; cancel-in-progress only for pull_request. | **missing** | S4 | S | upgrade-if-pristine |
| BL-CI-G-04 | minimum | timeout-minutes on every job | **missing** | S4 | S | upgrade-if-pristine |
| BL-CI-G-05 | minimum | top-level permissions: contents: read; widen per job | **partial** | S2 | S | upgrade-if-pristine |
| BL-CI-G-06 | minimum | Third-party actions pinned by full SHA + version comment; grouped Dependabot | **missing** | S4 | M | upgrade-if-pristine |
| BL-CI-G-07 | standard | Org tooling consumed as a pinned image digest, never a moving tag | **partial** | S2 | M | upgrade-if-pristine |
| BL-CI-G-08 | standard | Bot PRs opened with a GitHub App token (GITHUB_TOKEN PRs trigger no checks) | **n-a** | — | — | n/a |
| BL-CI-G-09 | minimum | `\|\| true` on a gating command (Alchemy lint: yamllint \|\| true, then grep 'error') | **met** | S4 | S | tool |
| BL-CI-G-10 | minimum | continue-on-error / soft_fail on a required leg | **met** | S4 | S | tool |
| BL-CI-G-11 | minimum | exit 0 when the checking tool is missing (dkify scaffold ci.yml template — ships to every  | **missing** | S2 | S | upgrade-if-pristine |
| BL-CI-G-12 | minimum | treating 'zero suites/checks ran' as success (DK-OS make test: 'all 0 suites passed') | **missing** | S2 | S | upgrade |
| BL-CI-G-13 | minimum | test-guarded checks `[ ! -f <test> ] \|\| …` that pass when the test is deleted | **partial** | S5 | S | tool |
| BL-CI-G-14 | minimum | skip-green on a missing secret on automatic triggers ([LOUD], alch-D-06) | **missing** | S4 | S | dkify-only |
| BL-CI-G-15 | minimum | Unrecognized or mixed paths fail the path classifier (.github/path-classifier.yaml) | **n-a** | — | — | n/a |
| BL-CI-G-16 | minimum | Shallow clone fails freshness rather than guessing (exit 2) | **missing** | S8 | S | tool |
| BL-CI-G-17 | minimum | Every tag declares enforce[] (grep must:absent \| command must_exit:0 \| file_exists \| manua | **met** | — | — | tool |
| BL-CI-G-18 | minimum | manual legs report SKIP, never PASS | **met** | — | — | tool |
| BL-CI-G-19 | minimum | Activate a tag only in the commit that makes its check pass (alch-D-12) | **partial** | S5 | S | tool |
| BL-CI-G-20 | minimum | Budgets say how they are enforced — hard (refused at spend time) or scored (measured after | **missing** | S5 | S | tool |
| BL-CI-G-21 | minimum | CI tag job: dkify tag check --severity error on every PR and main push, from the pinned im | **partial** | S2 | S | upgrade-if-pristine |
| BL-CI-G-22 | standard | Every gate ships a deliberately broken fixture and a self-test that must reject it (and ac | **partial** | S5 | M | tool |
| BL-CI-G-23 | advanced | One file maps changed paths to classes (infra-direct-to-main, staging-first, gitops-two-ap | **n-a** | — | — | n/a |
| BL-CI-G-24 | minimum | emissions: annotations `::error file=,line=,title=[TAG]::what — fix: how` + one-screen ste | **missing** | S3 | M | tool |
| BL-CI-G-25 | standard | PRs write '## Unreleased'; a bot assigns VERSION after merge via App PR. One place sets ea | **partial** | S12 | M | dkify-only |
| BL-CI-G-26 | standard | flake rate by workflow | **missing** | S12 | S | tool |
| BL-CI-G-27 | standard | runner minutes per PR | **missing** | S12 | S | tool |
| BL-CI-G-28 | standard | time to green per PR | **missing** | S12 | S | tool |
| BL-CI-G-29 | standard | checks ran vs required (catches #1144-class regressions) | **missing** | S12 | M | tool |
| BL-CI-G-30 | standard | annotation led to a fix without a human | **missing** | S12 | M | tool |
| BL-WORK-01 | standard | 3+ steps -> plan file first; clear-root-cause bug fixes may skip (significant bugs get .dk | **met** | — | — | n/a |
| BL-WORK-02 | standard | implement/swarm refuse without a refinement certificate fingerprinting spec/plan/tasks (re | **met** | — | — | tool |
| BL-WORK-03 | standard | each phase runs as its own process (dk-auto) so every boundary is a resumable checkpoint | **met** | — | — | n/a |
| BL-WORK-04 | standard | drive phases through the CLI, not an in-context skill call — a skill call has no process b | **met** | — | — | n/a |
| BL-WORK-05 | minimum | One stage = one PR. stage-status.md records each stage's PR URL and merge SHA and a non-em | **partial** | S10 | M | tool |
| BL-WORK-06 | standard | CODEOWNERS + ruleset required reviews | **missing** | S11 | S | per-repo |
| BL-WORK-07 | standard | sub-issues + `Closes #n` in PR body | **missing** | S11 | M | upgrade |
| BL-WORK-08 | standard | PR template with stage/spec/plan links | **missing** | S11 | S | upgrade-if-pristine |
| BL-WORK-09 | standard | versioned ruleset export (gh api) in repo | **missing** | S11 | M | tool |
| BL-WORK-10 | standard | committed labels file + sync workflow | **missing** | S11 | S | upgrade |
| BL-WORK-11 | standard | waves come from the dependency graph (dk-graph), never from [P] markers; conflicts abort,  | **met** | — | — | tool |
| BL-WORK-12 | standard | one agent per git worktree; one session per tree, named <org>/[<program>/]<project>/<focus | **met** | — | — | tool |
| BL-WORK-13 | standard | one throwaway test DB per worktree (PR #28) | **n-a** | — | — | n/a |
| BL-WORK-14 | standard | hard caps, e.g. 4 workers / 4 worktrees (PARLL) | **met** | — | — | tool |
| BL-WORK-15 | standard | sub-agents cannot push; publishing is a human (or App) step — today a regex denylist in dk | **partial** | S11 | S | tool |
| BL-WORK-16 | standard | Tasks carry [model:<lane>] / [fallback:<lane>]; lanes (impl-premium, impl-mid, docs-cheap) | **met** | S7 | S | dkify-only |
| BL-WORK-17 | advanced | supervisor runs brief -> merged PR and escalates on exactly four triggers (destructive, un | **partial** | S13 | S | upgrade |
| BL-WORK-18 | advanced | critic subagents end with a machine-parseable VERDICT line; irreversible items need an ADR | **partial** | S13 | M | upgrade |
| BL-WORK-19 | minimum | attribution: one bot author + fixed trailer; per-model Co-Authored-By banned; enforced by  | **partial** | S6 | M | upgrade |
| BL-WORK-20 | advanced | telemetry: off by default, 3-key opt-in, whitelist projection via outbox; DK-OS v3 is the  | **partial** | S9 | L | tool |

### dkify-specific unification items

| Id | Item | Implements | Stage | Effort | Propagates |
|---|---|---|---|---|---|
| DK-U-01 | Hook exit codes: exit 2 everywhere a hook means 'no' | BL-HOOK-01, BL-HOOK-03, BL-HOOK-11 | S1 | S | upgrade |
| DK-U-02 | Scaffold CI template fails closed and runs a pinned dkify | BL-CI-G-11, BL-CI-G-12, BL-CI-G-21, BL-HOOK-06, BL-HOOK-07, BL-HOOK-08, BL-CI-G-07 | S2 | M | upgrade-if-pristine |
| DK-U-03 | `make test` fails when zero suites are registered | BL-CI-G-12 | S2 | S | upgrade |
| DK-U-04 | Make seeded-file fixes reach repos that never touched them, and flag the rest | BL-REPO-19 | S2 | M | tool |
| DK-U-05 | tags.md generated from tags.yaml | BL-REPO-08 | S5 | M | upgrade |
| DK-U-06 | Run-sync client to dk.run.sync.v2 at POST /v1/run-sync (work order W5, run-sync part) | BL-WORK-20 | S9 | L | tool |
| DK-U-07 | Telemetry endpoint consistency (events.py probe, flush.py, exporter, AGENTS.md, docs) | BL-WORK-20, BL-REPO-01 | S9 | S | tool |
| DK-U-08 | Attribution enforced: commit-msg hook + CI check, shipped as generated artifacts | BL-WORK-19 | S6 | M | upgrade |
| DK-U-09 | Step-summary / annotation helper every scaffolded repo gets | BL-CI-G-24 | S3 | M | upgrade |
| DK-U-10 | Action SHA pinning + Dependabot (dkify and template) | BL-CI-G-06 | S4 | M | upgrade-if-pristine |
| DK-U-11 | Job timeouts on every job | BL-CI-G-04 | S4 | S | upgrade-if-pristine |
| DK-U-12 | Concurrency never cancels main | BL-CI-G-03 | S4 | S | upgrade-if-pristine |
| DK-U-13 | `dkify ci lint`: one workflow-policy checker shipped to every repo | BL-CI-G-01, BL-CI-G-02, BL-CI-G-03, BL-CI-G-04, BL-CI-G-05, BL-CI-G-06, BL-CI-G-09, BL-CI-G-10, BL-CI-G-11, BL-CI-G-14 | S4 | M | tool |
| DK-U-14 | Tag loader refuses test-guarded command legs; `dkify tag migrate --guards` | BL-CI-G-13 | S5 | S | tool |
| DK-U-15 | One place sets dkify's version | BL-CI-G-25 | S12 | S | dkify-only |
| DK-U-16 | Retire lingering surfaces of retired agents | BL-REPO-03 | S7 | S | upgrade-if-pristine |
| DK-U-17 | Canonical-name sweep (glossary) | BL-REPO-01, BL-REPO-15, BL-WORK-16 | S7 | S | dkify-only |
| DK-U-18 | Pinned-image rollout to consumers | BL-CI-G-07 | S2 | S | per-repo |

---

# plan.md — Stages

**Rules for every stage:**
- One stage is one PR, cut from `main` after the previous stage has merged.
- A stage's Exit gate is met only when its commit SHA is on `main`, and `stage-status.md` records the PR URL, the merge SHA and a non-empty Next action.
- Every new gate ships with a planted violation that must fail ([GATENEG]).
- Rendered copies in dkify's own tree (`.claude/hooks`, skills, `tags.md`) are re-rendered in the same PR as the source change. dkify's tests read those copies, and `dkify check` fails on stale bytes.
- Downstream `dkify upgrade` PRs in DK-OS and Alchemy are scaffold-only PRs (principle 7).

```
S1 hooks ─┬─> S2 CI template ──> S3 emissions ──> S4 ci lint ──> S5 tags ──> S6 attribution
          │                                                          │
          │                                                          ├──> S7 context ──> S8 memory
          │                                                          └──> S9 run-sync v2 (needs DK-OS interface #2)
          └──> S10 plan scope + stage proof (also needs S3) ──> S11 GitHub objects (also needs S4) ──> S12 version + CI data (also needs S6) ──> S13 roles (optional)
```

The arrows show merge order. S9 needs S5 and the DK-OS interface decision. S10 needs S1 and S3. So once S5 has merged, S9 and S10 can run beside S6 to S8, each in its own worktree and PR.

## Stage 1 — Hooks that actually block

**Goal.** Every hook that means 'no' exits 2, so Claude Code stops the edit (PreToolUse) or feeds the failure back (PostToolUse); tests pin 2; the generated AGENTS block stops overclaiming.

**Items.** BL-REPO-18, BL-HOOK-01, BL-HOOK-02, BL-HOOK-03, BL-HOOK-09, BL-HOOK-10, BL-HOOK-11, DK-U-01

**Size.** 8 items (M:1, S:7); tasks T001, T002, T003, T004, T005, T006, T007, T008, T009.

**Entry gate**
- Spec 015-unify-baseline (spec.md, plan.md, tasks.md, stage-status.md) merged on main as its own docs-only PR.
- Decision recorded (next free D-number) on which Claude Code hook JSON field carries a non-blocking warning to the model (BL-HOOK-02), checked against the current hooks documentation.

**Exit gate**
- tests/test_plan_hook.py, tests/test_tag_check_hook.py, tests/test_hook_headers.py, tests/test_claude_settings.py green on py3.11/3.13/3.14.
- Mutation proof in the PR description: reverting either hook to `exit 1` turns the suite and the scaffold-job 'rendered hooks block' step red.
- `dkify check` and `dkify upgrade --check` clean on dkify's own tree (re-rendered .claude/hooks in the same PR).
- stage-status.md: Stage 1 PR URL + merge SHA + Next action.

**Rollout / propagation.** Release (rc). DK-OS (rc2) and Alchemy (2.5.1) hooks are pristine generated files, so each repo's scaffold-only `dkify upgrade` PR picks them up. Alchemy also gains session-name, cross-repo-edit and SessionEnd with that upgrade.

**Risks**
- Blocking is now real: an agent editing tasks.md under a plan-less feature is stopped. Intended; the stderr text says how to proceed.
- Machines without dkify see one 'dkify not installed' message per session from tag-check (exit 2 once).

## Stage 2 — Scaffold CI fails closed and runs a pinned dkify

**Goal.** The CI template every repo is seeded with installs dkify from the SHA-pinned runner image, fails when dkify is missing, when zero tag checks run and when zero test suites are registered; seeded-file fixes reach repos that never edited their copy, and doctor flags the rest.

**Items.** BL-REPO-20, BL-HOOK-06, BL-HOOK-07, BL-HOOK-08, BL-CI-G-05, BL-CI-G-07, BL-CI-G-11, BL-CI-G-12, BL-CI-G-21, DK-U-02, DK-U-03, DK-U-04, DK-U-18

**Size.** 13 items (M:4, S:9); tasks T010, T011, T012, T013, T014, T015, T016, T017, T018.

**Entry gate**
- S1 merged; build-runner has published ghcr.io/data-kinetic/dkify:<S1 merge SHA>.
- A test org repo (or /tmp fixture in CI) can pull the private image with GITHUB_TOKEN + packages: read.

**Exit gate**
- dkify scaffold job proves (a) no dkify -> exit 1, (b) zero active tags -> exit 1, (c) planted NOLOG via printf -> exit 1, (d) clean -> exit 0, (e) `make test` with zero suites -> exit 1.
- Doctor fixture: a DK-OS-shaped edited ci.yml triggers the new DK code; a pristine one is refreshed by `dkify upgrade`.
- `dkify ci lint` does not exist yet, so the template is reviewed against the ci-gate contract by hand in this PR (S4 mechanises it).

**Rollout / propagation.** Release. Downstream: suites.mk is generated and pristine in DK-OS and Alchemy, so `dkify upgrade` makes `make test` fail on zero suites — DK-OS must register its suites (or set DK_ALLOW_NO_SUITES with a reason) in the same upgrade PR. DK-OS's ci.yml is edited, so it applies the new tag step by hand (`dkify upgrade --show-seed-diff .github/workflows/ci.yml`). Alchemy bumps its principle-tags PIN (DK-U-18).

**Risks**
- A brand-new repo with no source files: NOLOG has nothing in scope. Until S6 adds ATTRB (always runnable), the error message tells the author to activate a tag; document it in the release note.
- The image is private: consumers need package read access granted to the repo.

## Stage 3 — CI talks back: file, rule, fix

**Goal.** Every dkify gate emits `::error file=,line=,title=[TAG]::what — fix: how` and a one-screen step summary; scaffolded repos get the same helper for their own steps.

**Items.** BL-CI-G-24, DK-U-09

**Size.** 2 items (M:2); tasks T019, T020, T021, T022, T023.

**Entry gate**
- S2 merged (the template shape the helper is wired into).

**Exit gate**
- `dkify tag check --format github` on a planted violation prints the exact annotation (unit test).
- Every job in dkify's ci.yml writes $GITHUB_STEP_SUMMARY (asserted by a final step reading the summary file).
- ci-emit.sh is in the manifest as generated; `dkify check` clean.

**Rollout / propagation.** Release. ci-emit.sh reaches every repo on upgrade; the template adoption reaches pristine ci.yml copies, others copy the steps.

**Risks**
- Annotation limits (10 errors per step shown inline) — the summary carries the full list.

## Stage 4 — CI hygiene, enforced by `dkify ci lint`

**Goal.** One workflow-policy checker (R1-R13) that dkify runs on itself and ships to every repo: unfiltered PR triggers, no paths on required checks, PR-only cancellation, timeouts, top-level read permissions, SHA pins with Dependabot, no `|| true` / continue-on-error / exit-0-on-missing-tool / skip-green on a missing secret, no dangling needs:.

**Items.** BL-CI-G-01, BL-CI-G-02, BL-CI-G-03, BL-CI-G-04, BL-CI-G-06, BL-CI-G-09, BL-CI-G-10, BL-CI-G-14, DK-U-10, DK-U-11, DK-U-12, DK-U-13

**Size.** 12 items (M:3, S:9); tasks T024, T025, T026, T027, T028, T029.

**Entry gate**
- S3 merged (lint reports through the emit helper).

**Exit gate**
- `dkify ci lint --selftest` fails on every planted-bad workflow; `dkify ci lint` passes on dkify's four workflows and on the rendered template.
- 30 of 30 action uses SHA-pinned with version comments; .github/dependabot.yml present; template pins equal dkify's own (drift check).
- ci.yml concurrency cancels only pull_request runs; every job has timeout-minutes; jev-live fails loudly without its secret.

**Rollout / propagation.** Release. The lint is tool behaviour (reaches repos with the dkify bump); the template's pins/timeouts/concurrency reach pristine ci.yml copies; DK-OS already pins 23/26 and has Dependabot; Alchemy's 59 workflows get a lint report to burn down (not a gate there until its owners opt in).

**Risks**
- Dependabot PRs open with GITHUB_TOKEN and still get checks (pull_request from a same-repo branch); no App token needed for this stage.

## Stage 5 — Tags tell the truth

**Goal.** tags.md becomes wholly generated from tags.yaml; SPEND stops claiming 'hard'; the loader refuses test-guarded legs; tags activate only when green; GATENEG (placement + fixture) is ported and active in dkify.

**Items.** BL-REPO-08, BL-REPO-09, BL-REPO-15, BL-CI-G-13, BL-CI-G-19, BL-CI-G-20, BL-CI-G-22, DK-U-05, DK-U-14

**Size.** 9 items (M:3, S:6); tasks T030, T031, T032, T033, T034, T035, T036.

**Entry gate**
- S3 and S4 merged (annotations; shared workflow parser for gateneg).

**Exit gate**
- dkify's tags.md == render(tags.yaml); `dkify check` fails STALE on a hand edit (test).
- Loader refusals (SPEND hard, guarded legs, unknown applies_to) each have a failing fixture.
- `dkify ci gateneg --selftest` red on both planted cases; GATENEG active in dkify's tags.yaml and green.

**Rollout / propagation.** Release. tags.md changes class seeded -> generated: the first upgrade in DK-OS and Alchemy migrates it (hand prose to tags-notes.md). tags.yaml stays seeded: DK-OS runs `dkify tag migrate --guards` and relabels SPEND in its own copy; doctor prints both instructions.

**Risks**
- Loader refusals would break a consumer's CI the moment it bumps dkify: ship them as `--lint` failures plus doctor warnings for one release, then as load errors.

## Stage 6 — Attribution enforced

**Goal.** Agent commits carry the bot identity and trailer, and banned per-model trailers are rejected, by a generated commit-msg hook locally and by `dkify attribution check --range` in CI for every author.

**Items.** BL-WORK-19, DK-U-08

**Size.** 2 items (M:2); tasks T037, T038, T039.

**Entry gate**
- S3 (annotations) and S5 (ATTRB joins the starter tag set) merged.

**Exit gate**
- Fixture-repo tests for the four cases in DK-U-08.
- dkify's own CI runs the range check on PR commits; a planted commit with 'Co-Authored-By: Claude' on a temp branch fails it (selftest step).
- `dkify init` in a fresh repo leaves core.hooksPath set (or the chaining shim) and doctor silent.

**Rollout / propagation.** Release. .dk/githooks/commit-msg is generated (reaches every repo on upgrade); hooksPath is set by `dkify upgrade` where unset; the CI range check reaches pristine ci.yml copies and the ATTRB tag reaches repos that activate it.

**Risks**
- Agent harnesses append vendor trailers automatically (this very session's harness asks for 'Co-Authored-By: Claude'); the hook rejects them and the message tells the agent to strip the line — expect friction in the first week.
- Agent-environment detection is heuristic; CI's banned-trailer check is the gate of record.

## Stage 7 — Context files tell the truth

**Goal.** CLAUDE.md is a pointer only; AGENTS.md's hand header is short, names DK-OS v3 as the control plane and stops claiming specs 009-012 are unbuilt; retired agent surfaces are gone; canonical names are enforced by a GLOSS tag.

**Items.** BL-REPO-01, BL-REPO-02, BL-REPO-03, BL-REPO-04, BL-WORK-16, DK-U-16, DK-U-17

**Size.** 7 items (S:7); tasks T040, T041, T042, T043, T044.

**Entry gate**
- S5 merged (tag loader); S1 merged (generated block wording).

**Exit gate**
- `dkify check --strict` clean (CLAUDE.md pointer-only).
- GLOSS tag active in dkify and its planted-violation CI step red/green as expected.
- AGENTS.md lines outside the markers <= 25 (asserted by a test).

**Rollout / propagation.** dkify-only except the CLAUDE.md doctor check and models.yaml retired-column cleanup (tool / upgrade-if-pristine).

**Risks**
- The endpoint sentence is transitional until S9 lands.

## Stage 8 — Memory hygiene and freshness

**Goal.** `dkify memory check` (lessons format, decision IDs, root plans, work orders) and `dkify memory freshness` (git-dated, fails closed on shallow clones) run in CI; dkify's own memory is pruned to pass them.

**Items.** BL-REPO-05, BL-REPO-06, BL-REPO-10, BL-REPO-14, BL-REPO-21, BL-CI-G-16

**Size.** 6 items (L:1, M:1, S:4); tasks T045, T046, T047.

**Entry gate**
- S3 and S5 merged.

**Exit gate**
- lessons.md < 200 lines and every entry well-formed; decisions Next ID correct; no plan-like *.md at root; work-orders/ present.
- Freshness: backdated fixture fails, shallow clone exits 2, real job uses fetch-depth 0 and passes.

**Rollout / propagation.** Release. Both commands are tool behaviour; FRESH ships as an available tag. Each repo prunes its own memory (Alchemy: D043 x5, empty index, month-old progress.md).

**Risks**
- Freshness thresholds are judgement calls; start at warn in consumers, error in dkify.

## Stage 9 — Run sync speaks DK-OS v3 (work order W5, run-sync part)

**Goal.** Finished runs sync as dk.run.sync.v2 to POST /v1/run-sync with X-DKOS-Org; capabilities from GET /v1/capabilities; no v1 fallback; one module builds every DK-OS URL; the readiness probe and delivery agree.

**Items.** BL-WORK-20, DK-U-06, DK-U-07

**Size.** 3 items (L:2, S:1); tasks T048, T049, T050, T051, T052.

**Entry gate**
- S5 merged (NOCARB is a tag). DK-OS open interface #2 agreed (org slug via GET /v1/session).
- Vendored DK-OS schema digest matches packages/contracts/dkify/dkify-pin.json.

**Exit gate**
- Contract test against the vendored v2 schema; fake-server tests (no /orgs/ request ever made).
- NOCARB tag active; docs/tech/telemetry.md and AGENTS.md name only /v1/run-sync (+ OTLP).
- Live check against DK-OS staging with a test org: one run lands and shows on /mesh (W5 acceptance T147 partial).

**Rollout / propagation.** Release. Cross-repo: DK-OS removes the path-rewriting adapter from apps/api/test/mesh/dkify-client.contract.test.ts and bumps dkify-pin.json to the release SHA; W5 mesh-write routes stay open until DK-OS adds /v1/mesh/* writes.

**Risks**
- Any installation still pointed at Carbon breaks unless it sets telemetry.legacy_carbon for one release.

## Stage 10 — Plan gate scoped to the work; stage proof in code

**Goal.** plan-before-edit asks for the plan of THIS feature or a plan changed on this branch (no more 'any plan anywhere'); `dkify stage check` proves each closed stage has a PR URL, a merge SHA that is on main, and a non-empty Next action.

**Items.** BL-REPO-12, BL-HOOK-01, BL-WORK-05

**Size.** 3 items (M:3); tasks T053, T054.

**Entry gate**
- S1 merged (exit 2) and S3 merged (annotations for `dkify stage check`).

**Exit gate**
- Hook part-B tests; `dkify stage check --verify-merged` fixtures; 015's own stage-status passes the check.

**Rollout / propagation.** Release. Hook is generated (upgrade); stage check is tool behaviour; dk-stage.md (generated) calls it on close.

**Risks**
- Code edits on a branch with no plan are now blocked in Claude sessions; ad-hoc work needs a dated plan in .dk/plans first.

## Stage 11 — GitHub objects as files

**Goal.** CODEOWNERS, PR template, labels file + sync, sub-issues with `Closes #n`, and a versioned ruleset with a drift check — so the rules that live in GitHub's UI live in the repo too.

**Items.** BL-WORK-06, BL-WORK-07, BL-WORK-08, BL-WORK-09, BL-WORK-10, BL-WORK-15

**Size.** 6 items (M:2, S:4); tasks T055, T056, T057, T058.

**Entry gate**
- S4 merged (lint rules R11, R12); S10 merged (stage check reads PR bodies).
- Owner confirms the CODEOWNERS team handle and creates the App secret for ruleset export.

**Exit gate**
- Ruleset JSON committed; drift job green; lint R11/R12 selftests red.
- dk-taskstoissues creates sub-issues in a sandbox repo (manual evidence in the PR).

**Rollout / propagation.** Release. dk-taskstoissues/dk-stage are generated (upgrade); CODEOWNERS/PR template seeded opt-in (`dkify init --github-objects`); ruleset export is tool behaviour, each repo commits its own export.

**Risks**
- Sub-issue and issue-dependency APIs are newer GitHub features; fall back to body text when the API returns 404 and say so.

## Stage 12 — One version source and CI run data

**Goal.** dkify's version is set in one place with a '## Unreleased' changelog; `dkify ci stats` reports flake rate, runner minutes, time to green, checks-ran-vs-required and annotation-to-fix.

**Items.** BL-CI-G-25, BL-CI-G-26, BL-CI-G-27, BL-CI-G-28, BL-CI-G-29, BL-CI-G-30, DK-U-15

**Size.** 7 items (M:3, S:4); tasks T059, T060.

**Entry gate**
- S3 (annotations) and S6 (bot identity) merged; S11 (required-checks list / ruleset export).

**Exit gate**
- Version test and PR-diff rule selftest; stats fixtures for all five metrics; scheduled ci-metrics run posts a summary.

**Rollout / propagation.** dkify-only for versioning; `dkify ci stats` is tool behaviour, the workflow is per-repo opt-in.

**Risks**
- Needs a token that can read Actions data; a missing token fails the scheduled run.

## Stage 13 — Advanced roles (optional)

**Goal.** dk-conductor escalates only on the four triggers; critic prompts end with a parseable VERDICT line; irreversible items need an ADR and two critics.

**Items.** BL-WORK-17, BL-WORK-18

**Size.** 2 items (M:1, S:1); tasks T061.

**Entry gate**
- S1-S12 merged; owner decides whether dkify adopts the advanced tier now.

**Exit gate**
- Template and parser tests.

**Rollout / propagation.** Release. dk-conductor is generated (upgrade).

**Risks**
- Advanced tier; skipping it leaves the baseline 'standard' complete.

## Cross-repo dependencies

| When | Repo | What |
|---|---|---|
| after S1 release | DK-OS v3, Alchemy | Scaffold-only `dkify upgrade` PR. The hooks are pristine generated files in both repos, so they refresh automatically. Alchemy moves from 2.5.1 to 3.x, which also brings the lane rename, SessionEnd and the new plan hook |
| after S2 release | DK-OS v3 | Apply the new tag step to its edited ci.yml (`dkify upgrade --show-seed-diff`). Register its test suites before `suites.mk` makes zero suites fail (gap #3) |
| after S2 release | Alchemy | Bump the `PIN` in `.github/workflows/principle-tags.yaml:55` from 4dc5757 to the new release SHA |
| after S5 release | DK-OS v3 | Run `dkify tag migrate --guards` over its 15 guarded tags (gap #4), and relabel SPEND in its tags.yaml |
| before S9 | DK-OS v3 | Settle open interface #2 (org slug from `GET /v1/session`) |
| after S9 release | DK-OS v3 | Remove the adapter in `apps/api/test/mesh/dkify-client.contract.test.ts`, and bump `packages/contracts/dkify/dkify-pin.json` |
| later | DK-OS v3 | Add the `/v1/mesh/*` write routes (open interface #1). This finishes W5's mesh half, which this plan leaves open |

---

# tasks.md — Tasks

*The format is dkify's own. `[needs:]` edges drive `dk-graph` waves, and `[P]` is informational only. `[model:<lane>]` uses the 3.0 lanes.*

## S1 — Hooks that actually block

- [ ] T001 [S1] [model:docs] Confirm Claude Code hook JSON output fields (PreToolUse additionalContext vs permissionDecision) and record the decision — `.dk/memory/decisions.md`
- [ ] T002 [S1] [model:mid] [needs:T001] PLAN_BEFORE_EDIT_HOOK and TAG_CHECK_HOOK exit 2; tag-check reads payload, once-per-session 'dkify not installed' notice, `--path` — `src/dkify/agents/claude.py, src/dkify/tags_cli.py`
- [ ] T003 [P] [S1] [model:mid] PreToolUse matcher Edit|Write|MultiEdit — `src/dkify/agents/claude.py`
- [ ] T004 [S1] [model:mid] [needs:T001] cross-repo-edit emits its warning as hook JSON on stdout — `src/dkify/agents/claude.py`
- [ ] T005 [P] [S1] [model:mid] 'CANNOT CATCH:' header line on every hook; fix tag-check and cross-repo-edit headers — `src/dkify/agents/claude.py`
- [ ] T006 [P] [S1] [model:docs] Generated AGENTS block and plans README stop saying 'blocked' for code paths — `src/dkify/scaffold/context.py, templates/scaffold/plans-README.md`
- [ ] T007 [S1] [model:mid] [needs:T002,T003,T004,T005] Tests: exit 2, tag-check hook, headers, matcher — `tests/test_plan_hook.py, tests/test_tag_check_hook.py, tests/test_hook_headers.py, tests/test_claude_settings.py`
- [ ] T008 [S1] [model:mid] [needs:T002] CI scaffold job step: run the RENDERED hooks with planted payloads — `.github/workflows/ci.yml`
- [ ] T009 [S1] [model:mid] [needs:T002,T003,T004,T005,T006] Re-render dkify's own .claude/ (dogfood) and verify check / upgrade --check — `.claude/hooks/*, .claude/settings.json, .dk/manifest.json`

## S2 — Scaffold CI fails closed and runs a pinned dkify

- [ ] T010 [S2] [model:mid] Template tag step: pinned image install, version==pin check, exit 2 -> error, planted NOLOG step; permissions block — `templates/scaffold/github-ci.yml`
- [ ] T011 [S2] [model:mid] [needs:T010] render_ci injects DKIFY_PIN from dkify/_build.json ('UNSET' when unstamped); project job permissions — `src/dkify/scaffold/stack.py`
- [ ] T012 [P] [S2] [model:mid] suites.mk: zero suites fail unless DK_ALLOW_NO_SUITES has a reason — `templates/scaffold-make/suites.mk`
- [ ] T013 [P] [S2] [model:fast] Seed NOLOG active in the scaffold tags.yaml — `templates/scaffold/tags.yaml`
- [ ] T014 [S2] [model:mid] [needs:T010] Refresh ci.yml when it equals its recorded hash; doctor codes for the fail-open tag step and SPEND hard; `upgrade --show-seed-diff` — `src/dkify/scaffold/artifacts.py, src/dkify/scaffold/refresh.py, src/dkify/doctor_checks/`
- [ ] T015 [S2] [model:mid] [needs:T010] `dkify upgrade --check-pr-scope`; template runs check + upgrade --check — `src/dkify/scaffold/upgrade.py, templates/scaffold/github-ci.yml`
- [ ] T016 [P] [S2] [model:fast] dkify CI: dogfood step (check + upgrade --check on this tree) — `.github/workflows/ci.yml`
- [ ] T017 [S2] [model:mid] [needs:T010,T011,T012,T013] Scaffold job negative proofs (a)-(e) — `.github/workflows/ci.yml`
- [ ] T018 [S2] [model:docs] [needs:T017] Release note: pin SHA, DK-OS/Alchemy follow-ups (DK-U-18) — `docs/releases-3.0.md`

## S3 — CI talks back: file, rule, fix

- [ ] T019 [S3] [model:mid] emit.py: annotate() with escaping, summary() — `src/dkify/ci/emit.py`
- [ ] T020 [P] [S3] [model:mid] Grep legs record line numbers; command legs point at their tags.yaml line — `src/dkify/tags/check.py`
- [ ] T021 [S3] [model:mid] [needs:T019,T020] `--format github` on tag check, check (memory/stage/lint/attribution adopt it as they land) — `src/dkify/tags_cli.py, src/dkify/check.py`
- [ ] T022 [S3] [model:mid] [needs:T019] Generated ci-emit.sh wrapper — `templates/scripts/ci-emit.sh, src/dkify/scaffold/artifacts.py`
- [ ] T023 [S3] [model:mid] [needs:T021,T022] Adopt in dkify ci.yml (planted-failure + hygiene steps) and in the template; summary-present assertion — `.github/workflows/ci.yml, templates/scaffold/github-ci.yml`

## S4 — CI hygiene, enforced by `dkify ci lint`

- [ ] T024 [S4] [model:mid] ci/lint.py rules R1-R13 + --selftest fixtures — `src/dkify/ci/lint.py, tests/fixtures/ci-lint/`
- [ ] T025 [P] [S4] [model:fast] Pin all 30 action uses; trivy to a release SHA — `.github/workflows/*.y*ml`
- [ ] T026 [P] [S4] [model:fast] dependabot.yml (github-actions + uv/pip, grouped); seed one into the scaffold — `.github/dependabot.yml, templates/scaffold/dependabot.yml`
- [ ] T027 [P] [S4] [model:mid] Concurrency PR-only; timeouts on every job; jev-live fails loudly without its secret — `.github/workflows/*.y*ml, templates/scaffold/github-ci.yml, src/dkify/scaffold/stack.py`
- [ ] T028 [S4] [model:mid] [needs:T024] required-checks.txt; template-pin drift check — `.github/required-checks.txt, src/dkify/ci/lint.py`
- [ ] T029 [S4] [model:mid] [needs:T024,T025,T026,T027,T028] Run lint + selftest in dkify CI and the template; CILINT tag — `.github/workflows/ci.yml, templates/scaffold/github-ci.yml, templates/scaffold/tags.yaml`

## S5 — Tags tell the truth

- [ ] T030 [S5] [model:mid] tags.md generated (class change + upgrade migration to tags-notes.md); drop hand table/preset from the template — `src/dkify/scaffold/artifacts.py, src/dkify/scaffold/upgrade_steps.py, templates/scaffold/tags.md`
- [ ] T031 [P] [S5] [model:mid] Schema name dk.tags.v1 (alias dk-tags.v1); applies_to validation; constitution pointer fix — `src/dkify/tags/model.py, templates/scaffold/tags.yaml, .dk/tags.yaml`
- [ ] T032 [P] [S5] [model:mid] SPEND relabel + HARD_BUDGETS validation; generated table shows real enforcement — `src/dkify/tags/budgets.py, src/dkify/tags/model.py`
- [ ] T033 [P] [S5] [model:mid] Guarded-leg refusal + `dkify tag migrate --guards` — `src/dkify/tags/model.py, src/dkify/tags/migrate.py`
- [ ] T034 [P] [S5] [model:mid] `dkify tag activate <ID>` — `src/dkify/tags_cli.py`
- [ ] T035 [S5] [model:mid] [needs:T024] Port GATENEG (placement + fixture) as `dkify ci gateneg`; add secret-grep and schema-drift negative steps; activate in dkify — `src/dkify/ci/gateneg.py, .github/workflows/ci.yml, .dk/tags.yaml`
- [ ] T036 [S5] [model:mid] [needs:T030,T031,T032,T033,T034,T035] Regenerate dkify's tags.md; tests for every refusal — `.dk/memory/tags.md, tests/test_tags.py`

## S6 — Attribution enforced

- [ ] T037 [S6] [model:mid] `dkify attribution check-msg` and `check --range` with annotations — `src/dkify/attribution.py, src/dkify/attribution_cli.py`
- [ ] T038 [S6] [model:mid] [needs:T037] Generated .dk/githooks/commit-msg; hooksPath or chaining shim at init/upgrade; doctor code — `templates/scripts/commit-msg, src/dkify/scaffold/init.py, src/dkify/doctor_checks/`
- [ ] T039 [S6] [model:mid] [needs:T037] ATTRB starter tag; range check in dkify CI and template; planted-commit selftest — `templates/scaffold/tags.yaml, .github/workflows/ci.yml, templates/scaffold/github-ci.yml`

## S7 — Context files tell the truth

- [ ] T040 [S7] [model:fast] CLAUDE.md pointer-only; `check --strict` + doctor code — `CLAUDE.md, src/dkify/check.py`
- [ ] T041 [P] [S7] [model:docs] Rewrite AGENTS.md hand header (<=25 lines, DK-OS v3, no 009-012 claim) — `AGENTS.md`
- [ ] T042 [P] [S7] [model:docs] Restate principles.md overclaims (template + own) — `templates/scaffold/principles.md, .dk/memory/principles.md`
- [ ] T043 [P] [S7] [model:mid] Remove .cursor/; drop retired agent columns (DEFAULT_MODELS + upgrade transform) — `src/dkify/agents/models.py, src/dkify/scaffold/artifacts.py`
- [ ] T044 [S7] [model:docs] [needs:T041] Canonical-name sweep in README/docs; GLOSS tag + planted step — `README.md, docs/**, .dk/tags.yaml, .github/workflows/ci.yml`

## S8 — Memory hygiene and freshness

- [ ] T045 [S8] [model:mid] `dkify memory check` (lessons, decisions, root plans, work orders) — `src/dkify/memory_cli.py`
- [ ] T046 [S8] [model:docs] [needs:T045] Prune/reformat lessons.md; fix decisions Next ID; archive plans; move notes.md and AGENT_HANDOVER.md; create work-orders/ with the inbound DK-OS order — `.dk/memory/, .dk/plans/`
- [ ] T047 [P] [S8] [model:premium] `dkify memory freshness` with shallow-clone exit 2; FRESH tag; CI job with fetch-depth 0 + shallow proof — `src/dkify/memory/freshness.py, templates/scaffold/tags.yaml, .github/workflows/ci.yml`

## S9 — Run sync speaks DK-OS v3 (work order W5, run-sync part)

- [ ] T048 [S9] [model:premium] dkos_client.py: /v1 URLs, X-DKOS-Org, Idempotency-Key; org slug from GET /v1/session — `src/dkify/dkos_client.py, src/dkify/enrollment.py`
- [ ] T049 [S9] [model:premium] [needs:T048] run_sync default v2; exporter/flush/operational_sync/verify_live through dkos_client; no v1 fallback; legacy_carbon opt-in — `src/dkify/run_sync.py, src/dkify/telemetry/*.py, src/dkify/operational_sync.py`
- [ ] T050 [S9] [model:mid] [needs:T048] events.py readiness = capabilities; delete harness/runs probe — `src/dkify/telemetry/events.py`
- [ ] T051 [S9] [model:mid] [needs:T049,T050] Vendor DK-OS v2 schema + digest check; contract and fake-server tests; NOCARB tag — `tests/fixtures/dkos/, tests/test_run_sync.py, .dk/tags.yaml`
- [ ] T052 [S9] [model:docs] [needs:T049] docs/tech/telemetry.md and AGENTS.md endpoint sentence — `docs/tech/telemetry.md, AGENTS.md`

## S10 — Plan gate scoped to the work; stage proof in code

- [ ] T053 [S10] [model:mid] Plan hook part B: feature from branch; plan changed on branch; drop root fallbacks — `src/dkify/agents/claude.py, tests/test_plan_hook.py`
- [ ] T054 [P] [S10] [model:mid] `dkify stage check [--verify-merged] [--pr-body]`; dk-stage close calls it; 015 stage-status passes — `src/dkify/stage_cli.py, templates/commands/dk-stage.md`

## S11 — GitHub objects as files

- [ ] T055 [S11] [model:docs] CODEOWNERS + PR template (dkify; seeded opt-in for projects) — `.github/CODEOWNERS, .github/pull_request_template.md, templates/scaffold/`
- [ ] T056 [P] [S11] [model:mid] labels.yml generated from the taxonomy; labels-sync workflow; lint R12 — `.github/labels.yml, .github/workflows/labels-sync.yml`
- [ ] T057 [P] [S11] [model:mid] dk-taskstoissues sub-issues + issues.json; dk-stage Closes lines — `templates/commands/dk-taskstoissues.md, templates/commands/dk-stage.md`
- [ ] T058 [P] [S11] [model:mid] `dkify github ruleset export/check`; ruleset-drift workflow; commit export; restate the push rule — `src/dkify/github_cli.py, .github/rulesets/, .github/workflows/ruleset-drift.yml`

## S12 — One version source and CI run data

- [ ] T059 [S12] [model:fast] Single version source; CHANGELOG '## Unreleased'; PR version-change rule — `src/dkify/__init__.py, CHANGELOG.md, src/dkify/ci/lint.py`
- [ ] T060 [P] [S12] [model:mid] `dkify ci stats` (metrics 26-30) + ci-metrics workflow — `src/dkify/ci/stats.py, .github/workflows/ci-metrics.yml`

## S13 — Advanced roles (optional)

- [ ] T061 [S13] [model:mid] Four-trigger escalation in dk-conductor; VERDICT contract + parser; two-critic quorum for irreversible items — `templates/commands/dk-conductor.md, src/dkify/pipeline/`

---

# Per-item detail

Each entry lists: state and evidence (path:lines in the dkify snapshot), the target (the best-in-class source to port), the exact change, the negative test that proves it, effort, stage, dependencies and propagation.

## Repo contract

### BL-REPO-01 — context: AGENTS.md

*repo-contract · tier minimum · **partial** · stage S7 · effort S · propagates `dkify-only`*

- **Evidence:**
  - AGENTS.md:1-61 hand-written header: names carbon as the control plane (26-35), calls specs 009-012 unimplemented research kits (11-14; contradicted TL-158) and names POST /orgs/:orgId/harness/runs as telemetry ingest (55-61; contradicted TL-116)
  - AGENTS.md:63-236 generated block is accurate except :177 'an edit without a plan file is blocked' (rendered by src/dkify/scaffold/context.py:201-204; contradicted TL-045)
- **Target:** Mechanism: dkify's own generated block (best-in-class P2). Shape: DK-OS-v3/AGENTS.md short header + generated block. Vocabulary: pres/glossary.md
- **Change:** Rewrite AGENTS.md lines 1-61 to <=25 lines: (1) repo role 'the tool, not a project'; (2) routing table dkify | a dkify project | DK-OS v3 (the control plane; carbon was its predecessor); (3) standalone-by-default paragraph; (4) one endpoint sentence: 'finished runs sync to DK-OS v3 as dk.run.sync.v2 at POST /v1/run-sync' (until S9 merges: '...moving there under work order W5'). Delete the specs 009-012 sentence; point to .dk/specs/*/stage-status.md instead. Move 'Learned User Preferences/Workspace Facts' (238-246) into .dk/memory/lessons.md entries. The :177 overclaim is fixed at its source in S1 (context.py). Add a dkify-only tag GLOSS to .dk/tags.yaml: kind grep, must absent, scope [AGENTS.md, CLAUDE.md, README.md, docs/**, templates/scaffold/**, templates/commands/**], pattern '(?i)(carbon[^\n]{0,40}control plane|/orgs/:orgId/harness/runs|dk-tags\.v1)', allow lines via '# dk:allow GLOSS <reason>'.
- **Negative test:** Plant 'carbon is the control plane' in docs/README.md -> `dkify tag check --tag GLOSS` exits 1 naming docs/README.md; remove -> exit 0 (CI step 'GLOSS can fail').
- **Depends on:** S5 (tag loader changes), S9 (final endpoint sentence)

### BL-REPO-02 — context: CLAUDE.md

*repo-contract · tier minimum · **partial** · stage S7 · effort S · propagates `tool`*

- **Evidence:**
  - CLAUDE.md:1-62 hand-written copy of AGENTS.md's preamble, so Claude loads it twice (TL-014, dkify-D-01)
  - CLAUDE.md:63-67 pointer block (@AGENTS.md) is correct, rendered from dkify.scaffold.context:CLAUDE_POINTER_BLOCK (manifest class merge)
- **Target:** DK-OS-v3/CLAUDE.md (5-line generated pointer, nothing else)
- **Change:** Delete CLAUDE.md:1-62 so the file is exactly the pointer block. Add a check to src/dkify/check.py (and a doctor code, next free DK0xx): 'CLAUDE.md carries N non-blank lines outside the dk:generated pointer block; context belongs in AGENTS.md' -> warning in `dkify doctor`, failure in `dkify check --strict`. Run `dkify check --strict` in dkify's own CI.
- **Negative test:** Append one line to CLAUDE.md outside the markers -> `dkify check --strict` exits 1 naming CLAUDE.md:<line>; restore -> exit 0. Unit test in tests/test_claude_md_pointer.py.

### BL-REPO-03 — .goosehints / .codex / other agent surfaces

*repo-contract · tier standard · **partial** · stage S7 · effort S · propagates `upgrade-if-pristine`*

- **Evidence:**
  - .goosehints:1-171 is the generated block copy (merge class); .codex/skills/* and .claude/skills/* rendered from templates/commands/*.md (manifest 'generated')
  - .cursor/hooks/state/continual-learning.json: surface of a retired agent, not in the manifest
  - .dk/models.yaml:18-84 still carries cursor/gemini/qwen/opencode columns after the matrix was cut to claude/codex/goose (TL-170)
- **Target:** dkify render path (already best-in-class); retirement via src/dkify/scaffold/retirement.py + REFRESH_UNTOUCHED_SEEDS
- **Change:** Delete .cursor/ from dkify. In src/dkify/agents/models.py DEFAULT_MODELS drop the retired agent keys; add transform `drop_retired_agent_columns` to the MODELS_REL artifact in src/dkify/scaffold/artifacts.py (~line 527) so `dkify upgrade` removes retired columns from an untouched models.yaml and `dkify doctor` reports them in an edited one.
- **Negative test:** Fixture models.yaml (pristine rc3 bytes) with a cursor column -> `dkify upgrade` removes it; edited fixture -> doctor warning names the column; hand edit inside .goosehints generated block -> `dkify check` reports STALE (existing behaviour, keep test).

### BL-REPO-04 — .dk/memory/principles.md

*repo-contract · tier minimum · **met** · stage S7 · effort S · propagates `upgrade-if-pristine`*

- **Evidence:**
  - .dk/memory/principles.md:1-79: bar (Simple/Complete/Senior) + numbered rules
  - overclaims to restate: :3 'Every dk command reads this. Every agent honors it' (TL-166); :24 'Present the plan, wait for approval, then execute' contradicted by /dk-auto (TL-082)
- **Target:** —
- **Change:** Restate in templates/scaffold/principles.md and dkify's copy: :3 -> 'Agents are told to read this before any task; nothing checks that they did.' :24 -> 'Interactive sessions present the plan and wait for approval; autonomous runs (dk-auto, dk-conductor) proceed and escalate only on their defined triggers.'
- **Negative test:** tests/test_templates_truth.py asserts the rendered principles.md contains neither contradicted sentence; re-inserting either fails the test.

### BL-REPO-05 — .dk/memory/lessons.md

*repo-contract · tier minimum · **partial** · stage S8 · effort M · propagates `tool`*

- **Evidence:**
  - .dk/memory/lessons.md: 504 lines, 43 '## ' entries, only 21 carry 'Root cause' (template at :6-16); no index, no pruning (TL-009, TL-012)
- **Target:** DK-OS-v3/.dk/memory/lessons.md (56 lines, consistent format)
- **Change:** New `dkify memory check` (src/dkify/memory_cli.py, registered in cli.py): parses lessons.md entries (`## YYYY-MM-DD — title`) and fails on an entry missing any of Context / What happened / Root cause / Lesson / Tags; warns above 300 lines. One-off in dkify: rewrite the ~22 off-format entries; move entries older than 30 days whose rule already lives in decisions.md or tags.yaml to .dk/memory/archive/lessons-2026-09.md with a one-line index left behind; target <200 lines. Add the check to dkify CI and to the scaffold CI template.
- **Negative test:** Fixture lessons.md with one entry lacking '**Root cause**' -> `dkify memory check` exits 1 with `::error file=.dk/memory/lessons.md,line=<n>,title=[LESSON]::` (S3 format); well-formed fixture exits 0.
- **Depends on:** S3

### BL-REPO-06 — .dk/memory/decisions.md

*repo-contract · tier minimum · **partial** · stage S8 · effort S · propagates `tool`*

- **Evidence:**
  - .dk/memory/decisions.md: 26 '## D' headings, all unique, ADR format (dkify-C-03)
  - .dk/memory/decisions.md:428 '<!-- Next ID: D026 -->' although D026 already exists at :7 — the stale-counter shape behind Alchemy's D043 x5; nothing checks it
- **Target:** —
- **Change:** `dkify memory check` also: decision IDs unique; `Next ID` marker > max ID; heading shape `## D\d{3} — <title> (<date>)`. Fix dkify's marker to D027.
- **Negative test:** Fixture with two '## D043' headings and 'Next ID: D040' -> exit 1 naming both lines; fixed fixture -> exit 0.
- **Depends on:** BL-REPO-05

### BL-REPO-07 — .dk/memory/attribution.md

*repo-contract · tier standard · **met** · stage — · effort — · propagates `upgrade`*

- **Evidence:**
  - .dk/memory/attribution.md (71 lines, manifest class generated, rendered by attribution.render_rule_file)
  - AGENTS.md:145-165 generated copy
- **Target:** dkify (best-in-class P12 client side)
- **Change:** None here; enforcement is BL-WORK-19 (S6).
- **Negative test:** Existing render tests; S6 adds the enforcement tests.

### BL-REPO-08 — .dk/memory/tags.md

*repo-contract · tier standard · **partial** · stage S5 · effort M · propagates `upgrade`*

- **Evidence:**
  - .dk/memory/tags.md:117-148 generated block matches tags.yaml
  - .dk/memory/tags.md:6-37 hand table lists ten 'active' tags when tags.yaml activates only NOLOG (TL-036) and cites .dk/distributor/tests/ which does not exist (TL-168)
  - src/dkify/scaffold/artifacts.py:36 SEEDED_MEMORY includes tags.md, so the hand section is never refreshed (TL-034); templates/scaffold/tags.md:1-30 is the seed
- **Target:** DK-OS-v3/.dk/memory/tags.md (hand section defers to the generated block)
- **Change:** Make tags.md wholly generated: move 'tags.md' from SEEDED_MEMORY to GENERATED_MEMORY and render the whole file from tags.yaml (reuse dkify.tags.migrate.render_markdown) with header 'GENERATED from .dk/tags.yaml by dkify — edit that file'. Upgrade migration (src/dkify/scaffold/upgrade_steps.py): pristine seeded copy -> replace; edited copy -> move everything outside the dk:generated markers to .dk/memory/tags-notes.md (seeded, project-owned), then write the generated file, and say so in upgrade output. Delete templates/scaffold/tags.md's hand table and distributor preset. Regenerate dkify's own.
- **Negative test:** Activate TYPED in .dk/tags.yaml without regenerating -> `dkify check` exits 1 'STALE .dk/memory/tags.md'; hand-add a row to tags.md -> STALE; fixture upgrade of an edited 2.5.1 tags.md -> tags-notes.md holds the prose and tags.md equals render(tags.yaml).

### BL-REPO-09 — .dk/memory/constitution.md

*repo-contract · tier advanced · **missing** · stage S5 · effort S · propagates `upgrade-if-pristine`*

- **Evidence:**
  - .dk/memory/constitution.md absent (TL-037) while .dk/tags.yaml:9 and templates/scaffold/tags.yaml:9 say 'Guidelines go in .dk/memory/constitution.md'
  - templates/scaffold/constitution-template.md exists for /dk-constitution
- **Target:** dk-alchemy/.dk/memory/constitution.md (76-line charter) — advanced tier; not adopted for dkify
- **Change:** Do not add a charter to dkify (principles.md carries the bar). Fix the dangling pointer in templates/scaffold/tags.yaml and dkify's tags.yaml header: 'Guidelines go in .dk/memory/principles.md, or in constitution.md where /dk-constitution has written one.'
- **Negative test:** tests/test_templates_truth.py: every repo path named in the header of a freshly `dkify init`-ed tags.yaml exists or is marked optional; re-introducing the bare constitution.md pointer fails.

### BL-REPO-10 — .dk/plans/YYYY-MM-DD-<topic>.md

*repo-contract · tier minimum · **partial** · stage S8 · effort S · propagates `tool`*

- **Evidence:**
  - .dk/plans/: 56 dated plans, none archived, although templates/scaffold/plans-README.md:8-11 says delete or archive after merge (dkify-C-04)
  - repo root holds plan-like files: notes.md (29 KB), AGENT_HANDOVER.md (17 KB)
  - .claude/hooks/plan-before-edit.sh:98-106 still accepts todo.md / *.plan.md at repo root as a plan
- **Target:** DK-OS-v3/.dk/plans (dated, work orders separated)
- **Change:** Move notes.md and AGENT_HANDOVER.md to .dk/plans/archive/ (or delete if superseded). Create .dk/plans/archive/ and move plans whose work has merged. `dkify memory check --plans`: fail on a *.md at repo root outside an allowlist (README, AGENTS, CLAUDE, LICENSE, CHANGELOG, CONTRIBUTING, SECURITY); warn above 20 unarchived plans. The hook's root fallbacks are removed in S10 (BL-HOOK-01).
- **Negative test:** Plant PLAN.md at repo root -> `dkify memory check --plans` exits 1 naming it; remove -> exit 0.
- **Depends on:** BL-REPO-05

### BL-REPO-11 — .dk/specs/<NNN-feature>/{spec,plan,tasks}.md

*repo-contract · tier standard · **met** · stage — · effort — · propagates `n/a`*

- **Evidence:**
  - .dk/specs/001..014 carry spec/plan/tasks (e.g. 001-phase7-telemetry, 009, 013); 003 and 012 are research kits without plan.md
- **Target:** —
- **Change:** None.
- **Negative test:** —

### BL-REPO-12 — .dk/specs/<NNN-feature>/stage-status.md

*repo-contract · tier standard · **partial** · stage S10 · effort M · propagates `tool`*

- **Evidence:**
  - templates/scaffold/stage-status-template.md:1-6 and templates/commands/dk-stage.md:70 make 'Next action' the cold-resume contract (prose)
  - only .dk/specs/001-phase7-telemetry/stage-status.md exists (:154 Next action); templates/scripts/read-stage-status.sh parses but never fails
- **Target:** DK-OS-v3/.dk/specs/003-enable-dkify-enrollment/stage-status.md (PR URL + merge SHA + Next action per stage)
- **Change:** New `dkify stage check [<feature>|--all]` (src/dkify/stage_cli.py; parse with the same rules as read-stage-status.sh): fail when a stage-status.md has an empty or missing '## Next action', or a ✅ stage without '**PR**: <url>' and a merge SHA. Wire into dkify CI and the scaffold CI template. Write .dk/specs/015-unify-baseline/stage-status.md for this plan.
- **Negative test:** Fixture with a ✅ stage whose PR line is 'not opened' -> exit 1 naming the stage heading line; fixture with empty Next action -> exit 1; the 001 file -> exit 0.
- **Depends on:** S3

### BL-REPO-13 — .dk/specs/<NNN-feature>/memory/{context,blockers,changelog}.md

*repo-contract · tier advanced · **met** · stage — · effort — · propagates `upgrade`*

- **Evidence:**
  - .gitattributes:1-4 merge=union for .dk/specs/*/memory/{blockers,context,changelog}.md; written by dkify.scaffold.init:ensure_gitattributes (merge class)
- **Target:** DK-OS-v3/.gitattributes (same lines)
- **Change:** None.
- **Negative test:** —

### BL-REPO-14 — .dk/plans/work-orders/

*repo-contract · tier advanced · **missing** · stage S8 · effort S · propagates `per-repo`*

- **Evidence:**
  - no .dk/plans/work-orders/ in dkify, although dkify is the addressee of DK-OS-v3/.dk/plans/work-orders/2026-09-24-dkify-split-and-enrolment.md (W1-W5)
- **Target:** DK-OS-v3/.dk/plans/work-orders/ (To/From, items with Today/Ask/Acceptance)
- **Change:** Create .dk/plans/work-orders/ with an inbound record 2026-09-24-from-dk-os-split-and-enrolment.md (To/From + per-item status; W5 -> this plan's S9). Document the format in templates/scaffold/plans-README.md (seeded). `dkify memory check` validates work-order files: **To**/**From** present, every item has Ask and Acceptance.
- **Negative test:** Fixture work order missing '**To**' or an item without Acceptance -> exit 1 naming the line.
- **Depends on:** BL-REPO-05

### BL-REPO-15 — .dk/tags.yaml

*repo-contract · tier minimum · **met** · stage S5 · effort S · propagates `tool`*

- **Evidence:**
  - .dk/tags.yaml:1-125; tags without enforce[] refused at load (src/dkify/tags/model.py:280-287)
  - drift: schema name `dk-tags.v1` in src/dkify/tags/model.py:1,13 and templates/scaffold/tags.yaml:1 vs `dk.tags.v1` in dkify's own header :1 (glossary canonical: dk.tags.v1, TL-039)
  - .dk/tags.yaml:117 CTXBG applies_to uses retired names dk.implement/dk.auto/dk.swarm (template uses dk-implement)
- **Target:** —
- **Change:** SCHEMA = 'dk.tags.v1' in tags/model.py (accept 'dk-tags.v1' as a load alias with a deprecation note); fix templates/scaffold/tags.yaml:1; fix dkify's applies_to to dk-implement/dk-auto/dk-swarm; loader warns on an applies_to entry that is not a registered command.
- **Negative test:** tags.yaml with applies_to [dk.implement] -> `dkify tag check --lint` exits 1 naming the budget; corrected -> 0.

### BL-REPO-16 — .dk/gates.yaml

*repo-contract · tier standard · **met** · stage — · effort — · propagates `n/a`*

- **Evidence:**
  - .dk/gates.yaml:41-50 forbid_output ['no tests ran']; decisions.md:402 D025 (cannot-run = environment fault)
- **Target:** DK-OS gates.yaml (forbids 'No test files found', min_tests: 1)
- **Change:** None.
- **Negative test:** —

### BL-REPO-17 — .dk/models.yaml

*repo-contract · tier standard · **met** · stage — · effort — · propagates `upgrade-if-pristine`*

- **Evidence:**
  - .dk/models.yaml:17-84 lanes premium/mid/docs/fast/judge (3.0 canonical, TL-087); src/dkify/config/lane_migrate.py migrates pre-3.0 names
- **Target:** dkify (best-in-class lanes)
- **Change:** None here; retired agent columns are removed under BL-REPO-03.
- **Negative test:** —

### BL-REPO-18 — .claude/settings.json

*repo-contract · tier minimum · **partial** · stage S1 · effort S · propagates `upgrade`*

- **Evidence:**
  - .claude/settings.json:5 PreToolUse matcher 'Edit|Write' (source src/dkify/agents/claude.py:362), so MultiEdit skips plan-before-edit and cross-repo-edit (TL-046); PostToolUse :20 includes MultiEdit
- **Target:** hook-contract.yaml (Edit|Write|MultiEdit)
- **Change:** CLAUDE_SETTINGS PreToolUse matcher -> 'Edit|Write|MultiEdit' (claude.py:362). settings.json is merge class, so upgrade merges dkify's contribution.
- **Negative test:** tests/test_claude_settings.py: re.fullmatch(matcher, 'MultiEdit') for the plan hook; reverting to 'Edit|Write' fails. Hook test with a MultiEdit payload for a plan-less feature -> rc 2.

### BL-REPO-19 — .dk/manifest.json

*repo-contract · tier standard · **met** · stage — · effort — · propagates `n/a`*

- **Evidence:**
  - .dk/manifest.json: 143 entries (117 generated / 16 seeded / 10 merge), dkify_version 3.0.0rc3
  - src/dkify/scaffold/manifest.py:3-20 refresh/conflict rules; src/dkify/check.py fails on STALE
- **Target:** dkify (best-in-class P2)
- **Change:** None here (S2 extends REFRESH_UNTOUCHED_SEEDS for ci.yml).
- **Negative test:** —

### BL-REPO-20 — Scaffold/install commits contain only scaffold-owned files and land as their own PR (dkify principle 7).

*repo-contract · tier standard · **partial** · stage S2 · effort M · propagates `upgrade-if-pristine`*

- **Evidence:**
  - .dk/memory/principles.md:60-79 rule 7 (prose; TL-167)
  - .github/workflows/ci.yml:188-193 runs check/doctor/upgrade --check only on a fresh /tmp project, never on dkify's dogfood tree; the scaffold CI template runs neither
- **Target:** principles rule 7 as a check
- **Change:** (a) dkify ci.yml: new step on shard 1 'Dogfood tree is in sync': `dkify check && dkify upgrade --check` against the repo itself. (b) New `dkify upgrade --check-pr-scope --base <sha>`: if the diff touches .dk/manifest.json, every other changed path must be a manifest entry (scaffold-only PR). (c) Scaffold CI template runs both on pull_request.
- **Negative test:** Fixture repo: commit changing .dk/manifest.json plus src/app.py -> `--check-pr-scope` exits 1 naming src/app.py; manifest-only diff -> 0.

### BL-REPO-21 — Put .dk/memory under the freshness gate (Alchemy exempts it today, alch-C-05).

*repo-contract · tier standard · **missing** · stage S8 · effort L · propagates `tool`*

- **Evidence:**
  - no freshness gate in dkify at all; stale memory went uncaught: AGENTS.md:11-14 (TL-158), decisions.md:428 Next ID, lessons.md 504 lines
- **Target:** dk-alchemy/.github/scripts/check-freshness.py (1303 lines; git-date based; exit 2 on shallow clone) — port the core, drop Alchemy-specific rules
- **Change:** `dkify memory freshness` (src/dkify/memory/freshness.py): dates files by `git log -1 --format=%cI -- <path>`; fails when (a) a stage-status.md with 'Pipeline state: in-progress' or .dk/conductor-status.md is older than 14 days, (b) a work-order item is 'open' and older than 30 days without a status line, (c) AGENTS.md's hand-written header predates a manifest dkify_version bump by more than one release. Covers .dk/memory/** (no exemption). Exit 2 when `git rev-parse --is-shallow-repository` is true. Ship as tag FRESH (command leg) in templates/scaffold/tags.yaml (available, inactive) and active in dkify.
- **Negative test:** Fixture repo with stage-status 'in-progress' committed with GIT_COMMITTER_DATE 30 days back -> exit 1 naming it; same check in a `--depth 1` clone -> exit 2.
- **Depends on:** BL-CI-G-16, S5

### BL-REPO-22 — .dk/** except .dk/*.sqlite, raw run logs, .venv

*repo-contract · tier standard · **met** · stage — · effort — · propagates `upgrade`*

- **Evidence:**
  - .gitignore:30-36,45 excludes .dk/telemetry/, .dk/runs/, .dk/dkify.sqlite(+wal/shm), .dk/.venv/ (TL-139)
- **Target:** —
- **Change:** None.
- **Negative test:** —

## Hook contract

### BL-HOOK-01 — An edit under .dk/specs/<feature>/ needs that feature's plan.md; pre-plan artifacts (spec.md, clarify output, plan.md) are exempt.

*hook-contract · tier minimum · **partial** · stage S1 + S10 · effort M · propagates `upgrade`*

- **Evidence:**
  - .claude/hooks/plan-before-edit.sh:72,116 `exit 1` (source src/dkify/agents/claude.py:130,174) — non-blocking in Claude Code (TL-042)
  - .claude/hooks/plan-before-edit.sh:75-108 code paths pass if any plan exists anywhere; header :25-27 admits it (TL-081)
  - tests/test_plan_hook.py:41,60,83,94 pin returncode 1
- **Target:** dkify's own feature-scoped hook (best-in-class, TL-041) with exit 2
- **Change:** S1 (part A): in PLAN_BEFORE_EDIT_HOOK replace both `exit 1` with `exit 2`; keep stderr messages (they are what Claude sees). S10 (part B): scope code paths: derive the active feature from the branch (`git rev-parse --abbrev-ref HEAD` matching `(feature/)?(\d{3}-[a-z0-9-]+)`) and require .dk/specs/<that>/plan.md; with no feature branch, require a .dk/plans/*.md or .dk/bugs/*/report.md that is new or changed on this branch (`git diff --name-only $(git merge-base HEAD origin/HEAD)` plus untracked). Remove the todo.md / *.plan.md / .claude/plans fallbacks (:94-106).
- **Negative test:** A: edit .dk/specs/014-example/tasks.md with no plan -> rc 2, stderr names 014-example (tests/test_plan_hook.py updated). B: repo whose 001 has a plan, branch feature/014-x, edit src/foo.py -> rc 2; add .dk/specs/014-x/plan.md -> rc 0.

### BL-HOOK-02 — Warn when a write lands outside the session's project; a hook cannot judge whether that is instrumental or a new mandate.

*hook-contract · tier standard · **partial** · stage S1 · effort S · propagates `upgrade`*

- **Evidence:**
  - .claude/hooks/cross-repo-edit.sh:30-41 writes the warning to stderr and exits 0; under Claude Code's contract exit-0 stderr is not fed to the model, so the warning reaches only the transcript
  - .claude/hooks/cross-repo-edit.sh:18 exits 0 silently when dkify is absent
- **Target:** hook-contract.yaml intent 'warn'
- **Change:** Deliver the warning on a channel the model reads without blocking: print PreToolUse JSON on stdout with hookSpecificOutput.additionalContext (if the pinned Claude Code version supports it for PreToolUse) — first task of S1 is to confirm the field against the current hooks documentation and record the answer in decisions.md; fallback: permissionDecision 'ask' with permissionDecisionReason in interactive sessions only. Absent dkify: one stderr line, still exit 0 (warn intent).
- **Negative test:** Payload with file_path outside the project and a stub `dkify namespace owns` returning 1 -> rc 0 and stdout parses as JSON containing 'CROSS-REPO WRITE' (tests/test_session_hooks.py).

### BL-HOOK-03 — Run `dkify tag check --changed --severity error`; on failure tell the agent to fix the violation or change the tag, never to switch it off.

*hook-contract · tier minimum · **partial** · stage S1 · effort S · propagates `upgrade`*

- **Evidence:**
  - .claude/hooks/tag-check.sh:32 `exit 1` (source claude.py:209): stderr not fed back, nothing blocks (TL-047, TL-067)
  - .claude/hooks/tag-check.sh:21 `command -v dkify ... || exit 0` (TL-043)
- **Target:** hook-contract.yaml fix: exit 2; 'dkify not installed' exit 2
- **Change:** TAG_CHECK_HOOK: failure -> `exit 2`. dkify absent -> print 'dkify not installed: tag checks did not run here; CI will run them' and exit 2 once per session (marker file ${TMPDIR:-/tmp}/dk-tagcheck-<session_id>, session_id read from the payload), exit 0 on later edits in that session.
- **Negative test:** Scaffolded tmp project with NOLOG active, write src/leak.py containing `logger.info('k=%s', api_key)` -> hook rc 2 and stderr contains '[NOLOG]'; PATH without dkify -> rc 2 with 'dkify not installed' on the first call, rc 0 on the second call with the same session_id (new tests/test_tag_check_hook.py).

### BL-HOOK-04 — Name the session for its mandate (<org>/[<program>/]<project>/<focus>); append spawn to ~/.dk/sessions.jsonl; brief cross-repo status.

*hook-contract · tier standard · **met** · stage — · effort — · propagates `upgrade`*

- **Evidence:**
  - .claude/hooks/session-name.sh:1-53 (lineage append + derived name); .claude/settings.json:29-42; mesh brief conditional (claude.py:17-55)
- **Target:** dkify (identical in DK-OS; Alchemy lacks session-name until it upgrades)
- **Change:** None.
- **Negative test:** Existing tests/test_session_hooks.py.

### BL-HOOK-05 — The harness, not the agent, records session close (P7). Alchemy defines no SessionEnd hook today (alch-B-06).

*hook-contract · tier standard · **met** · stage — · effort — · propagates `upgrade`*

- **Evidence:**
  - .claude/hooks/session-end.sh:1-25; .claude/settings.json:44-54 (best-in-class, TL-074); caveat: `dkify namespace session-end` is a public command (TL-073)
- **Target:** dkify
- **Change:** None in dkify. Alchemy gains it by upgrading from 2.5.1 (cross-repo).
- **Negative test:** Existing tests/test_session_hooks.py:271-285.

### BL-HOOK-06 — sed -i / shell writes bypass Edit|Write matchers -> CI tag check over the whole tree

*hook-contract · tier standard · **partial** · stage S2 · effort S · propagates `upgrade-if-pristine`*

- **Evidence:**
  - .github/workflows/ci.yml:104-106 whole-tree `dkify tag check --severity error` on this repo (the twin exists for dkify)
  - templates/scaffold/github-ci.yml:53-67 twin is a no-op without dkify, so every scaffolded repo lacks it (TL-058)
- **Target:** dk-alchemy/.github/workflows/principle-tags.yaml (whole tree, pinned image, planted violation)
- **Change:** Delivered by S2 (DK-U-02): the template's tag step installs the pinned dkify and fails closed.
- **Negative test:** dkify ci.yml scaffold job: write a NOLOG violation into the scaffolded project with `sed -i`/printf (no hook), then run the rendered tag step -> must exit non-zero.
- **Depends on:** DK-U-02

### BL-HOOK-07 — Codex and Goose have no hooks -> same CI gates apply to every PR regardless of author

*hook-contract · tier standard · **partial** · stage S2 · effort S · propagates `upgrade-if-pristine`*

- **Evidence:**
  - AGENTS.md:178 'codex, goose cannot enforce it' (honest); src/dkify/agents/runtime.py:93 hooks=False for them
  - their only twin is the scaffold CI template, which is a no-op (templates/scaffold/github-ci.yml:55-65)
- **Target:** same CI gates for every author
- **Change:** Delivered by S2 (tag gate) and S6 (attribution check runs on every PR commit regardless of author).
- **Negative test:** Covered by BL-HOOK-06 and BL-WORK-19 negative tests.
- **Depends on:** DK-U-02, BL-WORK-19

### BL-HOOK-08 — hooks exit 0 when dkify is missing -> CI runs dkify from a pinned image

*hook-contract · tier standard · **partial** · stage S2 · effort S · propagates `upgrade-if-pristine`*

- **Evidence:**
  - hooks exit 0 without dkify (tag-check.sh:21, cross-repo-edit.sh:18, session-*.sh:18/22)
  - templates/scaffold/github-ci.yml:55-57 never installs dkify, so the CI backstop is absent too
- **Target:** dk-alchemy/.github/workflows/principle-tags.yaml:49-63 (docker pull ghcr.io/data-kinetic/dkify:<pin>, install wheel)
- **Change:** Delivered by S2 (DK-U-02).
- **Negative test:** Rendered template with the install step deleted -> the tag step exits 1 'dkify not installed' (no exit 0 path remains).
- **Depends on:** DK-U-02

### BL-HOOK-09 — Hooks are plain bash, read the JSON payload from stdin, and never discard it (the old hook `cat > /dev/null`-ed the path it needed).

*hook-contract · tier standard · **partial** · stage S1 · effort S · propagates `upgrade`*

- **Evidence:**
  - plan-before-edit.sh:30, cross-repo-edit.sh:17, session-name.sh:21, session-end.sh:17 read `payload=$(cat)`
  - .claude/hooks/tag-check.sh:1-34 never reads stdin, so it cannot scope to the edited file or know the session
- **Target:** hook-contract conventions
- **Change:** TAG_CHECK_HOOK reads the payload; passes tool_input.file_path to a new `dkify tag check --path <file>` option (src/dkify/tags_cli.py) in addition to --changed, so an untracked or ignored in-scope file is still checked; uses session_id for the once-per-session notice (BL-HOOK-03).
- **Negative test:** Payload naming an untracked src/leak.py with a NOLOG violation -> rc 2; unit test asserts the hook body contains 'payload=$(cat)'.

### BL-HOOK-10 — Each hook's header states what it cannot catch.

*hook-contract · tier standard · **partial** · stage S1 · effort S · propagates `upgrade`*

- **Evidence:**
  - plan-before-edit.sh:25-27 'HONEST LIMIT' (good)
  - tag-check.sh:13-15 says it 'blocks on an error-severity tag failure' — false for a PostToolUse hook (TL-047)
  - cross-repo-edit.sh:13 says plan-before-edit 'DOES block' (false until S1)
- **Target:** dkify hook headers (best-in-class, TL-041)
- **Change:** Every hook header gets a 'CANNOT CATCH:' line. tag-check: 'Runs after the write (PostToolUse); exit 2 feeds the failure to Claude but cannot undo the edit; misses sed -i, Codex/Goose sessions and machines without dkify — CI is the gate of record.'
- **Negative test:** tests/test_hook_headers.py: each body in CLAUDE_HOOK_SCRIPTS contains 'CANNOT CATCH:' and tag-check's header does not contain 'blocks on'; removing the line fails.

### BL-HOOK-11 — Tests assert the blocking exit code (today tests pin 1 — change to 2).

*hook-contract · tier standard · **partial** · stage S1 · effort S · propagates `dkify-only`*

- **Evidence:**
  - tests/test_plan_hook.py:41,60,83,94 assert returncode 1 (TL-042)
  - tests/test_tags.py:377-389 checks tag-check.sh text only, not its exit code
- **Target:** hook-contract conventions
- **Change:** Update test_plan_hook.py to 2; add tests/test_tag_check_hook.py (BL-HOOK-03); add a dkify ci.yml scaffold-job step that runs the RENDERED hooks of the scaffolded project with planted payloads, so the shipped copy is proven, not only the repo copy.
- **Negative test:** Mutate PLAN_BEFORE_EDIT_HOOK back to `exit 1` -> tests fail and the scaffold-job step fails with '::error::plan-before-edit did not block (rc 1)'.

## CI gate contract

### BL-CI-G-01 — A pull_request trigger is never restricted by base branch.

*ci-gate-contract · tier minimum · **met** · stage S4 · effort S · propagates `tool`*

- **Evidence:**
  - .github/workflows/ci.yml:41-44, build-runner.yaml:5-10, templates/scaffold/github-ci.yml:25-28: pull_request with no branches filter
  - not enforced by any check
- **Target:** dk-alchemy/.github/scripts/check-pr-trigger-policy.py (73 lines) + .github/workflows/ci-trigger-policy.yaml
- **Change:** Port as rule R1 of `dkify ci lint` (DK-U-13): a pull_request trigger with branches/branches-ignore fails.
- **Negative test:** `dkify ci lint --selftest` plants a workflow with `pull_request: {branches: [main]}` -> exit 1 naming file:line.
- **Depends on:** DK-U-13

### BL-CI-G-02 — Workflows that provide a required check carry no `paths:` filter; never rename them (add jobs instead).

*ci-gate-contract · tier minimum · **met** · stage S4 · effort S · propagates `tool`*

- **Evidence:**
  - no `paths:` filter on ci.yml, build-runner.yaml or the template
- **Target:** Alchemy rule (alch-A-05, D-21)
- **Change:** Commit .github/required-checks.txt (one check name per line). `dkify ci lint` R2: a workflow providing a listed check may not carry paths/paths-ignore on pull_request, and every listed name must be produced by some job.
- **Negative test:** Selftest: add `paths: [src/**]` to a workflow providing a required check -> exit 1; rename the job -> exit 1 'required check <name> produced by no job'.
- **Depends on:** DK-U-13

### BL-CI-G-03 — group: ${{ github.workflow }}-${{ github.ref }}; cancel-in-progress only for pull_request. Never cancel main/schedule — a cancelled main run reads as verified.

*ci-gate-contract · tier minimum · **missing** · stage S4 · effort S · propagates `upgrade-if-pristine`*

- **Evidence:**
  - .github/workflows/ci.yml:49-51 group ci-${{ github.ref }}, cancel-in-progress: true on push:main too (TL-140, ci-dkify-04)
  - .github/workflows/jev-live.yml:19-21 cancels push:main runs
  - templates/scaffold/github-ci.yml: no concurrency block
- **Target:** dk-alchemy/.github/workflows/principle-tags.yaml:27-32
- **Change:** ci.yml and template: `group: ${{ github.workflow }}-${{ github.ref }}` and `cancel-in-progress: ${{ github.event_name == 'pull_request' }}`; jev-live: cancel-in-progress: false. `dkify ci lint` R3: cancel-in-progress must be false or exactly the pull_request expression.
- **Negative test:** Selftest workflow with `cancel-in-progress: true` and a push trigger -> exit 1.
- **Depends on:** DK-U-13

### BL-CI-G-04 — timeout-minutes on every job

*ci-gate-contract · tier minimum · **missing** · stage S4 · effort S · propagates `upgrade-if-pristine`*

- **Evidence:**
  - 1 of 12 jobs has timeout-minutes (jev-live.yml:27); ci.yml test/goose-render/scaffold/runtime/schemas/hygiene, build-runner build/wheel/publish, release package/pilot have none (TL-155)
  - template jobs test/project have none
- **Target:** Alchemy (every job carries timeout-minutes)
- **Change:** Add timeout-minutes: test 20, goose-render 15, scaffold 20, runtime 20, schemas 10, hygiene 5, build 30, wheel 30, publish 15, package 15, pilot 10; template test 30, project 30 (stack.py _project_job). `dkify ci lint` R4.
- **Negative test:** Selftest job without timeout-minutes -> exit 1 naming the job.
- **Depends on:** DK-U-13

### BL-CI-G-05 — top-level permissions: contents: read; widen per job

*ci-gate-contract · tier minimum · **partial** · stage S2 · effort S · propagates `upgrade-if-pristine`*

- **Evidence:**
  - dkify workflows set top-level `permissions: contents: read` (ci.yml:46-47, release.yml:6, build-runner.yaml:12, jev-live.yml:16)
  - templates/scaffold/github-ci.yml has no permissions block; src/dkify/scaffold/stack.py _project_job adds none
- **Target:** Alchemy/DK-OS top-level contents: read
- **Change:** Template: top-level `permissions: {contents: read, packages: read}` (packages for the pinned image). `dkify ci lint` R5: top-level permissions present and no `write` outside job level.
- **Negative test:** Selftest workflow without top-level permissions -> exit 1.

### BL-CI-G-06 — Third-party actions pinned by full SHA + version comment; grouped Dependabot

*ci-gate-contract · tier minimum · **missing** · stage S4 · effort M · propagates `upgrade-if-pristine`*

- **Evidence:**
  - 4 of 30 action uses are SHA-pinned (build-runner.yaml:37,42,55,130; trivy pinned to a 'master' SHA) (TL-155, ci-dkify-05)
  - no .github/dependabot.yml
  - template and render_ci use tags: github-ci.yml:34,36; src/dkify/scaffold/stack.py:321,326,343
- **Target:** DK-OS-v3/.github/dependabot.yml (github-actions, weekly, grouped) + Alchemy pin style `@<40-hex>  # vX.Y.Z`
- **Change:** Pin all 26 unpinned uses in dkify's workflows to full SHA + version comment; move trivy to a release SHA. Add .github/dependabot.yml (github-actions + uv/pip, weekly, grouped). Template pins: keep them literally in templates/scaffold/github-ci.yml and stack.py, and add `dkify ci lint --pins-match .github/workflows` in dkify CI so every template pin equals the pin dependabot maintains in dkify's own workflows (one place per version). Seed .github/dependabot.yml (actions group) into scaffolded projects. `dkify ci lint` R6: `uses:` must match `@[0-9a-f]{40}\s+#\s*v`.
- **Negative test:** Selftest with `actions/checkout@v4` -> exit 1; drift test: template pin differs from dkify's workflow pin -> exit 1 naming both.
- **Depends on:** DK-U-13

### BL-CI-G-07 — Org tooling consumed as a pinned image digest, never a moving tag

*ci-gate-contract · tier standard · **partial** · stage S2 · effort M · propagates `upgrade-if-pristine`*

- **Evidence:**
  - .github/workflows/build-runner.yaml:1-4,119-141 publishes ghcr.io/data-kinetic/dkify:<main sha> (no moving tags)
  - templates/scaffold/github-ci.yml:55 consumes nothing; Alchemy consumes pin 4dc5757 (17 days stale, TL-093)
- **Target:** dk-alchemy/.github/workflows/principle-tags.yaml:49-63
- **Change:** Delivered by S2 (DK-U-02, DK-U-18): render_ci injects the pin from the wheel's build stamp (dkify/_build.json, written by scripts/stamp-build.py). Follow-up in the same stage: build-runner publish writes the image digest to a release asset, and render pins `:<sha>@sha256:<digest>` when known.
- **Negative test:** Rendered ci.yml with DKIFY_PIN 'UNSET' (editable install) -> step exits 1 '::error::dkify pin unset'; a pin that does not exist -> docker pull fails -> exit 1 (no fallback).
- **Depends on:** DK-U-02

### BL-CI-G-08 — Bot PRs opened with a GitHub App token (GITHUB_TOKEN PRs trigger no checks)

*ci-gate-contract · tier standard · **n-a** · stage — · effort — · propagates `n/a`*

- **Evidence:**
  - dkify has no workflow that opens PRs (no version or label bot)
- **Target:** dk-alchemy/.github/workflows/assign-version.yaml (App token)
- **Change:** None now. Becomes required if S12 adopts a version bot: create the GitHub App secret and use actions/create-github-app-token (SHA-pinned).
- **Negative test:** —

### BL-CI-G-09 — `|| true` on a gating command (Alchemy lint: yamllint || true, then grep 'error')

*ci-gate-contract · tier minimum · **met** · stage S4 · effort S · propagates `tool`*

- **Evidence:**
  - no `|| true` on a gating command in dkify's workflows or the template (grep)
- **Target:** —
- **Change:** `dkify ci lint` R7: `|| true` / `|| :` in a run block of a pull_request job fails unless the line carries `# dk:allow LOUD <reason>`.
- **Negative test:** Selftest step `yamllint . || true` -> exit 1.
- **Depends on:** DK-U-13

### BL-CI-G-10 — continue-on-error / soft_fail on a required leg

*ci-gate-contract · tier minimum · **met** · stage S4 · effort S · propagates `tool`*

- **Evidence:**
  - .github/workflows/ci.yml:113 continue-on-error only on the duration upload (main-only, non-gating)
- **Target:** —
- **Change:** `dkify ci lint` R8: continue-on-error allowed only on steps whose `if:` excludes pull_request or that carry `# dk:allow LOUD <reason>`.
- **Negative test:** Selftest PR step with continue-on-error: true -> exit 1.
- **Depends on:** DK-U-13

### BL-CI-G-11 — exit 0 when the checking tool is missing (dkify scaffold ci.yml template — ships to every repo)

*ci-gate-contract · tier minimum · **missing** · stage S2 · effort S · propagates `upgrade-if-pristine`*

- **Evidence:**
  - templates/scaffold/github-ci.yml:55-57 'dkify unavailable; tag checks not installed' then exit 0 — ships to every scaffolded repo (TL-058, ci-dkify-01)
- **Target:** dk-alchemy/.github/workflows/principle-tags.yaml
- **Change:** Delivered by S2 (DK-U-02). `dkify ci lint` R9 flags `command -v <tool> ... || exit 0` and `exit 0` following 'unavailable|not installed|skipp' in a run block.
- **Negative test:** Functional: run the rendered tag step with dkify absent -> exit 1. Lint: the old template text as selftest input -> exit 1.
- **Depends on:** DK-U-02

### BL-CI-G-12 — treating 'zero suites/checks ran' as success (DK-OS make test: 'all 0 suites passed')

*ci-gate-contract · tier minimum · **missing** · stage S2 · effort S · propagates `upgrade`*

- **Evidence:**
  - templates/scaffold/github-ci.yml:63-65 maps `dkify tag check` exit 2 (zero checks ran; src/dkify/tags_cli.py:61-62,75-76) to success
  - templates/scaffold-make/suites.mk:40-58 prints 'all 0 suites passed' and exits 0 when DK_SUITES is empty (DK-OS gap #3)
- **Target:** DK-OS gates.yaml min_tests: 1 idea, applied to suites
- **Change:** Delivered by S2 (DK-U-02, DK-U-03).
- **Negative test:** Fresh scaffold with no suites: `make test` -> exit 1 '0 suites registered'; with DK_ALLOW_NO_SUITES='<reason>' -> exit 0 plus '::warning::'. Template tag step with no active tags -> exit 1 '::error::zero tag checks ran'.
- **Depends on:** DK-U-02, DK-U-03

### BL-CI-G-13 — test-guarded checks `[ ! -f <test> ] || …` that pass when the test is deleted

*ci-gate-contract · tier minimum · **partial** · stage S5 · effort S · propagates `tool`*

- **Evidence:**
  - dkify's own .dk/tags.yaml has no test-guarded legs
  - the loader (src/dkify/tags/model.py) accepts `[ ! -f <test> ] || <cmd>` command legs; DK-OS has 15 of 21 tags in that shape (TL-031)
- **Target:** Alchemy tags (file_exists legs)
- **Change:** Delivered by S5 (DK-U-14).
- **Negative test:** Fixture tag `run: "[ ! -f tests/x.test.ts ] || pnpm vitest tests/x.test.ts"` with no file_exists leg -> load error naming tag and leg; after `dkify tag migrate --guards`, deleting tests/x.test.ts makes `dkify tag check` fail.
- **Depends on:** DK-U-14

### BL-CI-G-14 — skip-green on a missing secret on automatic triggers ([LOUD], alch-D-06)

*ci-gate-contract · tier minimum · **missing** · stage S4 · effort S · propagates `dkify-only`*

- **Evidence:**
  - .github/workflows/jev-live.yml:31-34 on push:main without OPENROUTER_API_KEY emits ::notice and passes (ci-dkify-06)
- **Target:** [LOUD] rule (alch-D-06)
- **Change:** jev-live.yml: on push and workflow_dispatch, a missing key is `::error::OPENROUTER_API_KEY secret missing; live Jev tests did not run` and exit 1. If the owner does not want the secret, delete the push trigger instead. `dkify ci lint` R10 flags notice-and-pass on missing secrets under push/schedule.
- **Negative test:** Selftest workflow with `if: env.KEY == ''` echo-notice step under push -> exit 1.
- **Depends on:** DK-U-13

### BL-CI-G-15 — Unrecognized or mixed paths fail the path classifier (.github/path-classifier.yaml)

*ci-gate-contract · tier minimum · **n-a** · stage — · effort — · propagates `n/a`*

- **Evidence:**
  - dkify has no .github/path-classifier.yaml; it ships one artifact (CLI wheel + runner image), so there are no path classes to route
- **Target:** dk-alchemy/.github/path-classifier.yaml (for repos that need routing)
- **Change:** None.
- **Negative test:** —

### BL-CI-G-16 — Shallow clone fails freshness rather than guessing (exit 2)

*ci-gate-contract · tier minimum · **missing** · stage S8 · effort S · propagates `tool`*

- **Evidence:**
  - no freshness gate exists (see BL-REPO-21); checkout is shallow by default (ci.yml:71-73)
- **Target:** dk-alchemy/.github/scripts/check-freshness.py shallow-clone refusal (exit 2)
- **Change:** `dkify memory freshness` exits 2 when `git rev-parse --is-shallow-repository` prints true; the CI job that runs it uses `fetch-depth: 0`.
- **Negative test:** CI step running freshness in a `fetch-depth: 1` checkout must exit 2 (asserted), and the real job uses fetch-depth 0.
- **Depends on:** BL-REPO-21

### BL-CI-G-17 — Every tag declares enforce[] (grep must:absent | command must_exit:0 | file_exists | manual); none -> refused at load

*ci-gate-contract · tier minimum · **met** · stage — · effort — · propagates `tool`*

- **Evidence:**
  - src/dkify/tags/model.py:280-287 refuses a tag with no enforce[] (TL-022)
- **Target:** —
- **Change:** None.
- **Negative test:** Existing tests/test_tags.py.

### BL-CI-G-18 — manual legs report SKIP, never PASS

*ci-gate-contract · tier minimum · **met** · stage — · effort — · propagates `tool`*

- **Evidence:**
  - src/dkify/tags/check.py:67-71 manual -> status 'skip'; model.py:23,56-61
- **Target:** —
- **Change:** None.
- **Negative test:** Existing tests/test_tags.py.

### BL-CI-G-19 — Activate a tag only in the commit that makes its check pass (alch-D-12)

*ci-gate-contract · tier minimum · **partial** · stage S5 · effort S · propagates `tool`*

- **Evidence:**
  - dkify CI runs the whole-tree tag check on every PR (ci.yml:104-106), so a failing activation is red in the same PR
  - scaffolded repos have no real CI tag job until S2; activation is a hand edit of tags.yaml
- **Target:** alch-D-12
- **Change:** New `dkify tag activate <ID>`: runs that tag's checks first and flips `active: true` only when they pass; otherwise prints the failures and leaves tags.yaml unchanged.
- **Negative test:** `dkify tag activate TYPED` on a tree where mypy --strict fails -> exit 1 and tags.yaml byte-identical.
- **Depends on:** DK-U-02

### BL-CI-G-20 — Budgets say how they are enforced — hard (refused at spend time) or scored (measured after); SPEND says hard but only warns today

*ci-gate-contract · tier minimum · **missing** · stage S5 · effort S · propagates `tool`*

- **Evidence:**
  - .dk/tags.yaml:83-91 SPEND `enforcement: hard`, `on_exceed: halt`
  - src/dkify/tags/budgets.py:12-15 'SPEND WARN'; src/dkify/runtime/invoke.py:280 'Usage warning, not a hard stop' (TL-032)
- **Target:** budgets.py's own honest table
- **Change:** S5: relabel SPEND `enforcement: scored`, `on_exceed: warn` in templates/scaffold/tags.yaml and dkify's tags.yaml; add HARD_BUDGETS = {'MDLFL', 'PARLL'} to budgets.py and have the loader reject `enforcement: hard` on any other budget with 'SPEND is declared hard; dkify enforces it as warn'; the generated tags.md renders what the code does. Later option (not in this plan): refuse to start a run once usd_per_day/usd_per_feature is spent (spend_so_far), then relabel 'hard (run boundary)'.
- **Negative test:** tags.yaml with SPEND hard -> `dkify tag check --lint` exits 1 with that message; generated tags.md shows SPEND 'warn'.
- **Depends on:** BL-REPO-08

### BL-CI-G-21 — CI tag job: dkify tag check --severity error on every PR and main push, from the pinned image

*ci-gate-contract · tier minimum · **partial** · stage S2 · effort S · propagates `upgrade-if-pristine`*

- **Evidence:**
  - dkify's own CI runs the tag check from source on PR and main (ci.yml:104-106) — right for the tool itself
  - template tag job is a no-op (github-ci.yml:53-67)
- **Target:** dk-alchemy/.github/workflows/principle-tags.yaml
- **Change:** Delivered by S2 (DK-U-02).
- **Negative test:** See BL-HOOK-06/08.
- **Depends on:** DK-U-02

### BL-CI-G-22 — Every gate ships a deliberately broken fixture and a self-test that must reject it (and accept a good one), reachable from a pull_request workflow.

*ci-gate-contract · tier standard · **partial** · stage S5 · effort M · propagates `tool`*

- **Evidence:**
  - planted failures exist for NOLOG, a cycle and an unregistered suite (ci.yml:174-186, 346-386; TL-030)
  - no negative fixture for the secret grep (ci.yml:498-514), schema drift (484-485) or hooks; no [GATENEG] tag or placement check
- **Target:** dk-alchemy/.dk/tags.yaml GATENEG block + .github/scripts/check-gateneg-placement.py (244 lines)
- **Change:** Port to `dkify ci gateneg` (src/dkify/ci/gateneg.py, sharing the workflow parser from `dkify ci lint`): (1) placement: every file or step marked `[GATENEG]` is reachable from a pull_request workflow, directly or through a script it runs (port Alchemy's reachability walk, keep SKIP_DIRS incl. .claude); (2) fixture: every marker names `fixture=<path>` that exists (closes TL-023's gap). Add GATENEG to templates/scaffold/tags.yaml (available) and activate it in dkify. Add negative steps: secret grep must fail on a planted AKIA-shaped string in a temp file; `python -m dkify.schemas --check` must fail after mutating one exported schema.
- **Negative test:** `dkify ci gateneg --selftest`: a [GATENEG] script referenced only from a push:main workflow -> exit 1; a marker without fixture= -> exit 1.
- **Depends on:** DK-U-13, S3

### BL-CI-G-23 — One file maps changed paths to classes (infra-direct-to-main, staging-first, gitops-two-approver, manual-promotion-only, npm-publish; mixed-requires-split emitted); fail closed; one labelled override.

*ci-gate-contract · tier advanced · **n-a** · stage — · effort — · propagates `n/a`*

- **Evidence:**
  - dkify has one deploy class (wheel + image); no infra/gitops paths
- **Target:** dk-alchemy/.github/path-classifier.yaml
- **Change:** None.
- **Negative test:** —

### BL-CI-G-24 — emissions: annotations `::error file=,line=,title=[TAG]::what — fix: how` + one-screen step summary on every PR workflow

*ci-gate-contract · tier minimum · **missing** · stage S3 · effort M · propagates `tool`*

- **Evidence:**
  - 0 of 4 workflows write $GITHUB_STEP_SUMMARY; no annotation carries file= (ci.yml:184,241,333,356,382,512,518,525) (ci-dkify-02)
  - `dkify tag check` output is a Rich table with file names but no line numbers (src/dkify/tags/check.py:84-97, tags_cli.py:78-97)
- **Target:** dk-alchemy/.github/workflows/consumer-coupling-check.yaml:152 (`::error file=,line=` + fix)
- **Change:** Delivered by S3 (DK-U-09).
- **Negative test:** Planted NOLOG violation at src/leak.py line 2 -> `dkify tag check --format github` prints `::error file=src/leak.py,line=2,title=[NOLOG]::` ... `— fix:`; a CI step asserts $GITHUB_STEP_SUMMARY is non-empty after every dkify gate step.
- **Depends on:** DK-U-09

### BL-CI-G-25 — PRs write '## Unreleased'; a bot assigns VERSION after merge via App PR. One place sets each version; CI passes no override (alch-D-11).

*ci-gate-contract · tier standard · **partial** · stage S12 · effort M · propagates `dkify-only`*

- **Evidence:**
  - version set in two places: pyproject.toml:7 and src/dkify/__init__.py:13 (both 3.0.0rc3)
  - .github/workflows/release.yml:18-30 refuses a tag that does not match pyproject (good)
  - no CHANGELOG.md / '## Unreleased' (docs/releases-*.md per minor)
- **Target:** dk-alchemy/.github/workflows/assign-version.yaml (post-merge App-token PR)
- **Change:** S12: __version__ = importlib.metadata.version('dkify') with a pyproject fallback for source checkouts; add CHANGELOG.md with '## Unreleased'; `dkify ci lint --pr` rule: a PR that changes pyproject's `version =` fails unless labelled `release`; PRs touching src/ or templates/ add a line under '## Unreleased' (warn for one release, then error). Keep release cutting human (rc cadence); porting the bot is optional and needs BL-CI-G-08.
- **Negative test:** PR diff changing `version =` without the release label -> exit 1; unit test asserts dkify.__version__ == importlib.metadata.version('dkify').
- **Depends on:** DK-U-13

### BL-CI-G-26 — flake rate by workflow

*ci-gate-contract · tier standard · **missing** · stage S12 · effort S · propagates `tool`*

- **Evidence:**
  - no run-data collection in dkify; the manifests list it under needs_run_data (live Actions data was unavailable)
- **Target:** new (no repo has it)
- **Change:** S12: `dkify ci stats` (src/dkify/ci/stats.py, gh api actions/runs, jobs, check-runs) computes re-run attempts that pass on the same head_sha, per workflow; scheduled workflow .github/workflows/ci-metrics.yml (weekly + dispatch, SHA-pinned, timeout 15) writes a step summary and a JSON artifact. A missing token fails the run (no skip-green).
- **Negative test:** `dkify ci stats --fixtures tests/fixtures/ci-runs/` returns the known value for metric 26; a fixture with the metric's edge case (re-run, cancelled run) is counted correctly.

### BL-CI-G-27 — runner minutes per PR

*ci-gate-contract · tier standard · **missing** · stage S12 · effort S · propagates `tool`*

- **Evidence:**
  - no run-data collection in dkify; the manifests list it under needs_run_data (live Actions data was unavailable)
- **Target:** new (no repo has it)
- **Change:** S12: `dkify ci stats` (src/dkify/ci/stats.py, gh api actions/runs, jobs, check-runs) computes sum of job durations per PR, per workflow; scheduled workflow .github/workflows/ci-metrics.yml (weekly + dispatch, SHA-pinned, timeout 15) writes a step summary and a JSON artifact. A missing token fails the run (no skip-green).
- **Negative test:** `dkify ci stats --fixtures tests/fixtures/ci-runs/` returns the known value for metric 27; a fixture with the metric's edge case (re-run, cancelled run) is counted correctly.

### BL-CI-G-28 — time to green per PR

*ci-gate-contract · tier standard · **missing** · stage S12 · effort S · propagates `tool`*

- **Evidence:**
  - no run-data collection in dkify; the manifests list it under needs_run_data (live Actions data was unavailable)
- **Target:** new (no repo has it)
- **Change:** S12: `dkify ci stats` (src/dkify/ci/stats.py, gh api actions/runs, jobs, check-runs) computes first push to first all-green check suite, per PR; scheduled workflow .github/workflows/ci-metrics.yml (weekly + dispatch, SHA-pinned, timeout 15) writes a step summary and a JSON artifact. A missing token fails the run (no skip-green).
- **Negative test:** `dkify ci stats --fixtures tests/fixtures/ci-runs/` returns the known value for metric 28; a fixture with the metric's edge case (re-run, cancelled run) is counted correctly.

### BL-CI-G-29 — checks ran vs required (catches #1144-class regressions)

*ci-gate-contract · tier standard · **missing** · stage S12 · effort M · propagates `tool`*

- **Evidence:**
  - no run-data collection in dkify; the manifests list it under needs_run_data (live Actions data was unavailable)
- **Target:** new (no repo has it)
- **Change:** S12: `dkify ci stats` (src/dkify/ci/stats.py, gh api actions/runs, jobs, check-runs) computes check runs present on each PR head vs .github/required-checks.txt / the exported ruleset; also usable as `--gate` on schedule; scheduled workflow .github/workflows/ci-metrics.yml (weekly + dispatch, SHA-pinned, timeout 15) writes a step summary and a JSON artifact. A missing token fails the run (no skip-green).
- **Negative test:** `dkify ci stats --fixtures tests/fixtures/ci-runs/` returns the known value for metric 29; a fixture PR missing a required check -> `--gate` exits 1 naming it.
- **Depends on:** BL-CI-G-02

### BL-CI-G-30 — annotation led to a fix without a human

*ci-gate-contract · tier standard · **missing** · stage S12 · effort M · propagates `tool`*

- **Evidence:**
  - no run-data collection in dkify; the manifests list it under needs_run_data (live Actions data was unavailable)
- **Target:** new (no repo has it)
- **Change:** S12: `dkify ci stats` (src/dkify/ci/stats.py, gh api actions/runs, jobs, check-runs) computes failures carrying a dkify ::error annotation followed by a bot-identity commit that turns the same check green; scheduled workflow .github/workflows/ci-metrics.yml (weekly + dispatch, SHA-pinned, timeout 15) writes a step summary and a JSON artifact. A missing token fails the run (no skip-green).
- **Negative test:** `dkify ci stats --fixtures tests/fixtures/ci-runs/` returns the known value for metric 30; a fixture with the metric's edge case (re-run, cancelled run) is counted correctly.
- **Depends on:** S3, BL-WORK-19

## Work contract

### BL-WORK-01 — 3+ steps -> plan file first; clear-root-cause bug fixes may skip (significant bugs get .dk/bugs/<date>/{report,fix}.md)

*work-contract · tier standard · **met** · stage — · effort — · propagates `n/a`*

- **Evidence:**
  - .dk/memory/principles.md:16-26 plan rule + bug carve-out; .dk/bugs/ has 13 dated report dirs
- **Target:** —
- **Change:** None (hook enforcement is BL-HOOK-01).
- **Negative test:** —

### BL-WORK-02 — implement/swarm refuse without a refinement certificate fingerprinting spec/plan/tasks (require_refinement)

*work-contract · tier standard · **met** · stage — · effort — · propagates `tool`*

- **Evidence:**
  - src/dkify/pipeline/refinement.py:19-29,115,320 require_refinement(); swarm.py:187-188 (TL-070: `graph adopt` is an explicit, recorded human adoption)
- **Target:** dkify (best-in-class P7)
- **Change:** None.
- **Negative test:** Existing refinement tests.

### BL-WORK-03 — each phase runs as its own process (dk-auto) so every boundary is a resumable checkpoint

*work-contract · tier standard · **met** · stage — · effort — · propagates `n/a`*

- **Evidence:**
  - templates/scaffold/pipelines/auto.yaml:8-10,25-49 one process per phase with ledger records (TL-077)
- **Target:** —
- **Change:** None.
- **Negative test:** —

### BL-WORK-04 — drive phases through the CLI, not an in-context skill call — a skill call has no process boundary

*work-contract · tier standard · **met** · stage — · effort — · propagates `n/a`*

- **Evidence:**
  - `dkify auto run` drives phases as processes (ci.yml:235-242 dry run); AGENTS.md:79-93
- **Target:** —
- **Change:** None.
- **Negative test:** —

### BL-WORK-05 — One stage = one PR. stage-status.md records each stage's PR URL and merge SHA and a non-empty Next action.

*work-contract · tier minimum · **partial** · stage S10 · effort M · propagates `tool`*

- **Evidence:**
  - templates/commands/dk-stage.md:15 (one stage = one PR) and :70 (Next action) are prose
  - merge proof is a lesson (lessons.md:369-372, TL-071), not code; closest code is fleet.py:146 `git cherry origin/main`
- **Target:** DK-OS-v3/.dk/specs/003-enable-dkify-enrollment/stage-status.md (PR URL + merge SHA per stage)
- **Change:** `dkify stage check --verify-merged` (same module as BL-REPO-12): for each ✅ stage, `git merge-base --is-ancestor <sha> origin/<default>` and `git cat-file -e origin/<default>:<one file the stage wrote>`; dk-stage.md 'close' mode runs it before marking ✅ (commands are generated).
- **Negative test:** Fixture ✅ stage whose SHA is not an ancestor of origin/main -> exit 1 naming the stage.
- **Depends on:** BL-REPO-12

### BL-WORK-06 — CODEOWNERS + ruleset required reviews

*work-contract · tier standard · **missing** · stage S11 · effort S · propagates `per-repo`*

- **Evidence:**
  - .github/ contains only workflows/ — no CODEOWNERS (dkify-A-01, TL-130)
- **Target:** new (none of the three repos has one; Alchemy needs it for .gitops/**)
- **Change:** Add .github/CODEOWNERS: `* @data-kinetic/dkify-maintainers` plus explicit owners for the paths that propagate (templates/, src/dkify/scaffold/, src/dkify/agents/claude.py) — team handle to be confirmed by the owner. Seed a CODEOWNERS stub via `dkify init --github-objects` (seeded, opt-in). Required reviews live in the ruleset (BL-WORK-09).
- **Negative test:** `dkify ci lint` R11: fail when CODEOWNERS is missing or a path under templates/ matches no owner line.
- **Depends on:** DK-U-13

### BL-WORK-07 — sub-issues + `Closes #n` in PR body

*work-contract · tier standard · **missing** · stage S11 · effort M · propagates `upgrade`*

- **Evidence:**
  - templates/commands/dk-taskstoissues.md:19-26,53,57-60 flat issues, 'Blocked by #XX' body text (dkify-A-03)
  - no Closes/Fixes keywords anywhere (dkify-A-04)
- **Target:** new
- **Change:** Rewrite dk-taskstoissues.md: one parent issue per feature (or stage), tasks attached as sub-issues via `gh api -X POST repos/{owner}/{repo}/issues/{parent}/sub_issues -F sub_issue_id=<id>`, mapping written to .dk/specs/<feature>/issues.json. dk-stage.md PR-body step adds one `Closes #<n>` line per task in the stage from issues.json.
- **Negative test:** Rendered dk-stage.md contains the Closes instruction (template test); `dkify stage check --pr-body <file>` exits 1 when issues.json maps tasks in the stage and the body lacks their Closes lines.
- **Depends on:** BL-REPO-12

### BL-WORK-08 — PR template with stage/spec/plan links

*work-contract · tier standard · **missing** · stage S11 · effort S · propagates `upgrade-if-pristine`*

- **Evidence:**
  - no .github/pull_request_template.md in dkify (TL-130)
- **Target:** new
- **Change:** Add .github/pull_request_template.md (dkify) and templates/scaffold/pull_request_template.md (seeded via --github-objects): Stage (link to stage-status.md), Spec/Plan/Tasks links, Closes lines, Verification commands run, 'scaffold-only PR?' box.
- **Negative test:** `dkify stage check --pr-body` fails when a PR from a feature branch has no `.dk/specs/` link.
- **Depends on:** BL-WORK-07

### BL-WORK-09 — versioned ruleset export (gh api) in repo

*work-contract · tier standard · **missing** · stage S11 · effort M · propagates `tool`*

- **Evidence:**
  - rulesets exist only in the GitHub UI; src/dkify/attribution_policy.py:45-49 'cannot see server-side hooks or rulesets'
- **Target:** new
- **Change:** `dkify github ruleset export` (gh api repos/{o}/{r}/rulesets and /rulesets/{id}) writes normalised JSON (ids and timestamps stripped) to .github/rulesets/*.json; scheduled .github/workflows/ruleset-drift.yml (weekly + dispatch) re-exports and fails on diff; App token with administration:read; a missing token fails. Commit dkify's current main ruleset.
- **Negative test:** Fixture export differing from the committed JSON -> `dkify github ruleset check` exits 1 printing the changed rule.
- **Depends on:** DK-U-13

### BL-WORK-10 — committed labels file + sync workflow

*work-contract · tier standard · **missing** · stage S11 · effort S · propagates `upgrade`*

- **Evidence:**
  - .dk/memory/issue-label-system.md:15-17 'convention, not enforced' (dkify-A-05)
- **Target:** new
- **Change:** Generate .github/labels.yml from the issue-label-system taxonomy (type/, priority/, status/, risk/, dk-task, phase-*); add .github/workflows/labels-sync.yml (push to main touching labels.yml + weekly; `gh label create --force`, GITHUB_TOKEN issues:write). `dkify ci lint` R12: every label a template command creates exists in labels.yml.
- **Negative test:** Template command referencing a label absent from labels.yml -> lint exits 1.
- **Depends on:** DK-U-13

### BL-WORK-11 — waves come from the dependency graph (dk-graph), never from [P] markers; conflicts abort, not auto-resolve

*work-contract · tier standard · **met** · stage — · effort — · propagates `tool`*

- **Evidence:**
  - ci.yml:304-339 conflicts-with inferred from shared writes; ci.yml:346-361 planted cycle fails (TL-084, TL-171)
- **Target:** dkify
- **Change:** None.
- **Negative test:** Existing CI steps.

### BL-WORK-12 — one agent per git worktree; one session per tree, named <org>/[<program>/]<project>/<focus>

*work-contract · tier standard · **met** · stage — · effort — · propagates `tool`*

- **Evidence:**
  - AGENTS.md:180-222 session grammar; `dkify doctor` DK051-DK053 (TL-086)
- **Target:** dkify
- **Change:** None.
- **Negative test:** —

### BL-WORK-13 — one throwaway test DB per worktree (PR #28)

*work-contract · tier standard · **n-a** · stage — · effort — · propagates `n/a`*

- **Evidence:**
  - dkify has no database; tests build state under tmp_path (ci.yml:71-72)
- **Target:** DK-OS-v3/scripts/test-db.sh (for repos with a DB)
- **Change:** None.
- **Negative test:** —

### BL-WORK-14 — hard caps, e.g. 4 workers / 4 worktrees (PARLL)

*work-contract · tier standard · **met** · stage — · effort — · propagates `tool`*

- **Evidence:**
  - .dk/tags.yaml:104-110 PARLL 4/4; src/dkify/pipeline/swarm.py:191-199 reads it (TL-089)
- **Target:** dkify
- **Change:** None.
- **Negative test:** —

### BL-WORK-15 — sub-agents cannot push; publishing is a human (or App) step — today a regex denylist in dkd only; enforce with branch protection instead

*work-contract · tier standard · **partial** · stage S11 · effort S · propagates `tool`*

- **Evidence:**
  - only dkd's tool loop has a regex push denylist (glossary: distributor); Claude/Codex/Goose sessions can push (TL-091, contradicted as stated)
  - no versioned ruleset
- **Target:** branch protection via ruleset (BL-WORK-09)
- **Change:** Restate in principles.md and the generated AGENTS block: 'The distributor's sub-agents are denied push; for every other session, branch protection (required PR + required checks, no bypass actors) is the control.' `dkify github ruleset check` asserts the exported main ruleset has pull_request, required_status_checks and non_fast_forward rules and an empty bypass list.
- **Negative test:** Ruleset fixture without the pull_request rule -> exit 1.
- **Depends on:** BL-WORK-09

### BL-WORK-16 — Tasks carry [model:<lane>] / [fallback:<lane>]; lanes (impl-premium, impl-mid, docs-cheap) map to each CLI's model id. Budgets SPEND, MDLFL, PARLL, CTXBG.

*work-contract · tier standard · **met** · stage S7 · effort S · propagates `dkify-only`*

- **Evidence:**
  - .dk/models.yaml:17-84 lanes premium/mid/docs/fast/judge; templates/commands/dk-allocate.md:57 reads pre-3.0 names as lanes (TL-087)
  - the manifest's wording (impl-premium, impl-mid, docs-cheap) is what drifted, not dkify
- **Target:** dkify lanes (canonical per glossary)
- **Change:** No code change. The GLOSS tag (BL-REPO-01) also forbids impl-premium/docs-cheap outside alias-mapping code (allow in lane_migrate.py, model_choice.py, escalation.py, dk-allocate.md:57).
- **Negative test:** Plant 'impl-premium' in docs/README.md -> GLOSS fails.
- **Depends on:** BL-REPO-01

### BL-WORK-17 — supervisor runs brief -> merged PR and escalates on exactly four triggers (destructive, unresolvable ambiguity, …)

*work-contract · tier advanced · **partial** · stage S13 · effort S · propagates `upgrade`*

- **Evidence:**
  - templates/commands/dk-conductor.md:16-30,74-75 supervisor that does not build, fixed hierarchy (TL-174)
  - no explicit escalation-trigger contract
- **Target:** dk-alchemy/.claude/skills/dk.supervisor/SKILL.md:79-97 (four triggers: destructive | ambiguity | gate-failure | scope)
- **Change:** Port the four-trigger escalation section into templates/commands/dk-conductor.md (generated), with the ESC record shape from SKILL.md:65.
- **Negative test:** Template test: rendered dk-conductor contains exactly the four trigger names; adding a fifth or dropping one fails.

### BL-WORK-18 — critic subagents end with a machine-parseable VERDICT line; irreversible items need an ADR + two-critic quorum

*work-contract · tier advanced · **partial** · stage S13 · effort M · propagates `upgrade`*

- **Evidence:**
  - dkd reviewer must be a different model family (glossary: distributor); no machine-parseable VERDICT line or two-critic quorum in dkify commands
- **Target:** dk-alchemy/.claude/skills/dk.supervisor/SKILL.md:73 and dk.drive/SKILL.md:67 (`^VERDICT: (pass|revise|escalate)(: .+)?$`, last match wins)
- **Change:** Add the VERDICT contract to dk-conductor/dk-analyze critic prompts and parse it in src/dkify (last match wins; absent = escalate). Two-critic quorum for items tagged irreversible, recorded as an ADR in decisions.md.
- **Negative test:** Parser unit test: transcript with no VERDICT line -> 'escalate'; two lines -> last wins.
- **Depends on:** BL-WORK-17

### BL-WORK-19 — attribution: one bot author + fixed trailer; per-model Co-Authored-By banned; enforced by commit-msg hook + CI check

*work-contract · tier minimum · **partial** · stage S6 · effort M · propagates `upgrade`*

- **Evidence:**
  - engine commits use the resolver and a Run-Id trailer (src/dkify/pipeline/implement.py:317-324,1421; attribution.py:3-6)
  - agent-CLI commits rely on prose (src/dkify/scaffold/context.py:402-409; AGENTS.md:145-165); no commit-msg hook, no CI check (TL-108); ~40 DK-OS commits under a human identity (TL-157)
- **Target:** dkify attribution.py (best-in-class) + enforcement
- **Change:** Delivered by S6 (DK-U-08).
- **Negative test:** Fixture repo with a commit carrying 'Co-Authored-By: Claude' -> `dkify attribution check --range` exits 1 naming the SHA; commit-msg hook rejects that message file and accepts the canonical trailer.
- **Depends on:** DK-U-08

### BL-WORK-20 — telemetry: off by default, 3-key opt-in, whitelist projection via outbox; DK-OS v3 is the control plane

*work-contract · tier advanced · **partial** · stage S9 · effort L · propagates `tool`*

- **Evidence:**
  - client side strong: consent.py:3-17 (three keys, DK_TELEMETRY=0 first), project.py:73 whitelist, detached flush (TL-109/110)
  - wrong server: exporter.py:159 and flush.py:147 post to {api_base}/orgs/{org}/runs/sync; run_sync.py:22 SCHEMA = dk.run.sync.v1; enrollment.py:106-112 falls back to v1; events.py:3,62-69,101 probes /orgs/:orgId/harness/runs (TL-113, TL-115)
  - DK-OS serves only POST /v1/run-sync (DK-OS-v3/apps/api/src/runs/run-sync.controller.ts:39) and its spec 003:296 forbids a v1 fallback
- **Target:** DK-OS-v3/packages/contracts/dkify/schemas/dk.run.sync.v2.json (digest 7848dbc6… in dkify-pin.json) + work order W5
- **Change:** Delivered by S9 (DK-U-06, DK-U-07).
- **Negative test:** Fake DK-OS server that 404s any non-/v1 path and 400s without X-DKOS-Org: a finished run syncs as dk.run.sync.v2 to /v1/run-sync; capabilities without v2 -> the client refuses and the server receives zero requests to any /orgs/ path.
- **Depends on:** DK-U-06

## dkify-specific items

### DK-U-01 — Hook exit codes: exit 2 everywhere a hook means 'no'

*dkify-specific · tier dkify · **missing** · stage S1 · effort S · propagates `upgrade` · implements BL-HOOK-01, BL-HOOK-03, BL-HOOK-11*

- **Evidence:**
  - src/dkify/agents/claude.py:130,174,209 `exit 1` in PLAN_BEFORE_EDIT_HOOK and TAG_CHECK_HOOK; tests pin 1
  - src/dkify/scaffold/context.py:201-204 and templates/scaffold/plans-README.md:15-17 tell agents the hook blocks
- **Target:** hook-contract.yaml exit_codes
- **Change:** claude.py: exit 2 for block/report; context.py:203 -> 'a PreToolUse hook refuses an edit under a feature with no plan (exit 2); for other code it asks for a plan changed on this branch' (final wording after S10); plans-README.md:15-17 same. Re-render dkify's .claude/hooks in the same PR (tests read the repo copy; `dkify check` fails on STALE otherwise).
- **Negative test:** As BL-HOOK-01/03/11.

### DK-U-02 — Scaffold CI template fails closed and runs a pinned dkify

*dkify-specific · tier dkify · **missing** · stage S2 · effort M · propagates `upgrade-if-pristine` · implements BL-CI-G-11, BL-CI-G-12, BL-CI-G-21, BL-HOOK-06, BL-HOOK-07, BL-HOOK-08, BL-CI-G-07*

- **Evidence:**
  - templates/scaffold/github-ci.yml:53-67
  - src/dkify/scaffold/stack.py:352-378 render_ci
  - DK-OS-v3/.github/workflows/ci.yml differs from the template only in pins and wording; the tag step is the same no-op
- **Target:** dk-alchemy/.github/workflows/principle-tags.yaml:34-80
- **Change:** Replace the 'Principle tags' step with: (1) `docker login ghcr.io` with GITHUB_TOKEN (permissions packages: read), `docker create ghcr.io/data-kinetic/dkify:${DKIFY_PIN}`, copy /dkify/dist, `pip install ./dkify-dist/*.whl`; (2) `dkify --version --json` must report source_sha == DKIFY_PIN else exit 1; (3) `dkify tag check --severity error --format github` with exit 2 -> `::error::zero tag checks ran — activate a tag in .dk/tags.yaml` exit 1; (4) planted-violation step copied from principle-tags.yaml:65-80. render_ci substitutes DKIFY_PIN from dkify/_build.json; unstamped -> the literal 'UNSET', which step (1) turns into '::error::dkify pin unset; run dkify upgrade from a released dkify'. Add `dkify check` and `dkify upgrade --check` steps (BL-REPO-20). Seed NOLOG active in templates/scaffold/tags.yaml so a new project runs at least one check.
- **Negative test:** In dkify's scaffold job: render the template into /tmp/e2e, then (a) remove dkify from PATH and run the tag step -> exit 1; (b) deactivate all tags -> exit 1; (c) plant a NOLOG violation with printf -> exit 1; (d) clean tree -> exit 0.

### DK-U-03 — `make test` fails when zero suites are registered

*dkify-specific · tier dkify · **missing** · stage S2 · effort S · propagates `upgrade` · implements BL-CI-G-12*

- **Evidence:**
  - templates/scaffold-make/suites.mk:40-58 (generated; pristine in DK-OS and Alchemy, so the fix reaches both on upgrade)
- **Target:** DK-OS gap #3
- **Change:** In the test aggregate: if total is 0, print '✗ 0 suites registered — register one in .dk/make/<slug>.mk' and exit 1, unless DK_ALLOW_NO_SUITES is set to a non-empty reason (in a project-owned .dk/make/local.mk), in which case print '::warning::no test suites: <reason>' and exit 0.
- **Negative test:** Fresh `dkify init` with no packs: `make test` exits 1; with DK_ALLOW_NO_SUITES='docs-only repo' exits 0 and prints the warning.

### DK-U-04 — Make seeded-file fixes reach repos that never touched them, and flag the rest

*dkify-specific · tier dkify · **missing** · stage S2 · effort M · propagates `tool` · implements BL-REPO-19*

- **Evidence:**
  - src/dkify/scaffold/artifacts.py:161-175 REFRESH_UNTOUCHED_SEEDS covers distributor.yaml and models.yaml only; ci.yml and tags.yaml are plain seeded (TL-152)
  - DK-OS's ci.yml, tags.yaml and tags.md are edited (hash != recorded), so none of them refresh
- **Target:** dkify's own REFRESH_UNTOUCHED_SEEDS / RETIRED_SEEDED mechanism
- **Change:** (1) Allow `.github/workflows/ci.yml` to refresh when on-disk bytes equal the manifest-recorded sha256 (render is per project, so compare against the recorded hash, not a template hash). (2) New doctor code (next free DK0xx) 'seeded ci.yml has the fail-open tag step' that matches the literal 'dkify unavailable; tag checks not installed' + `exit 0`, and one for SPEND hard in tags.yaml; both print the exact replacement. (3) `dkify upgrade --show-seed-diff <path>` prints the diff between the current render and the file.
- **Negative test:** Fixture project whose ci.yml equals its recorded hash -> upgrade rewrites it; one-byte-edited copy -> upgrade leaves it and doctor prints the DK code.
- **Depends on:** DK-U-02

### DK-U-05 — tags.md generated from tags.yaml

*dkify-specific · tier dkify · **missing** · stage S5 · effort M · propagates `upgrade` · implements BL-REPO-08*

- **Evidence:**
  - see BL-REPO-08
- **Target:** DK-OS tags.md
- **Change:** See BL-REPO-08.
- **Negative test:** See BL-REPO-08.

### DK-U-06 — Run-sync client to dk.run.sync.v2 at POST /v1/run-sync (work order W5, run-sync part)

*dkify-specific · tier dkify · **missing** · stage S9 · effort L · propagates `tool` · implements BL-WORK-20*

- **Evidence:**
  - run_sync.py:22,53-55; enrollment.py:97-112; operational_sync.py:29,86; exporter.py:159; flush.py:147-148,491-504; verify_live.py:66; runs_cli.py:86; task_sync.py:139; control_plane.py:36 all build /orgs/{org}/... URLs
  - DK-OS-v3/.dk/plans/work-orders/2026-09-24-dkify-split-and-enrolment.md:114-131 (W5 Ask/Acceptance)
- **Target:** DK-OS-v3 api: POST /v1/run-sync (run-sync.controller.ts:39), GET /v1/capabilities, GET /v1/session; schema DK-OS-v3/packages/contracts/dkify/schemas/dk.run.sync.v2.json
- **Change:** New src/dkify/dkos_client.py: the one place that builds DK-OS URLs (`{api_base}/v1/<path>`) and headers (`X-DKOS-Org: <slug>`, bearer, `Idempotency-Key: <mutation_id>`). run_sync.SCHEMA default -> v2. exporter/flush/operational_sync post to /v1/run-sync. enrollment.run_sync_schema reads GET /v1/capabilities; if dk.run.sync.v2 is absent it raises 'destination does not accept dk.run.sync.v2' — never a v1 fallback. Org slug resolved from GET /v1/session at `mesh init` / `telemetry enable` and stored in .dk/config.yaml. A transitional `telemetry.legacy_carbon: true` keeps the old paths for one release, off by default, removed in 3.1. Vendor DK-OS's pinned dk.run.sync.v2.json into tests/fixtures/dkos/ and check its digest against dkify-pin.json. Mesh write routes wait for DK-OS open interface #1.
- **Negative test:** Contract test: the envelope validates against the vendored v2 schema. Fake-server test as in BL-WORK-20. Tag NOCARB (grep, absent) over src/dkify/** for `/orgs/\{` outside the legacy module -> planting one fails.
- **Depends on:** DK-OS open interface #2 (org slug via GET /v1/session), DK-OS: remove the path-rewriting adapter in apps/api/test/mesh/dkify-client.contract.test.ts and bump packages/contracts/dkify/dkify-pin.json after release

### DK-U-07 — Telemetry endpoint consistency (events.py probe, flush.py, exporter, AGENTS.md, docs)

*dkify-specific · tier dkify · **missing** · stage S9 · effort S · propagates `tool` · implements BL-WORK-20, BL-REPO-01*

- **Evidence:**
  - events.py:3,62-69,101 probes POST /orgs/:orgId/harness/runs while flush.py:147 delivers to /orgs/:orgId/runs/sync (TL-115)
  - AGENTS.md:55-61 names harness/runs as ingest (TL-116, TL-153)
  - docs/tech/telemetry.md:36 names Carbon's runs/sync
- **Target:** glossary 'Telemetry / sync endpoints' table
- **Change:** events.py readiness = GET /v1/capabilities lists dk.run.sync.v2 (the route that is actually used); delete the harness/runs probe; flush.py `expected` URL from dkos_client; docs/tech/telemetry.md and AGENTS.md name only /v1/run-sync (plus OTLP /v1/traces). One test asserts that the probe URL and the delivery URL come from the same dkos_client function.
- **Negative test:** Monkeypatch dkos_client.run_sync_url -> both probe and delivery change together; any literal 'harness/runs' in src/ or docs/ fails the GLOSS/NOCARB tags.
- **Depends on:** DK-U-06

### DK-U-08 — Attribution enforced: commit-msg hook + CI check, shipped as generated artifacts

*dkify-specific · tier dkify · **missing** · stage S6 · effort M · propagates `upgrade` · implements BL-WORK-19*

- **Evidence:**
  - src/dkify/attribution.py:263-290 identity(), trailer(), banned_phrases() exist but nothing runs them on agent commits
- **Target:** dkify attribution resolver
- **Change:** (1) `dkify attribution check-msg <file>`: fails on banned phrases (with line numbers) and, when an agent environment is detected (CLAUDECODE=1, or the Codex/Goose markers verified at implementation), on an author other than attribution.identity() or a missing trailer; mode 'none' checks banned phrases only. (2) Generated .dk/githooks/commit-msg calling it; `dkify init`/`upgrade` sets `git config core.hooksPath .dk/githooks` only when unset, otherwise writes a chaining .git/hooks/commit-msg shim; doctor code when not installed. (3) `dkify attribution check --range <base>..<head>`: banned trailers in any commit; bot-authored commits missing the trailer; emits S3 annotations. (4) Scaffold starter tag ATTRB (command leg running check --range against origin/HEAD) — always runnable, so a new repo never has zero checks. Add the check to dkify CI and the template.
- **Negative test:** Fixture repo: commit with 'Co-Authored-By: Claude' -> check --range exit 1 naming the SHA; bot-authored commit without trailer -> exit 1; commit-msg hook with CLAUDECODE=1 and human author -> rejected; canonical trailer -> accepted.
- **Depends on:** S3, S5

### DK-U-09 — Step-summary / annotation helper every scaffolded repo gets

*dkify-specific · tier dkify · **missing** · stage S3 · effort M · propagates `upgrade` · implements BL-CI-G-24*

- **Evidence:**
  - no GITHUB_STEP_SUMMARY or ::error emission anywhere in src/ or templates/scripts (grep)
- **Target:** dk-alchemy/.github/workflows/consumer-coupling-check.yaml:152
- **Change:** src/dkify/ci/emit.py: `annotate(path, line, tag, what, fix)` -> `::error file=<path>,line=<n>,title=[<TAG>]::<what> — fix: <fix>`; `summary(rows)` appends a one-screen markdown table to $GITHUB_STEP_SUMMARY; both no-ops outside Actions. Add `--format github` to `dkify tag check`, `check`, `memory check`, `stage check`, `ci lint`, `attribution check`. Grep legs record line numbers (tags/check.py hits become (path, lineno)); command legs point at their tags.yaml line; fix text = first line of the tag's guidance. Generated .dk/scripts/bash/ci-emit.sh (`ci-emit error <file> <line> <TAG> <what> <fix>`, `ci-emit summary <title> <status>`) for non-dkify steps. Adopt in dkify's ci.yml (planted-failure and hygiene steps) and in the template.
- **Negative test:** As BL-CI-G-24; plus unit test that emit() escapes %, CR and LF per the Actions workflow-command rules.
- **Depends on:** DK-U-02

### DK-U-10 — Action SHA pinning + Dependabot (dkify and template)

*dkify-specific · tier dkify · **missing** · stage S4 · effort M · propagates `upgrade-if-pristine` · implements BL-CI-G-06*

- **Evidence:**
  - see BL-CI-G-06
- **Target:** DK-OS-v3/.github/dependabot.yml
- **Change:** See BL-CI-G-06.
- **Negative test:** See BL-CI-G-06.
- **Depends on:** DK-U-13

### DK-U-11 — Job timeouts on every job

*dkify-specific · tier dkify · **missing** · stage S4 · effort S · propagates `upgrade-if-pristine` · implements BL-CI-G-04*

- **Evidence:**
  - see BL-CI-G-04
- **Target:** Alchemy
- **Change:** See BL-CI-G-04.
- **Negative test:** See BL-CI-G-04.
- **Depends on:** DK-U-13

### DK-U-12 — Concurrency never cancels main

*dkify-specific · tier dkify · **missing** · stage S4 · effort S · propagates `upgrade-if-pristine` · implements BL-CI-G-03*

- **Evidence:**
  - see BL-CI-G-03
- **Target:** dk-alchemy principle-tags.yaml:27-32
- **Change:** See BL-CI-G-03.
- **Negative test:** See BL-CI-G-03.
- **Depends on:** DK-U-13

### DK-U-13 — `dkify ci lint`: one workflow-policy checker shipped to every repo

*dkify-specific · tier dkify · **missing** · stage S4 · effort M · propagates `tool` · implements BL-CI-G-01, BL-CI-G-02, BL-CI-G-03, BL-CI-G-04, BL-CI-G-05, BL-CI-G-06, BL-CI-G-09, BL-CI-G-10, BL-CI-G-11, BL-CI-G-14*

- **Evidence:**
  - no workflow linter in dkify; Alchemy has per-rule scripts (check-pr-trigger-policy.py, check-workflow-job-graph.py, check-pinned-executables.py)
- **Target:** dk-alchemy/.github/scripts/check-pr-trigger-policy.py (R1), check-workflow-job-graph.py (dangling needs:, lessons pattern #1), check-pinned-executables.py (R6)
- **Change:** src/dkify/ci/lint.py + `dkify ci lint [--selftest] [--format github]`: parses .github/workflows/*.y*ml (PyYAML; `on` parsed as True) and applies R1-R12 (see items), plus R13 dangling `needs:` (Alchemy #2054: 57 runs of a workflow that ran nothing). Exit 0 clean, 1 violation, 2 cannot run. `--selftest` writes each planted-bad workflow to a temp dir and requires a failure naming it. Per-line opt-out `# dk:allow <RULE> <reason>`. Run in dkify CI and in the template, and ship as tag CILINT (available in the scaffold, active in dkify).
- **Negative test:** `dkify ci lint --selftest` in dkify CI: every rule's planted violation must fail; the repo's own workflows must pass.
- **Depends on:** DK-U-09

### DK-U-14 — Tag loader refuses test-guarded command legs; `dkify tag migrate --guards`

*dkify-specific · tier dkify · **missing** · stage S5 · effort S · propagates `tool` · implements BL-CI-G-13*

- **Evidence:**
  - src/dkify/tags/model.py accepts any `run:`; DK-OS-v3/.dk/tags.yaml has 15 guarded legs (TL-031)
- **Target:** Alchemy file_exists legs
- **Change:** Loader: a command leg whose run matches `\[\s*!\s*-[fe]\s+(\S+)\s*\]\s*\|\|` is refused unless the same tag has a file_exists leg (must: present) for that path. `dkify tag migrate --guards` rewrites each such leg into file_exists + the unguarded command. Release note tells DK-OS to run it (its tags.yaml is seeded and edited).
- **Negative test:** As BL-CI-G-13.

### DK-U-15 — One place sets dkify's version

*dkify-specific · tier dkify · **missing** · stage S12 · effort S · propagates `dkify-only` · implements BL-CI-G-25*

- **Evidence:**
  - pyproject.toml:7 and src/dkify/__init__.py:13
- **Target:** Alchemy one-place rule
- **Change:** See BL-CI-G-25.
- **Negative test:** See BL-CI-G-25.

### DK-U-16 — Retire lingering surfaces of retired agents

*dkify-specific · tier dkify · **partial** · stage S7 · effort S · propagates `upgrade-if-pristine` · implements BL-REPO-03*

- **Evidence:**
  - .cursor/hooks/state/
  - .dk/models.yaml cursor/gemini/qwen/opencode columns
- **Target:** retirement.py
- **Change:** See BL-REPO-03.
- **Negative test:** See BL-REPO-03.

### DK-U-17 — Canonical-name sweep (glossary)

*dkify-specific · tier dkify · **partial** · stage S7 · effort S · propagates `dkify-only` · implements BL-REPO-01, BL-REPO-15, BL-WORK-16*

- **Evidence:**
  - 'carbon' as control plane in AGENTS.md, CLAUDE.md, README.md and 19 files under docs/ (grep -il carbon)
  - `dk-tags.v1` in tags/model.py:1,13 and templates/scaffold/tags.yaml:1
- **Target:** pres/glossary.md
- **Change:** Replace 'carbon' (as the control plane) with 'DK-OS v3' across README.md and docs/ (keep historical release notes docs/releases-2.*.md with a one-line note); schema name dk.tags.v1; GLOSS tag keeps it that way.
- **Negative test:** GLOSS tag planted-violation step (BL-REPO-01).
- **Depends on:** BL-REPO-01

### DK-U-18 — Pinned-image rollout to consumers

*dkify-specific · tier dkify · **partial** · stage S2 · effort S · propagates `per-repo` · implements BL-CI-G-07*

- **Evidence:**
  - dk-alchemy/.github/workflows/principle-tags.yaml:55 PIN=4dc5757 (2026-09-10; TL-093)
  - DK-OS never installs dkify in CI
- **Target:** principle-tags.yaml pin line
- **Change:** Release notes for each dkify release that ships S1-S6 list the runner-image SHA to pin. Cross-repo follow-ups: Alchemy bumps PIN and runs `dkify upgrade` (2.5.1 -> 3.x, including the lane rename); DK-OS applies the new ci.yml tag step (its copy is edited) and runs `dkify tag migrate --guards`.
- **Negative test:** In each consumer, the planted-violation step (principle-tags.yaml:65-80 shape) fails on the new pin.
- **Depends on:** DK-U-02

