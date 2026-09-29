# DK Alchemy — unification plan to the common baseline

*2026-09-28. Snapshot `main` @ 941d24fe (VERSION 2.0.854), scaffolded by dkify 2.5.1, CI image dkify `4dc5757` (2026-09-10). Target: the 83-item baseline shared with dkify 3.0.0rc3 (version of record) and DK-OS v3. Ready to drop into `.dk/specs/063-unify-baseline/` (063 = next free number after 062). Machine-readable twin: `dk-alchemy.json`. Evidence paths are `repos/dk-alchemy/<path>:<lines>`; TL-### = `truth-ledger.json`, alch-*/ci-* = `findings-verified.json`.*

## At a glance

| State | Items |
|---|---|
| met | 22 |
| partial | 37 |
| missing | 23 |
| n-a | 1 |
| **total** | **83** |

By tier:

| Tier | met | partial | missing | n-a |
|---|---|---|---|---|
| minimum | 10 | 14 | 8 | 0 |
| standard | 9 | 20 | 14 | 1 |
| advanced | 3 | 3 | 1 | 0 |

**21 stages** (S00–S20), each one PR. Every stage touches only paths in `path-classifier.yaml` `ignore_paths` (`.github/**`, `.dk/**`, `.claude/**`, `.goose/**`, `.goosehints`, `AGENTS.md`, `CLAUDE.md`, `scripts/**`, `docs/**`), so each PR classifies as exactly one class (`unclassified-ignore`) and never as `mixed-requires-split`. No stage touches `k8s/`, `src/`, `infra/`, `packages/` or `.gitops/`; any fix that needs those (for example a base-image bump found in S12) is a separate PR in its own class.

**Where Alchemy is the source.** For P3, P4 (CI half), P5, P6, P10 and P11, Alchemy is best-in-class, so most of those rows say *met — port from here*. The plan closes Alchemy's own holes in those areas. It also builds five new checkers here for the other repos to port: `check-fail-closed.py` [LOUD], `check-workflow-hygiene.py` [CIHYG], `check-memory-integrity.py` [MEMSYN], `dk_emit.py` + `check-emissions.py` [EMIT], and `check-ruleset-drift.py`. §Port list gives the full list.

**Rules this plan follows.**
- The truth ledger wins over the manifests:
  - hooks exit 1 today (TL-045)
  - SPEND only warns (TL-032)
  - lane names are the 3.0 names (TL-087)
  - seeded files are not touched by `dkify upgrade` (TL-152)
  - the work contract's "no templates" is wrong for Alchemy (TL-131)
  - "Origin" headers: 1 of 59 (TL-102)
- A new tag is activated only in the commit that makes it pass (BL-CI-G-19).
- Every new gate ships a fixture it must reject, run pre-merge from a `pull_request` workflow [GATENEG].

## Summary table (all 83 items)

| # | Id | Tier | Item | State | Stage | Effort | Arrives via |
|---|---|---|---|---|---|---|---|
| 1 | BL-REPO-01 | minimum | AGENTS.md | **partial** | S03 | S | dkify-upgrade+applied-here |
| 2 | BL-REPO-02 | minimum | CLAUDE.md | **missing** | S03 | S | dkify-upgrade+applied-here |
| 3 | BL-REPO-03 | standard | .goosehints / .codex / other agent surfaces | **partial** | S03 | S | dkify-upgrade+applied-here |
| 4 | BL-REPO-04 | minimum | .dk/memory/principles.md | **partial** | S05 | S | applied-here |
| 5 | BL-REPO-05 | minimum | .dk/memory/lessons.md | **partial** | S05 | M | applied-here |
| 6 | BL-REPO-06 | minimum | .dk/memory/decisions.md | **partial** | S05 | M | applied-here |
| 7 | BL-REPO-07 | standard | .dk/memory/attribution.md | **met** | S02 | S | dkify-upgrade |
| 8 | BL-REPO-08 | standard | .dk/memory/tags.md | **partial** | S05 | S | applied-here |
| 9 | BL-REPO-09 | advanced | .dk/memory/constitution.md | **partial** | S05 | S | applied-here |
| 10 | BL-REPO-10 | minimum | .dk/plans/YYYY-MM-DD-<topic>.md | **met** | S02 | S | dkify-upgrade |
| 11 | BL-REPO-11 | standard | .dk/specs/<NNN-feature>/{spec,plan,tasks}.md | **met** | S07 | S | n/a |
| 12 | BL-REPO-12 | standard | .dk/specs/<NNN-feature>/stage-status.md | **partial** | S07 | S | applied-here |
| 13 | BL-REPO-13 | advanced | .dk/specs/<NNN-feature>/memory/{context,blockers,changelog}.md | **partial** | S05 | S | applied-here |
| 14 | BL-REPO-14 | advanced | .dk/plans/work-orders/ | **missing** | S00 | S | applied-here |
| 15 | BL-REPO-15 | minimum | .dk/tags.yaml | **met** | S06 | S | applied-here |
| 16 | BL-REPO-16 | standard | .dk/gates.yaml | **partial** | S06 | S | applied-here |
| 17 | BL-REPO-17 | standard | .dk/models.yaml | **partial** | S06 | S | dkify-upgrade+applied-here |
| 18 | BL-REPO-18 | minimum | .claude/settings.json | **partial** | S02 | S | dkify-upgrade |
| 19 | BL-REPO-19 | standard | .dk/manifest.json | **partial** | S03 | S | dkify-upgrade+applied-here |
| 20 | BL-REPO-20 | standard | Scaffold/install commits contain only scaffold-owned files and land… | **partial** | S09 | M | applied-here |
| 21 | BL-REPO-21 | standard | Put .dk/memory under the freshness gate (Alchemy exempts it today, … | **missing** | S07 | M | applied-here |
| 22 | BL-REPO-22 | standard | .dk/** except .dk/*.sqlite, raw run logs, .venv | **met** | S07 | S | n/a |
| 23 | BL-HOOK-01 | minimum | An edit under .dk/specs/<feature>/ needs that feature's plan.md; pr… | **missing** | S04 | S | dkify-upgrade |
| 24 | BL-HOOK-02 | standard | Warn when a write lands outside the session's project; a hook canno… | **missing** | S04 | S | dkify-upgrade |
| 25 | BL-HOOK-03 | minimum | Run `dkify tag check --changed --severity error`; on failure tell t… | **partial** | S04 | S | dkify-upgrade |
| 26 | BL-HOOK-04 | standard | Name the session for its mandate (<org>/[<program>/]<project>/<focu… | **partial** | S04 | S | dkify-upgrade |
| 27 | BL-HOOK-05 | standard | The harness, not the agent, records session close (P7). Alchemy def… | **missing** | S04 | S | dkify-upgrade |
| 28 | BL-HOOK-06 | standard | sed -i / shell writes bypass Edit\|Write matchers -> CI tag check o… | **met** | S01 | S | applied-here |
| 29 | BL-HOOK-07 | standard | Codex and Goose have no hooks -> same CI gates apply to every PR re… | **met** | - | S | n/a |
| 30 | BL-HOOK-08 | standard | hooks exit 0 when dkify is missing -> CI runs dkify from a pinned i… | **partial** | S01 | S | applied-here |
| 31 | BL-HOOK-09 | standard | Hooks are plain bash, read the JSON payload from stdin, and never d… | **partial** | S04 | S | dkify-upgrade |
| 32 | BL-HOOK-10 | standard | Each hook's header states what it cannot catch. | **partial** | S04 | S | dkify-upgrade |
| 33 | BL-HOOK-11 | standard | Tests assert the blocking exit code (today tests pin 1 — change to 2). | **missing** | S04 | M | applied-here |
| 34 | BL-CI-G-01 | minimum | A pull_request trigger is never restricted by base branch. | **met** | S10 | S | applied-here |
| 35 | BL-CI-G-02 | minimum | Workflows that provide a required check carry no `paths:` filter; n… | **partial** | S09 | M | applied-here |
| 36 | BL-CI-G-03 | minimum | group: ${{ github.workflow }}-${{ github.ref }}; cancel-in-progress… | **partial** | S09 | S | applied-here |
| 37 | BL-CI-G-04 | minimum | timeout-minutes on every job | **met** | S09 | S | applied-here |
| 38 | BL-CI-G-05 | minimum | top-level permissions: contents: read; widen per job | **missing** | S09 | M | applied-here |
| 39 | BL-CI-G-06 | minimum | Third-party actions pinned by full SHA + version comment; grouped D… | **partial** | S09 | S | applied-here |
| 40 | BL-CI-G-07 | standard | Org tooling consumed as a pinned image digest, never a moving tag | **partial** | S01 | S | applied-here |
| 41 | BL-CI-G-08 | standard | Bot PRs opened with a GitHub App token (GITHUB_TOKEN PRs trigger no… | **met** | S09 | S | applied-here |
| 42 | BL-CI-G-09 | minimum | `\|\| true` on a gating command (Alchemy lint: yamllint \|\| true, … | **missing** | S10 | S | applied-here |
| 43 | BL-CI-G-10 | minimum | continue-on-error / soft_fail on a required leg | **missing** | S10 | M | applied-here |
| 44 | BL-CI-G-11 | minimum | exit 0 when the checking tool is missing (dkify scaffold ci.yml tem… | **partial** | S10 | M | dkify-upgrade+applied-here |
| 45 | BL-CI-G-12 | minimum | treating 'zero suites/checks ran' as success (DK-OS make test: 'all… | **partial** | S10 | M | applied-here |
| 46 | BL-CI-G-13 | minimum | test-guarded checks `[ ! -f <test> ] \|\| …` that pass when the tes… | **met** | S10 | S | applied-here |
| 47 | BL-CI-G-14 | minimum | skip-green on a missing secret on automatic triggers ([LOUD], alch-… | **partial** | S10 | S | applied-here |
| 48 | BL-CI-G-15 | minimum | Unrecognized or mixed paths fail the path classifier (.github/path-… | **met** | - | S | n/a |
| 49 | BL-CI-G-16 | minimum | Shallow clone fails freshness rather than guessing (exit 2) | **met** | - | S | n/a |
| 50 | BL-CI-G-17 | minimum | Every tag declares enforce[] (grep must:absent \| command must_exit… | **met** | - | S | n/a |
| 51 | BL-CI-G-18 | minimum | manual legs report SKIP, never PASS | **met** | - | S | n/a |
| 52 | BL-CI-G-19 | minimum | Activate a tag only in the commit that makes its check pass (alch-D… | **met** | S07 | S | n/a |
| 53 | BL-CI-G-20 | minimum | Budgets say how they are enforced — hard (refused at spend time) or… | **missing** | S06 | S | applied-here |
| 54 | BL-CI-G-21 | minimum | CI tag job: dkify tag check --severity error on every PR and main p… | **partial** | S01 | S | applied-here |
| 55 | BL-CI-G-22 | standard | Every gate ships a deliberately broken fixture and a self-test that… | **partial** | S19 | M | applied-here |
| 56 | BL-CI-G-23 | advanced | One file maps changed paths to classes (infra-direct-to-main, stagi… | **partial** | S08 | M | applied-here |
| 57 | BL-CI-G-24 | minimum | emissions | **missing** | S13 | L | applied-here |
| 58 | BL-CI-G-25 | standard | PRs write '## Unreleased'; a bot assigns VERSION after merge via Ap… | **partial** | S15 | S | applied-here |
| 59 | BL-CI-G-26 | standard | flake rate by workflow (re-runs that pass with no code change) | **missing** | S20 | M | applied-here |
| 60 | BL-CI-G-27 | standard | runner minutes per PR, by workflow | **missing** | S20 | S | applied-here |
| 61 | BL-CI-G-28 | standard | time to green per PR | **missing** | S20 | S | applied-here |
| 62 | BL-CI-G-29 | standard | checks that ran vs checks required, per PR (catches | **missing** | S20 | S | applied-here |
| 63 | BL-CI-G-30 | standard | share of failures whose annotation led to a fix without human input | **missing** | S20 | S | applied-here |
| 64 | BL-WORK-01 | standard | 3+ steps -> plan file first; clear-root-cause bug fixes may skip (s… | **met** | S05 | S | applied-here |
| 65 | BL-WORK-02 | standard | implement/swarm refuse without a refinement certificate fingerprint… | **missing** | S02 | S | dkify-upgrade |
| 66 | BL-WORK-03 | standard | each phase runs as its own process (dk-auto) so every boundary is a… | **partial** | S02 | S | dkify-upgrade |
| 67 | BL-WORK-04 | standard | drive phases through the CLI, not an in-context skill call — a skil… | **met** | S03 | S | applied-here |
| 68 | BL-WORK-05 | minimum | One stage = one PR. stage-status.md records each stage's PR URL and… | **partial** | S07 | S | applied-here |
| 69 | BL-WORK-06 | standard | CODEOWNERS + ruleset required reviews | **missing** | S08 | M | applied-here |
| 70 | BL-WORK-07 | standard | sub-issues + `Closes #n` in PR body | **partial** | S17 | S | applied-here |
| 71 | BL-WORK-08 | standard | PR template with stage/spec/plan links | **missing** | S17 | S | applied-here |
| 72 | BL-WORK-09 | standard | versioned ruleset export (gh api) in repo | **missing** | S08 | M | applied-here |
| 73 | BL-WORK-10 | standard | committed labels file + sync workflow | **missing** | S17 | M | applied-here |
| 74 | BL-WORK-11 | standard | waves come from the dependency graph (dk-graph), never from [P] mar… | **partial** | S02 | S | dkify-upgrade |
| 75 | BL-WORK-12 | standard | one agent per git worktree; one session per tree, named <org>/[<pro… | **partial** | S04 | S | dkify-upgrade |
| 76 | BL-WORK-13 | standard | one throwaway test DB per worktree (PR | **n-a** | - | S | n/a |
| 77 | BL-WORK-14 | standard | hard caps, e.g. 4 workers / 4 worktrees (PARLL) | **met** | - | S | dkify-upgrade |
| 78 | BL-WORK-15 | standard | sub-agents cannot push; publishing is a human (or App) step — today… | **partial** | S03 | S | applied-here |
| 79 | BL-WORK-16 | standard | Tasks carry [model:<lane>] / [fallback:<lane>]; lanes (impl-premium… | **partial** | S06 | S | dkify-upgrade+applied-here |
| 80 | BL-WORK-17 | advanced | supervisor runs brief -> merged PR and escalates on exactly four tr… | **met** | - | S | n/a |
| 81 | BL-WORK-18 | advanced | critic subagents end with a machine-parseable VERDICT line; irrever… | **met** | S07 | S | n/a |
| 82 | BL-WORK-19 | minimum | attribution | **missing** | S16 | M | applied-here |
| 83 | BL-WORK-20 | advanced | telemetry | **met** | S02 | S | dkify-upgrade |

## External dependencies

| Id | What must happen outside this repo |
|---|---|
| DKIFY-RC3-IMAGE | dkify runner image for the version of record (3.0.0rc3, commit abe65074b6e2a94ac4a26f82c5cdaa01082a558e) is published at ghcr.io/data-kinetic/dkify and its sha256 digest resolved (`docker buildx imagetools inspect`). |
| DKIFY-HOOKFIX | dkify release (call it 3.0.0rc4) carrying gaps-before-sharing #1: plan-before-edit.sh and tag-check.sh exit 2, tag-check exits 2 with 'dkify not installed' instead of 0, hook tests pin 2, PreToolUse matcher Edit|Write|MultiEdit, code-path plan check scoped to the active feature via stage-status.md. Published as a runner image too. |
| DKIFY-ANNOT | dkify `tag check --format github` (or equivalent) emitting `::error file=,line=,title=[TAG]::... — fix: ...` and a step summary. Until then Alchemy wraps dkify output (S13). |
| DKIFY-SPEND | dkify enforces SPEND at spend time (gap 11), or ships `enforcement: scored` in its template. Until then Alchemy relabels (S06). |
| DKIFY-ATTR | dkify ships a generated commit-msg hook + CI trailer/author check (gap 5). Alchemy's local hook (S16) is replaced by the generated one when it lands. |
| DKIFY-TAGSMD | dkify renders `.dk/memory/tags.md` as class `generated` (no seeded hand section). Until then S05 shrinks the hand section to a pointer. |
| DKOS-WO1 | Work order to DK-OS v3: pin the three dk-alchemy reusable workflows in `.github/workflows/standards.yaml` by SHA (today `@main`, TL-101) before Alchemy changes `consumer-standards-check` `unknown` semantics (S10). |
| GH-ADMIN | Org/repo admin actions no workflow can take: create team `platform-gitops-approvers`, apply ruleset changes (add `gitops-approvals`, `attribution` contexts), mint a fine-grained read-only token (Administration: read) stored in Doppler as GITHUB_RULESET_READ_TOKEN. |

## Stages

Execution graph (`→` = must merge first; stages on one line can run in parallel, with at most 4 open at once under [PARLL]):

```
S00 → S01 → S02 → S03 → S04 (waits for DKIFY-HOOKFIX)
                 S02 → { S05, S06, S16 }      S00 → S08 (waits for GH-ADMIN) → { S09, S17 }
                 { S05, S06 } → S07 ;  { S05, S06 } → S15
                 S09 → S10 → { S11, S13, S19 } ;  S09 → S12 ;  S13 → S14
                 { S12, S14 } → S18 ;  { S08, S13, all others } → S20 (close-out)
```

**Recurring runbook R1:** for every dkify release the org adopts (starting with DKIFY-HOOKFIX), repeat S01 (bump the pin by digest) and then S02 (scaffold-only upgrade), in that order, as two PRs.

**Every stage's shared exit gate:**
- the PR is merged
- `stage-status.md` records the PR URL and merge SHA, and its "Next action" names the next stage
- each named negative test was seen red (a failing commit or selftest output linked in the PR), then green
- `principle-tags`, `classify` and `ledger-check` are green

### S00 — Spec, stage-status and work orders

- **Path class:** unclassified-ignore (.dk/specs/**, .dk/plans/**)
- **Depends on:** —  ·  **Effort:** S
- **Baseline items closed here:** BL-REPO-14
- **Files:**
  - `.dk/specs/063-unify-baseline/{spec,plan,tasks,stage-status}.md`
  - `.dk/specs/063-unify-baseline/memory/{context,blockers,changelog}.md`
  - `.dk/plans/work-orders/README.md`
  - `.dk/plans/work-orders/2026-10-01-dkify-unify-asks.md (DKIFY-HOOKFIX, -ANNOT, -SPEND, -ATTR, -TAGSMD)`
  - `.dk/plans/work-orders/2026-10-01-dkos-pin-alchemy-reusables.md (DKOS-WO1)`
- **Entry gate:** Plan approved by the platform owner; next free spec number confirmed (`ls .dk/specs` -> 062 is highest, so 063).
- **Exit gate:** PR merged; stage-status.md lists S00-S20 with PR/merge-SHA slots and a non-empty `## Next action`; both work orders carry `**Status**: open` (freshness plan rule judges them).

### S01 — dkify runner pin -> 3.0.0rc3 by digest

- **Path class:** unclassified-ignore (.github/**)
- **Depends on:** S00, DKIFY-RC3-IMAGE  ·  **Effort:** S
- **Baseline items closed here:** BL-HOOK-06, BL-HOOK-08, BL-CI-G-07, BL-CI-G-21
- **Alchemy-specific items:** AX-24
- **Files:**
  - `.github/workflows/principle-tags.yaml:49-63`
  - `.github/dkify-pin.json (new)`
- **Entry gate:** DKIFY-RC3-IMAGE resolved; `dkify tag check --severity error` run locally from the rc3 wheel against main is green (else fix tags in this PR, never deactivate).
- **Exit gate:** principle-tags green on the PR and on the main push; planted-NOLOG step still red->green; `dkify --version` asserted equal to .github/dkify-pin.json.
- **Recurring:** Runbook R1: repeat S01 (pin) then S02 (upgrade) as a pair for every dkify release the org adopts; pin first so CI checks the tree with the new loader before the scaffold changes.

### S02 — dkify upgrade 2.5.1 -> 3.0.x (scaffold-owned files only)

- **Path class:** unclassified-ignore (.claude/**, .goose/**, .goosehints, .dk/**, AGENTS.md)
- **Depends on:** S01  ·  **Effort:** M
- **Baseline items closed here:** BL-REPO-07, BL-REPO-10, BL-REPO-18, BL-WORK-02, BL-WORK-03, BL-WORK-11, BL-WORK-20
- **Alchemy-specific items:** AX-01, AX-02, AX-03, AX-25
- **Files:**
  - everything `dkify upgrade` writes: .claude/hooks/{plan-before-edit,cross-repo-edit,tag-check,session-name,session-end}.sh, .claude/settings.json (merge), .claude/skills/**, .goose/recipes/**, .goosehints, AGENTS.md generated block, .dk/commands/**, .dk/templates/**, .dk/memory/attribution.md, .dk/models.yaml lane migration, .dk/manifest.json, .dk/config.yaml version
- **Entry gate:** S01 merged. `dkify upgrade --check` output saved to the PR. Target release = first with DKIFY-HOOKFIX if cut; otherwise rc3 and R1 re-run when it lands.
- **Exit gate:** Diff contains only manifest-listed files + .dk/manifest.json + .dk/config.yaml (verified by listing `git diff --name-only` against manifest entries in the PR body); `dkify upgrade --check` reads 'Up to date'; `dkify check` exits 0; principle-tags green; `dkify graph adopt` run for in-flight features 060 and 062 so require_refinement does not refuse them.

### S03 — Context files: CLAUDE.md pointer, AGENTS.md header, dkify check in CI, agent deny-list

- **Path class:** unclassified-ignore (CLAUDE.md, AGENTS.md, .dk/config.yaml, .claude/settings.json, .github/**)
- **Depends on:** S02  ·  **Effort:** S
- **Baseline items closed here:** BL-REPO-01, BL-REPO-02, BL-REPO-03, BL-REPO-19, BL-WORK-04, BL-WORK-15
- **Alchemy-specific items:** AX-25
- **Files:**
  - `.dk/config.yaml:1-9 (add `claude` to ai:, rewrite comment)`
  - `CLAUDE.md (rendered pointer: `@AGENTS.md` only)`
  - `AGENTS.md:1-114 (hand header)`
  - `.claude/settings.json (hand `permissions.deny`)`
  - `.github/workflows/principle-tags.yaml (new step `dkify check` + planted stale byte)`
- **Entry gate:** S02 merged.
- **Exit gate:** CLAUDE.md is exactly the generated pointer; `dkify check` step green and its planted-stale negative red->green; AGENTS.md hand header cites only defined, active tags.

### S04 — Hook contract self-test (CI twin for hooks)

- **Path class:** unclassified-ignore (.github/**)
- **Depends on:** S03, DKIFY-HOOKFIX  ·  **Effort:** M
- **Baseline items closed here:** BL-HOOK-01, BL-HOOK-02, BL-HOOK-03, BL-HOOK-04, BL-HOOK-05, BL-HOOK-09, BL-HOOK-10, BL-HOOK-11, BL-WORK-12
- **Alchemy-specific items:** AX-01, AX-02, AX-03
- **Files:**
  - `.github/scripts/test-hook-contract.sh (new)`
  - `.github/fixtures/hook-contract/** (payload JSON, planless feature, planted NOLOG)`
  - `.github/workflows/ci-trigger-policy.yaml (new job `hook-contract`)`
- **Entry gate:** S03 merged and the scaffold on main carries DKIFY-HOOKFIX (run R1 first if S02 went out on rc3).
- **Exit gate:** `hook-contract` job green on PR; each of its negative cases observed failing in the PR's first commit (commit 1 = test only against a deliberately broken hook copy, commit 2 = real hooks).

### S05 — Memory prose repair

- **Path class:** unclassified-ignore (.dk/memory/**, .gitattributes, .github/path-classifier.yaml ignore entry, docs/conventions/repo-layout.md)
- **Depends on:** S02  ·  **Effort:** M
- **Baseline items closed here:** BL-REPO-04, BL-REPO-05, BL-REPO-06, BL-REPO-08, BL-REPO-09, BL-REPO-13, BL-WORK-01
- **Alchemy-specific items:** AX-04, AX-05, AX-06, AX-07, AX-08, AX-10, AX-29
- **Files:**
  - `.dk/memory/constitution.md`
  - `.dk/memory/tags.md:1-151`
  - `.dk/memory/principles.md:24 + new rule`
  - `.dk/memory/decisions.md (renumber duplicates)`
  - `.dk/memory/index.md (rendered)`
  - `.dk/memory/progress.md`
  - `.dk/memory/issue-label-system.md`
  - `.dk/memory/lessons.md`
  - `.gitattributes (new) + `".gitattributes"` in .github/path-classifier.yaml ignore_paths + docs/conventions/repo-layout.md entry`
  - `.github/scripts/render-decision-index.py (new; used by S07)`
- **Entry gate:** S02 merged (upgrade may refresh generated blocks in these files).
- **Exit gate:** Every contradiction listed in the per-item detail for BL-REPO-04/05/06/08/09/13 resolved; `grep -c '^## D043' decisions.md` = 1; index.md has one line per decision.

### S06 — Tag and gate config honesty

- **Path class:** unclassified-ignore (.dk/tags.yaml, .dk/gates.yaml, .dk/models.yaml)
- **Depends on:** S02  ·  **Effort:** S
- **Baseline items closed here:** BL-REPO-15, BL-REPO-16, BL-REPO-17, BL-CI-G-20, BL-WORK-16
- **Alchemy-specific items:** AX-10, AX-26
- **Files:**
  - `.dk/tags.yaml:420-445 (VERLOG title/guidance)`
  - `.dk/tags.yaml:493-501 (SPEND)`
  - `.dk/gates.yaml:32-35`
  - `.dk/models.yaml (retired agent columns)`
- **Entry gate:** S02 merged (lane migration applied).
- **Exit gate:** principle-tags green; `dkify tag list` shows VERLOG with the deferred-ledger title; SPEND labelled scored.

### S07 — Memory integrity gate [MEMSYN] + .dk/memory under [FRESH]

- **Path class:** unclassified-ignore (.github/**, .dk/tags.yaml, docs/reference/freshness.yaml)
- **Depends on:** S05, S06  ·  **Effort:** M
- **Baseline items closed here:** BL-REPO-11, BL-REPO-12, BL-REPO-21, BL-REPO-22, BL-CI-G-19, BL-WORK-05, BL-WORK-18
- **Alchemy-specific items:** AX-04, AX-05, AX-06, AX-07, AX-09, AX-29
- **Files:**
  - `.github/scripts/check-memory-integrity.py (new, --selftest)`
  - `.github/fixtures/memory-integrity/** (new)`
  - `.github/workflows/ci-trigger-policy.yaml (job `memory-integrity`)`
  - `.dk/tags.yaml (new tag MEMSYN, active in this commit)`
  - `docs/reference/freshness.yaml:130-134 (new `dk-memory` rule ahead of `dk-state`)`
  - `.github/fixtures/freshness/** (memory fixtures)`
- **Entry gate:** S05 and S06 merged (the gate would be red on today's tree).
- **Exit gate:** MEMSYN active and green in the same commit; freshness selftest includes the stale-memory fixture; freshness baseline unchanged or smaller.

### S08 — Governance objects: ruleset export + drift, CODEOWNERS, gitops two-approver check

- **Path class:** unclassified-ignore (.github/**, .dk/scripts/**)
- **Depends on:** S00, GH-ADMIN  ·  **Effort:** M
- **Baseline items closed here:** BL-CI-G-23, BL-WORK-06, BL-WORK-09
- **Alchemy-specific items:** AX-18, AX-19
- **Files:**
  - `.github/rulesets/protect-main.json (new, exported)`
  - `.github/workflows/ruleset-drift.yaml (new)`
  - `.github/scripts/check-ruleset-drift.py (new, --selftest)`
  - `.github/CODEOWNERS (new)`
  - `.github/gitops-approvers.txt (new)`
  - `.github/workflows/path-classifier.yaml (job `gitops-approvals`, trigger pull_request_review)`
  - `.github/scripts/check-gitops-approvals.py (new, --selftest)`
  - `.dk/scripts/bash/apply-branch-protection.sh:6-10 (contract comment -> points at the export)`
- **Entry gate:** GH-ADMIN: team + token exist.
- **Exit gate:** Export equals live (drift job green); `gitops-approvals` added to protect-main required contexts by admin and the export updated in the same PR; selftests red->green.

### S09 — Workflow hygiene gate [CIHYG]

- **Path class:** unclassified-ignore (.github/**, .dk/tags.yaml)
- **Depends on:** S08, S01  ·  **Effort:** M
- **Baseline items closed here:** BL-REPO-20, BL-CI-G-02, BL-CI-G-03, BL-CI-G-04, BL-CI-G-05, BL-CI-G-06, BL-CI-G-08
- **Alchemy-specific items:** AX-14, AX-15
- **Files:**
  - `.github/scripts/check-workflow-hygiene.py (new; reuses check-scaffold-conformance.py C6/C8 logic)`
  - `.github/fixtures/workflow-hygiene/**`
  - 14 workflows gain top-level permissions
  - 7 files: codeql-action pinned by SHA
  - 4 workflows gain concurrency
  - `.github/workflows/ci-trigger-policy.yaml (job `workflow-hygiene`)`
  - `.dk/tags.yaml (CIHYG active)`
- **Entry gate:** S08 merged (H5 reads .github/rulesets/protect-main.json); S01 merged (H6 digest rule).
- **Exit gate:** CIHYG active and green in the same commit; every rule H1-H8 has a rejecting fixture observed red.

### S10 — Fail-closed gate [LOUD]: required lint, security-scan legs, vacuous passes, skip-green

- **Path class:** unclassified-ignore (.github/**, .dk/tags.yaml)
- **Depends on:** S09  ·  **Effort:** M
- **Baseline items closed here:** BL-CI-G-01, BL-CI-G-09, BL-CI-G-10, BL-CI-G-11, BL-CI-G-12, BL-CI-G-13, BL-CI-G-14
- **Alchemy-specific items:** AX-11, AX-12, AX-16, AX-27, AX-28
- **Files:**
  - `.github/workflows/yaml-lint.yaml:28-73`
  - `.github/yamllint.yaml (new)`
  - `.github/fixtures/yamllint/{bad,good}.yaml`
  - `.github/workflows/security-scan.yaml:52-58,98-110`
  - `.github/checkov/baseline.json (new)`
  - `.github/workflows/webhook-app-drift.yaml:66-90`
  - `.github/workflows/gh-projects-sync.yaml:~75`
  - `.github/workflows/argocd-sync-check.yaml:~140-149`
  - `.github/workflows/promotion-lint.yaml:~113`
  - `.github/workflows/kyverno-policy-check.yaml:~406-411`
  - `.github/scripts/check-pr-trigger-policy.py:54-55`
  - `.github/workflows/consumer-standards-check.yaml:~24,243 (input on-unknown)`
  - `.github/scripts/check-fail-closed.py (new, --selftest)`
  - `.github/fail-closed-allowlist.yaml (new: every remaining soft site with reason + expiry)`
  - `.dk/tags.yaml (LOUD active)`
- **Entry gate:** S09 merged (avoids workflow edit conflicts). DKOS-WO1 done before the consumer-standards default flips (else ship the input with default `warn` and flip later).
- **Exit gate:** `lint`, `Scan for secrets`, `Infrastructure policy check` can fail (fixtures observed red); LOUD active and green; allowlist has an expiry per entry.

### S11 — [PINEX] covers workflows: pinned Doppler CLI

- **Path class:** unclassified-ignore (.github/**, .dk/tags.yaml)
- **Depends on:** S10  ·  **Effort:** S
- **Baseline items closed here:** —
- **Alchemy-specific items:** AX-17
- **Files:**
  - `.github/workflows/webhook-app-drift.yaml:53-56`
  - `.github/workflows/assign-version.yaml:108`
  - `.github/scripts/check-pinned-executables.py:27-60 (SCAN_GLOBS + pipe-to-shell rule)`
  - `.github/fixtures/pinex/** (new workflow fixtures)`
  - `.dk/tags.yaml:259-285 (PINEX title/guidance)`
- **Entry gate:** S10 merged (same files).
- **Exit gate:** PINEX green over k8s/** and .github/workflows/**; selftest rejects `curl ... | sh` in a scheduled workflow fixture.

### S12 — Image CVE scans block CRITICAL-fixable

- **Path class:** unclassified-ignore (.github/**, .trivyignore)
- **Depends on:** S09  ·  **Effort:** M
- **Baseline items closed here:** —
- **Alchemy-specific items:** AX-13
- **Files:**
  - build-alert-series-sweep.yaml:~97
  - build-grafana-github-webhook.yaml:~137
  - build-litellm-database.yaml:~108
  - build-platform-api.yaml:~164
  - build-postgres-rag-age.yaml:~122
  - `.trivyignore (expiring entries)`
- **Entry gate:** S09 merged. Current CRITICAL-fixable findings per image listed from the last main SARIF.
- **Exit gate:** All 7 image builds (ddns, probe already) exit 1 on CRITICAL-fixable; each .trivyignore entry has `exp:` date and an issue; any Dockerfile remediation is a separate PR in its own path class (staging-first / manual-promotion-only), never folded in here.

### S13 — Emissions helper + required providers + ratchet [EMIT]

- **Path class:** unclassified-ignore (.github/**, .dk/tags.yaml)
- **Depends on:** S10  ·  **Effort:** M
- **Baseline items closed here:** BL-CI-G-24
- **Alchemy-specific items:** AX-20, AX-21
- **Files:**
  - `.github/scripts/lib/dk_emit.py (new)`
  - `.github/scripts/lib/dk_emit.sh (new)`
  - `.github/scripts/check-emissions.py (new, --selftest)`
  - `.github/emissions-baseline.txt (new, shrink-only)`
  - required-context providers: path-classifier.yaml, yaml-lint.yaml, principle-tags.yaml, security-scan.yaml, ci-trigger-policy.yaml (13 jobs)
  - `.dk/tags.yaml (EMIT active)`
- **Entry gate:** S10 merged (yaml-lint already on `-f github`).
- **Exit gate:** Every required-context provider writes a step summary and file/line annotations for path-bearing findings; baseline lists only non-migrated workflows; EMIT active.

### S14 — Emissions rollout to all PR workflows

- **Path class:** unclassified-ignore (.github/**)
- **Depends on:** S13  ·  **Effort:** L
- **Baseline items closed here:** —
- **Alchemy-specific items:** AX-20, AX-21
- **Files:**
  - remaining PR-triggered workflows and the .github/scripts/check-*.py they call
  - `.github/emissions-baseline.txt -> empty`
- **Entry gate:** S13 merged.
- **Exit gate:** Step summaries 46/46 PR workflows; `::error file=` on every finding that has a path; baseline empty.

### S15 — Version ledger: batch the bot, drop the legacy VERSION-bump path

- **Path class:** unclassified-ignore (.github/**, scripts/**)
- **Depends on:** S05, S06  ·  **Effort:** S
- **Baseline items closed here:** BL-CI-G-25
- **Alchemy-specific items:** AX-10, AX-22
- **Files:**
  - `.github/workflows/assign-version.yaml:45-56`
  - `scripts/dk-alchemy-3/ledger_check.py:~335-380`
  - `scripts/dk-alchemy-3/tests/test_ledger_check.py`
  - `scripts/dk-alchemy-3/tests/test_assign_version.py (batch case)`
- **Entry gate:** S05/S06 merged (constitution + VERLOG text already say 'bot assigns').
- **Exit gate:** assign-version runs on schedule + dispatch only; one PR numbers all Unreleased sections; a human PR editing VERSION fails ledger-check; tests red->green.

### S16 — Attribution enforcement [ATTRB]

- **Path class:** unclassified-ignore (.dk/scripts/**, .github/**, AGENTS.md, .dk/tags.yaml)
- **Depends on:** S02  ·  **Effort:** M
- **Baseline items closed here:** BL-WORK-19
- **Files:**
  - `.dk/scripts/git/commit-msg (new)`
  - `.github/scripts/check-attribution.py (new, --selftest)`
  - `.github/fixtures/attribution/**`
  - `.github/workflows/path-classifier.yaml (job `attribution`)`
  - `AGENTS.md hand header (one line: `git config core.hooksPath .dk/scripts/git`)`
  - `.dk/tags.yaml (ATTRB active)`
- **Entry gate:** S02 merged (attribution.md regenerated). Decide the heuristic list of agent markers with the owner.
- **Exit gate:** `attribution` job green on the PR's own commits (the PR must itself comply); fixtures red->green; ATTRB active.

### S17 — PR template, issue linkage, labels file + sync

- **Path class:** unclassified-ignore (.github/**)
- **Depends on:** S08  ·  **Effort:** M
- **Baseline items closed here:** BL-WORK-07, BL-WORK-08, BL-WORK-10
- **Files:**
  - `.github/pull_request_template.md (new)`
  - `.github/scripts/check-pr-linkage.py (new, --selftest)`
  - `.github/workflows/path-classifier.yaml (job `pr-linkage`)`
  - `.github/labels.yml (new, exported from src/platform-api/src/platform_api/routers/labels.py LABEL_TAXONOMY)`
  - `.github/scripts/export-label-taxonomy.py (new; reads src, writes nothing under src)`
  - `.github/workflows/labels-sync.yaml (new)`
- **Entry gate:** S08 merged.
- **Exit gate:** Template in use on the PR itself; linkage + label-parity selftests red->green; labels-sync dry run shows zero diff.

### S18 — Origin headers on every workflow [ORIGN]

- **Path class:** unclassified-ignore (.github/**, .dk/tags.yaml)
- **Depends on:** S12, S14  ·  **Effort:** M
- **Baseline items closed here:** —
- **Alchemy-specific items:** AX-23
- **Files:**
  - all 59 .github/workflows/*.y*ml (header line `# Origin: ...`)
  - `.github/scripts/check-workflow-hygiene.py (rule H9)`
  - `.dk/tags.yaml (ORIGN active)`
- **Entry gate:** S12, S14 merged (last broad workflow edit, avoids conflicts).
- **Exit gate:** 59/59 workflows carry `# Origin:` in the first 15 lines; ORIGN active.

### S19 — [GATENEG] obligation 1: every tagged gate proves it can fail

- **Path class:** unclassified-ignore (.github/**, .dk/tags.yaml)
- **Depends on:** S10  ·  **Effort:** M
- **Baseline items closed here:** BL-CI-G-22
- **Files:**
  - `.github/scripts/check-gateneg-placement.py (obligation-1 leg)`
  - `.github/gateneg-fixture-baseline.txt (new, shrink-only)`
  - `.github/fixtures/gateneg/**`
  - `.dk/tags.yaml:305-330 (GATENEG guidance)`
- **Entry gate:** S10 merged.
- **Exit gate:** Checker rejects a tagged workflow with no selftest or with the selftest after the real check; baseline lists today's gaps only.

### S20 — CI run metrics + close-out scorecard

- **Path class:** unclassified-ignore (.github/**, .dk/specs/**)
- **Depends on:** S08, S13  ·  **Effort:** M
- **Baseline items closed here:** BL-CI-G-26, BL-CI-G-27, BL-CI-G-28, BL-CI-G-29, BL-CI-G-30
- **Alchemy-specific items:** AX-22
- **Files:**
  - `.github/workflows/ci-metrics.yaml (new)`
  - `.github/scripts/ci_metrics.py (new, --selftest)`
  - `.github/fixtures/ci-metrics/runs.json`
  - `.dk/specs/063-unify-baseline/scorecard.md`
- **Entry gate:** S08, S13 merged; all other stages merged or explicitly deferred in stage-status.
- **Exit gate:** First weekly metrics run green with non-empty numbers; scorecard lists all 83 items with final state and merge SHA.

## Alchemy-specific items

These items were requested explicitly. Most are baseline items under another name; each row points at where it is handled.

| Id | Issue | Evidence | Baseline ids | Stages |
|---|---|---|---|---|
| AX-01 | Hook exit codes: plan-before-edit and tag-check exit 1 (non-blocking); tag-check exits 0 without dkify | `plan-before-edit.sh:56; tag-check.sh:19,30` | BL-HOOK-01, BL-HOOK-03, BL-HOOK-11 | S02, S04 |
| AX-02 | 2.0.0 plan hook can never fire: any of 90 plans satisfies it; discards stdin | `plan-before-edit.sh:4-44; .dk/plans (90)` | BL-HOOK-01, BL-HOOK-09, BL-HOOK-10 | S02, S04 |
| AX-03 | No SessionEnd hook, though AGENTS.md says only SessionEnd can record close | `settings.json:1-46; AGENTS.md:283-284` | BL-HOOK-05 | S02, S04 |
| AX-04 | Constitution lists 8 of 12 active tags; cites undefined [SECRT] (also AGENTS.md:55) | `constitution.md:70,74` | BL-REPO-09, BL-REPO-01 | S05, S07 |
| AX-05 | tags.md hand table diverged from tags.yaml | `tags.md:16-33 vs 152-195` | BL-REPO-08 | S05, S07 |
| AX-06 | index.md empty | `index.md:1-8` | BL-REPO-06 | S05, S07 |
| AX-07 | Duplicate decision IDs D043x5, D044x3 (and D045x2) | `decisions.md:49-121` | BL-REPO-06 | S05, S07 |
| AX-08 | progress.md stale (2026-08-26); issue-label-system.md stale (2026-05-15) | `progress.md:5; issue-label-system.md:7` | BL-REPO-21 | S05 |
| AX-09 | .dk/memory exempt from the freshness gate | `docs/reference/freshness.yaml:130-134` | BL-REPO-21 | S07 |
| AX-10 | Constitution/VERLOG say bump VERSION in the same commit; AGENTS.md rule 1 says never touch VERSION | `constitution.md:37; tags.yaml:420-445; AGENTS.md:40` | BL-CI-G-25 | S05, S06, S15 |
| AX-11 | Required `lint` uses `|| true` + grep 'error' | `yaml-lint.yaml:59,62` | BL-CI-G-09 | S10 |
| AX-12 | security-scan soft legs (TruffleHog continue-on-error, Checkov soft_fail) | `security-scan.yaml:54,105` | BL-CI-G-10 | S10 |
| AX-13 | Image CVE scans report-only in 5 of 7 image builds | `build-{alert-series-sweep,grafana-github-webhook,litellm-database,platform-api,postgres-rag-age}.yaml exit-code "0"` | BL-CI-G-10 | S12 |
| AX-14 | github/codeql-action@v4 unpinned (9 uses, 7 files) | `codeql.yml:45,50 etc.` | BL-CI-G-06 | S09 |
| AX-15 | 14 workflows without top-level permissions | `see BL-CI-G-05` | BL-CI-G-05 | S09 |
| AX-16 | webhook-app-drift skip-green on missing/under-scoped Doppler token (PR + schedule) | `webhook-app-drift.yaml:74-77,87-90` | BL-CI-G-14 | S10 |
| AX-17 | `curl | sh` Doppler installer in a scheduled workflow and in assign-version, against [PINEX]'s intent (checker scope is k8s/** only) | `webhook-app-drift.yaml:53-56; assign-version.yaml:108; check-pinned-executables.py:27-30` | BL-CI-G-06, BL-CI-G-07 | S11 |
| AX-18 | Two-approver rule on .gitops/** enforced by nothing | `path-classifier.yaml:63-71; constitution.md:35; apply-branch-protection.sh:7` | BL-CI-G-23, BL-WORK-06 | S08 |
| AX-19 | Live ruleset not in repo | `path-classifier.yaml workflow :26; security-scan.yaml:24` | BL-WORK-09 | S08 |
| AX-20 | Annotation file=/line= coverage 4/59 and 1/59 | `consumer-coupling-check.yaml:152 is the only full example` | BL-CI-G-24 | S13, S14 |
| AX-21 | Step summaries 6/59 | `see BL-CI-G-24` | BL-CI-G-24 | S13, S14 |
| AX-22 | Version-bot cost: 49% of commits since Sep 22, each running the unfiltered PR suite | `assign-version.yaml:45-50; TL-097` | BL-CI-G-25, BL-CI-G-27 | S15, S20 |
| AX-23 | 'Origin' header convention: 1/59 workflows literally carry it; 18/59 cite an issue in the header | `ci-trigger-policy.yaml:3; TL-102` | BL-HOOK-10 (analogous: headers state provenance/limits), P11 | S18 |
| AX-24 | dkify runner pin 4dc5757 (2026-09-10), 17 days and a major version behind rc3; by tag, not digest | `principle-tags.yaml:55-58` | BL-HOOK-08, BL-CI-G-07, BL-CI-G-21 | S01 |
| AX-25 | Manifest lists deleted CLAUDE.md; .goosehints and tags.md hashes drift from manifest | `manifest.json:1036` | BL-REPO-19, BL-REPO-03 | S02, S03 |
| AX-26 | gates.yaml tags gate omits APPCON and FRESH | `gates.yaml:32-35` | BL-REPO-16 | S06 |
| AX-27 | Vacuous passes: trigger-policy checker on empty glob, promotion-lint, argocd Unknown/zero apps, kyverno render skip | `check-pr-trigger-policy.py:54-55 etc.` | BL-CI-G-12 | S10 |
| AX-28 | consumer-standards `unknown` is green, and DK-OS calls it @main | `consumer-standards-check.yaml:24,243; TL-101` | BL-CI-G-11 | S10 |
| AX-29 | 060 stage-status 'Next action' points at Stage 1, which merged | `stage-status.md:402-404` | BL-REPO-12, BL-WORK-05 | S05, S07 |

**AX-17 — `curl | sh` Doppler installer in a scheduled workflow and in assign-version, against [PINEX]'s intent (checker scope is k8s/** only)**

- *Change:* Replace both installers with `dopplerhq/cli-action@<40-char SHA> # v3.x` (pinned action, checksum-verified by the action) — or a `releases/download/<tag>/` URL plus `sha256sum -c` against a committed checksum. Extend check-pinned-executables.py: SCAN_GLOBS += `.github/workflows/*.y*ml`; new rule: a `run:` line piping an http(s) fetch into `sh|bash|sudo sh` is a finding in any workflow; retitle PINEX 'No job (scheduled or CI) executes an unpinned fetched executable' and update guidance with the 2026-09-11 origin plus this extension.
- *Negative test:* S11 selftest fixtures: `.github/fixtures/pinex/workflow-curl-sh.yaml` (the current webhook-app-drift step) rejected; pinned-action form accepted; `curl ... | jq` (data, not executable) accepted.

**AX-23 — 'Origin' header convention: 1/59 workflows literally carry it; 18/59 cite an issue in the header**

- *Change:* Every workflow's first 15 lines carry `# Origin: <issue/PR/spec/incident id> — <one clause>` or `# Origin: none — <why it exists>`. Sources: the 18 headers that already cite an issue, tags.yaml/lessons.md origins (about 16 rule-to-incident pairs, TL-103), and `git log --follow --diff-filter=A` for the rest. check-workflow-hygiene.py rule H9; register [ORIGN].
- *Negative test:* S18 fixture workflow without an Origin line rejected; `# Origin: none — utility` accepted.

**AX-13 — Image CVE scans report-only in 5 of 7 image builds**

- *Change:* Flip the CRITICAL leg to `exit-code: "1"` (keep `ignore-unfixed: true`, `severity: CRITICAL`) in the 5 workflows. Current CRITICAL-fixable findings that cannot be fixed inside the stage go to .trivyignore as `CVE-... exp:YYYY-MM-DD # <issue>` (Trivy honours `exp:`). Base-image bumps are separate PRs in their own path class.
- *Negative test:* S12: LOUD rule F2b (added to check-fail-closed.py in this PR) rejects `exit-code: "0"` on any Trivy step that sets `severity` (a gate leg, as opposed to the SARIF feed); fixture = the old build-platform-api step. A second leg rejects any .trivyignore entry without `exp:`. A real image scan is not used as the fixture because it is slow and its CVE set changes over time.

## Port list: what dkify and DK-OS v3 should take from Alchemy

- **BL-REPO-09:** Source for P3's 'guidelines vs runnable constraints' split. dkify should ship constitution.md in its scaffold (TL-037) and DK-OS/dkify adopt the S07 memory-integrity checker.
- **BL-REPO-10:** Port the plan/spec status freshness rule (docs/reference/freshness.yaml + check-freshness.py) to DK-OS and dkify.
- **BL-REPO-15:** dkify's scaffold tags.yaml should offer GATENEG, FRESH and (after S10) LOUD as generic starters with their checkers (TL-142); DK-OS should replace its 15 `[ ! -f test ] ||` guards with Alchemy-style command legs.
- **BL-HOOK-06:** principle-tags.yaml is the template for dkify's scaffold ci.yml fix (gap 2) and for DK-OS's no-op tag step: pinned image, whole tree, planted violation first.
- **BL-CI-G-01:** Port check-pr-trigger-policy.py + its job to dkify and DK-OS unchanged.
- **BL-CI-G-02:** Alchemy is the source of the rule; the checker is new and should be ported with the ruleset export pattern.
- **BL-CI-G-03:** dkify ci.yml should copy this block (it cancels main today).
- **BL-CI-G-06:** Alchemy (with DK-OS) is the reference for pinning; dkify (4/30 pinned, no Dependabot) should port dependabot.yml's actions group and this checker.
- **BL-CI-G-07:** Alchemy + DK-OS (packages/contracts/dkify/dkify-pin.json) are the sources; the pin file shape here copies DK-OS.
- **BL-CI-G-08:** Port the App-token PR pattern (assign-version.yaml:94-128) to dkify/DK-OS bots.
- **BL-CI-G-14:** Register [LOUD] as a runnable tag (S10). dkify/DK-OS should port check-fail-closed.py; DK-OS's standards 'unknown -> green' is the first consumer.
- **BL-CI-G-15:** DK-OS consumes it in warn mode; the port is flipping DK-OS to block once its classifier config is complete.
- **BL-CI-G-16:** Port check-freshness.py + freshness.yaml pattern.
- **BL-CI-G-21:** Port principle-tags.yaml as-is to DK-OS (replacing its no-op) and to dkify's scaffold ci.yml.
- **BL-CI-G-22:** Port check-gateneg-placement.py (both legs) and the [GATENEG] tag to dkify/DK-OS.
- **BL-CI-G-24:** dk_emit.py is the shared helper gap 9 asks for; port it into dkify's templates so DK-OS/dkify workflows use the same format.
- **BL-CI-G-25:** Port assign-version.yaml + ledger_check.py to repos that hand-bump versions.
- **BL-WORK-17:** Package /dk.supervisor + critics as an optional dkify pack so DK-OS/dkify can adopt the four-trigger escalation contract.
- **BL-WORK-18:** Ship with the dk.supervisor pack.
- **New in this plan, built here to be ported:**
  - `check-fail-closed.py` [LOUD] (S10)
  - `check-workflow-hygiene.py` [CIHYG] (S09)
  - `check-memory-integrity.py` [MEMSYN] (S07)
  - `dk_emit.py`/`dk_emit.sh` + `check-emissions.py` [EMIT] (S13)
  - `check-ruleset-drift.py` + `.github/rulesets/` export (S08)
  - `check-attribution.py` + commit-msg hook [ATTRB] (S16)
  - `ci_metrics.py` (S20)

  The target is dkify's scaffold templates, so the next `dkify upgrade` ships them to every repo. They are currently seeded files, so this needs a dkify change to make them generated-class. Otherwise DK-OS copies them by hand.

## Per-item detail

### BL-REPO-01 — AGENTS.md

*Tier:* minimum · *State:* **partial** · *Stage:* S03 · *Effort:* S · *Depends on:* S02 · *Arrives via:* dkify-upgrade+applied-here

- **Evidence:**
  - `dk-alchemy/AGENTS.md:1-114 (114 hand-written lines)`
  - `dk-alchemy/AGENTS.md:115 (generated block begins)`
  - `dk-alchemy/AGENTS.md:12-16 (hand text apologising for generated block naming CLAUDE.md/GEMINI.md/QWEN.md at :125)`
  - `dk-alchemy/AGENTS.md:57-60 ('hook ... blocks an edit without one' — contradicted, TL-045)`
  - `dk-alchemy/AGENTS.md:55 (cites [SECRT], undefined in tags.yaml)`
  - `dk-alchemy/AGENTS.md:3 ('platform control plane', TL-005)`
  - `dk-alchemy/AGENTS.md:71-73 ('six commands have diverged', drifted TL-147)`
- **Target:** One AGENTS.md: hand header states only true, current facts and cites only active tags; generated block from dkify 3.x (no per-agent-copy boilerplate). DK-OS v3 is the reference for adoption, dkify for the mechanism.
- **Change:** S02: upgrade re-renders the generated block (3.0 writes a CLAUDE.md pointer, so the CLAUDE/GEMINI/QWEN sentence disappears). S03 edits the hand header: (a) delete :12-16; (b) :6-10 -> 'CLAUDE.md is a one-line pointer (`@AGENTS.md`) rendered by dkify; never add content to it'; (c) :3 -> 'The infrastructure plane: K3s on Proxmox, ArgoCD GitOps ... It hosts DK's services; the agent-run control plane is DK-OS v3.'; (d) rule 3 :55 drop `[SECRT]` (keep `[NOLOG]` `[SEGMN]`); (e) rule 4 :57-62 -> 'A Claude PreToolUse hook blocks (exit 2) an edit under a .dk/specs/<feature>/ that has no plan.md; for code paths it is a reminder. The gate of record is CI (`principle-tags`).'; (f) :71-73 drop the 'six commands have diverged' clause, keep 'invoke dkify, not the Skill tool — a Skill call has no process boundary'.
- **Negative test [GATENEG]:** S07 `memory-integrity` leg M4: every `[TAG]` in the AGENTS.md hand header must exist and be active in .dk/tags.yaml. Negative fixture `.github/fixtures/memory-integrity/agents-cites-undefined.md` (cites [SECRT]) must be rejected; positive control accepted. S03 `dkify check` rejects a stale generated block.

### BL-REPO-02 — CLAUDE.md

*Tier:* minimum · *State:* **missing** · *Stage:* S03 · *Effort:* S · *Depends on:* S02 · *Arrives via:* dkify-upgrade+applied-here

- **Evidence:**
  - `dk-alchemy/AGENTS.md:6-10 (CLAUDE.md deleted at 2.0.693)`
  - `dk-alchemy/.dk/config.yaml:2-9 (`claude` deliberately absent from ai:)`
  - `dk-alchemy/.dk/manifest.json:1036 (manifest still lists deleted CLAUDE.md as merge-class)`
  - TL-014, TL-015
- **Target:** CLAUDE.md exists and is exactly the dkify 3.x pointer (`@AGENTS.md`), as in DK-OS v3. Alchemy's reason for deleting it (a drifted second copy) no longer applies because the pointer carries no content.
- **Change:** S03: add `claude` to `ai:` in .dk/config.yaml and replace the comment at :2-7 with 'claude renders CLAUDE.md as a pointer to AGENTS.md (dkify 3.x); do not add content to it'. Run `dkify context refresh`; commit the rendered CLAUDE.md. If 3.x renders anything beyond the pointer block, stop and file it on the dkify work order rather than hand-editing. CLAUDE.md is already in path-classifier ignore_paths (:378).
- **Negative test [GATENEG]:** S03 step in principle-tags.yaml: `test "$(grep -v '^<!--' CLAUDE.md | sed '/^\s*$/d')" = '@AGENTS.md'`; negative: the same assertion run on `.github/fixtures/context/claude-two-lines.md` must fail (step asserts non-zero).
- **Note:** Also re-enables Claude-rendered skills under .claude/ from the same templates; check the S03 diff for any file dkify now writes that Alchemy hand-maintains (.claude/skills/dk.* orchestrators are unlisted and untouched).

### BL-REPO-03 — .goosehints / .codex / other agent surfaces

*Tier:* standard · *State:* **partial** · *Stage:* S03 · *Effort:* S · *Depends on:* S02 · *Arrives via:* dkify-upgrade+applied-here

- **Evidence:**
  - `dk-alchemy/.goosehints:1-186 (entirely one generated block)`
  - `dk-alchemy/.dk/manifest.json (.goosehints merge-class; sha256 does NOT match the file today)`
  - `dk-alchemy/.dk/config.yaml:8-9 (ai: goose only; no .codex)`
- **Target:** Every agent surface is rendered from the same templates and byte-identical to the manifest.
- **Change:** S02 re-renders .goosehints; S03 adds `dkify check` to CI so a hand edit or stale render fails.
- **Negative test [GATENEG]:** S03: `dkify check` step, plus a planted stale byte (`printf x >> .goosehints` in the job workspace) that must make `dkify check` exit non-zero before the file is restored.

### BL-REPO-04 — .dk/memory/principles.md

*Tier:* minimum · *State:* **partial** · *Stage:* S05 · *Effort:* S · *Depends on:* S02 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.dk/memory/principles.md:6-12 (the bar)`
  - `dk-alchemy/.dk/memory/principles.md:24 ('Present the plan, wait for approval' — contradicted by /dk-auto and /dk.supervisor, TL-082)`
  - TL-167 (rule 7 'scaffold commits land alone' absent outside dkify)
- **Target:** principles.md states the bar and rules that match how autonomous modes actually run, and includes the scaffold-PR rule.
- **Change:** S05: replace :24 with 'Interactive sessions present the plan and wait for approval. Autonomous runs (/dk-auto, /dk.supervisor) proceed and escalate only on the four triggers in AGENTS.md.'; append rule '### 6. Scaffold changes land alone — commits from `dkify upgrade`/`init` contain only manifest-listed files, pass `dkify upgrade --check`, and land as their own PR.'
- **Negative test [GATENEG]:** S07 leg M7: principles.md must contain the three bar criteria and must not contain the phrase 'wait for approval' without 'Autonomous'; fixture `principles-no-autonomy.md` rejected.

### BL-REPO-05 — .dk/memory/lessons.md

*Tier:* minimum · *State:* **partial** · *Stage:* S05 · *Effort:* M · *Depends on:* S02 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.dk/memory/lessons.md (541 lines, 42 dated entries)`
  - `dk-alchemy/.dk/memory/lessons.md:5-15 (format template)`
  - grep: 29 entries carry **Root cause**, 37 carry **Tags** -> ~13 entries off-format
  - TL-012 (DK-OS 56 lines is best-in-class)
- **Target:** Every entry has Context / What happened / Root cause / Lesson / Tags; lessons already turned into a runnable tag are archived with a one-line pointer so the live file stays short (DK-OS shape).
- **Change:** S05: normalise the ~13 off-format entries (add the missing bold fields from the entry's own text; no new claims). Move entries whose lesson is now enforced by a tag or gate into `.dk/memory/lessons-archive.md`, leaving `- <date> <title> — enforced by [TAG] / <workflow>` in an 'Enforced lessons' section. Target < 300 lines.
- **Negative test [GATENEG]:** S07 leg M5: every `## YYYY-MM-DD` entry in lessons.md has the five bold fields; fixture `lessons-missing-root-cause.md` rejected, conforming fixture accepted.

### BL-REPO-06 — .dk/memory/decisions.md

*Tier:* minimum · *State:* **partial** · *Stage:* S05 · *Effort:* M · *Depends on:* S02 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.dk/memory/decisions.md:49,65,72,80,88,106,113,121 (D043 x5, D044 x3)`
  - D045 x2 (same grep)
  - `dk-alchemy/.dk/memory/decisions.md:7 (`<!-- Next ID: D076 -->`)`
  - `dk-alchemy/.dk/memory/index.md:1-8 (only a commented example)`
  - TL-011, alch-C-04
- **Target:** Decision IDs unique and CI-checked; index.md is a rendered one-line-per-decision view.
- **Change:** S05: keep the earliest-dated occurrence of each duplicated ID; renumber the other 7 (4xD043, 2xD044, 1xD045) to D076-D082 with a heading suffix '(was D043 until 2026-10, renumbered for uniqueness)'; set Next ID to D083. `git grep -n 'D04[345]'` outside decisions.md and disambiguate each citation by title (list them in the PR body). Add `.github/scripts/render-decision-index.py` (reads `^## (D\d{3})\s+—\s+(.*?)\s+—` headings, writes `- <ID> <title> — active|superseded-by:<ID>`) and commit its output as index.md.
- **Negative test [GATENEG]:** S07 legs M1 (unique IDs) and M2 (`render-decision-index.py --check` = index.md byte-equal). Fixtures: `decisions-dup.md` (two `## D001`) rejected; `index-stale.md` rejected; clean pair accepted.

### BL-REPO-07 — .dk/memory/attribution.md

*Tier:* standard · *State:* **met** · *Stage:* S02 · *Effort:* S · *Depends on:* S01 · *Arrives via:* dkify-upgrade

- **Evidence:**
  - `dk-alchemy/.dk/memory/attribution.md:1-20 (identity + fixed trailer)`
  - `dk-alchemy/.dk/manifest.json (generated-class, sha256 matches)`
- **Target:** Single statement of agent identity (dkify's). Enforcement is BL-WORK-19.
- **Change:** S02 re-renders it from 3.x. No hand change.
- **Negative test [GATENEG]:** Covered by S03 `dkify check` (stale bytes fail).

### BL-REPO-08 — .dk/memory/tags.md

*Tier:* standard · *State:* **partial** · *Stage:* S05 · *Effort:* S · *Depends on:* S02 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.dk/memory/tags.md:13-15 (header)`
  - `dk-alchemy/.dk/memory/tags.md:16-33 (hand 'Active Tags' table lists [TYPED],[VERSN],[ZVAL],[RBAC],[IDMPT],[AUDIT],[SECRT],[DRYBK],[PKI],[TESTE] — inactive or undefined in tags.yaml)`
  - `dk-alchemy/.dk/memory/tags.md:152-195 (generated block, accurate)`
  - `dk-alchemy/.dk/tags.yaml:15 ('tags.md is generated FROM this file')`
  - `dk-alchemy/.dk/manifest.json (tags.md seeded; hash differs)`
  - TL-033, TL-034, alch-C-09
- **Target:** Hand section is a short pointer that defers to the generated block (DK-OS v3 shape); ideally the whole file is generated (DKIFY-TAGSMD).
- **Change:** S05: replace :1-151 with: title; one paragraph 'The table below is generated from .dk/tags.yaml by dkify. Do not add tag tables by hand. Constraints that cannot yet be checked are guidelines and live in constitution.md §Guidelines.'; keep the Spec056 amendment as a one-line pointer to D053. Move the unregistered project tags ([WAVE], [TIER], [COUPLE]) to a new 'Guidelines (not yet runnable)' section in constitution.md, unbracketed.
- **Negative test [GATENEG]:** S07 leg M3: outside the dk:generated markers tags.md contains no table row matching `^\|\s*`\[[A-Z]{3,6}\]`; fixture `tags-hand-table.md` rejected.
- **Note:** When DKIFY-TAGSMD lands, S05's pointer is replaced by the generated file at the next R1 run.

### BL-REPO-09 — .dk/memory/constitution.md

*Tier:* advanced · *State:* **partial** · *Stage:* S05 · *Effort:* S · *Depends on:* S02 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.dk/memory/constitution.md:74 (lists 8 active tags; tags.yaml has 12 — missing GATENEG, APPCON, VERLOG, FRESH)`
  - `dk-alchemy/.dk/memory/constitution.md:70 (cites [SECRT], undefined)`
  - `dk-alchemy/.dk/memory/constitution.md:34 ('[GATENEG] as a guideline until the matching tag is active' — active since 2026-09-18, TL-161)`
  - `dk-alchemy/.dk/memory/constitution.md:37 (VERSION bump in the same commit — contradicts AGENTS.md:40 rule 1, TL-096)`
  - `dk-alchemy/.dk/memory/constitution.md:35 (two approvers on .gitops/** — unenforced, TL-135)`
  - `dk-alchemy/.dk/memory/constitution.md:11 ('platform control plane', TL-005)`
- **Target:** Alchemy is the only repo with a constitution (TL-037) and the source of the 'guidelines live here, runnable constraints live in tags.yaml' split. Target: every bracketed tag is defined and active, the active list equals tags.yaml, and no line contradicts AGENTS.md.
- **Alchemy is the source:** Source for P3's 'guidelines vs runnable constraints' split. dkify should ship constitution.md in its scaffold (TL-037) and DK-OS/dkify adopt the S07 memory-integrity checker.
- **Change:** S05: :74 -> exact list of the 12 active ids (plus MEMSYN/CIHYG/LOUD/EMIT/ATTRB/ORIGN as each later stage activates them — the S07 gate forces the update); :70 drop [SECRT] (rule stays, unbracketed); :34 -> 'A new CI gate ships with a negative fixture that proves it fails closed [GATENEG].'; :37 -> 'Ledger: every visible platform change appends `## Unreleased` to CHANGELOG.md; VERSION is assigned after merge by assign-version.yaml. PRs never touch VERSION [VERLOG].'; :35 -> '... Two approvers on `.gitops/**` (CODEOWNERS + the `gitops-approvals` check).' (true after S08; if S05 merges first, add '(enforcement lands in spec 063 S08)'); :11 -> 'infrastructure plane'. Add '## Guidelines (not yet runnable)' holding [WAVE]/[TIER]/[COUPLE] unbracketed. Bump Version 1.1.0 / Last Amendment.
- **Negative test [GATENEG]:** S07 legs M4 (bracketed tags defined+active) and M6 (active list == tags.yaml active set). Fixtures `constitution-missing-fresh.md` and `constitution-cites-secrt.md` rejected.

### BL-REPO-10 — .dk/plans/YYYY-MM-DD-<topic>.md

*Tier:* minimum · *State:* **met** · *Stage:* S02 · *Effort:* S · *Depends on:* S01 · *Arrives via:* dkify-upgrade

- **Evidence:**
  - `dk-alchemy/.dk/plans/ (90 dated plans)`
  - `dk-alchemy/.dk/memory/principles.md:18-24`
  - `dk-alchemy/.github/path-classifier.yaml:354 (stray `specs/**` entry, alch-D-17)`
  - `dk-alchemy/docs/reference/freshness.yaml:130-134 (.dk/plans excluded from the dk-state exemption, so the plan rule judges them)`
- **Target:** Plans only under .dk/plans; freshness judges them (Alchemy is the source of the plan-status freshness rule, D071).
- **Alchemy is the source:** Port the plan/spec status freshness rule (docs/reference/freshness.yaml + check-freshness.py) to DK-OS and dkify.
- **Change:** S02 removes the 2.0.0 hook's root fallbacks (plan-before-edit.sh:34-44 accepted todo.md/*.plan.md). No other change.
- **Negative test [GATENEG]:** Existing FRESH selftest (plan older than 30 days without done/superseded -> finding). S04 hook-contract asserts a root `todo.md` no longer satisfies the plan hook.

### BL-REPO-11 — .dk/specs/<NNN-feature>/{spec,plan,tasks}.md

*Tier:* standard · *State:* **met** · *Stage:* S07 · *Effort:* S · *Depends on:* S05 · *Arrives via:* n/a

- **Evidence:**
  - `dk-alchemy/.dk/specs/060-v3-tree-freshness/{spec,plan,tasks}.md`
- **Target:** As baseline.
- **Change:** None.
- **Negative test [GATENEG]:** S07 leg M8 (active spec has spec/plan/tasks).

### BL-REPO-12 — .dk/specs/<NNN-feature>/stage-status.md

*Tier:* standard · *State:* **partial** · *Stage:* S07 · *Effort:* S · *Depends on:* S05 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.dk/specs/060-v3-tree-freshness/stage-status.md:1-15 (dashboard: S1-S13 closed)`
  - `dk-alchemy/.dk/specs/060-v3-tree-freshness/stage-status.md:402-404 ('Next action: Run /dk-stage exec to start Stage 1' — stale; Stage 1 merged as 7af6b471)`
- **Target:** 'Next action' is never empty and never points at a closed stage (dkos-C-04).
- **Change:** S05: rewrite 060's Next action to the real next step (S14 traffic window / S15). S07 adds the check.
- **Negative test [GATENEG]:** S07 leg M9: for each non-archived spec with stage-status.md, `## Next action` body non-empty and does not name a stage marked ✅ in the dashboard; fixture `stage-status-stale-next.md` rejected.

### BL-REPO-13 — .dk/specs/<NNN-feature>/memory/{context,blockers,changelog}.md

*Tier:* advanced · *State:* **partial** · *Stage:* S05 · *Effort:* S · *Depends on:* S02 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.dk/specs/060-v3-tree-freshness/memory/{context,blockers,changelog}.md (present)`
  - no .gitattributes anywhere in the tree (find)
  - TL best-in-class: DK-OS .gitattributes (dkos-C-02)
- **Target:** Feature memory files merge with `merge=union` so parallel agents append without conflict.
- **Change:** S05: new root `.gitattributes`: `.dk/specs/*/memory/*.md merge=union`. Same PR: add `".gitattributes"` to `ignore_paths` in .github/path-classifier.yaml (a new root path fails the classifier closed otherwise — alch-A-03) and list it in docs/conventions/repo-layout.md (check-repo-layout.py gates that doc).
- **Negative test [GATENEG]:** S07 leg M10: `git check-attr merge -- .dk/specs/060-v3-tree-freshness/memory/context.md` prints `union`; negative: run the leg in a temp repo copy without .gitattributes and assert failure.
- **Note:** Port from DK-OS v3.

### BL-REPO-14 — .dk/plans/work-orders/

*Tier:* advanced · *State:* **missing** · *Stage:* S00 · *Effort:* S · *Depends on:* — · *Arrives via:* applied-here

- **Evidence:**
  - no .dk/plans/work-orders/ directory (ls .dk/plans)
  - glossary 'Work order' (DK-OS example 2026-09-24-dkify-split-and-enrolment.md)
- **Target:** Cross-repo asks are files under .dk/plans/work-orders/ with To/From and Today/Ask/Acceptance items.
- **Change:** S00: create .dk/plans/work-orders/README.md (format copied from DK-OS) and two work orders: to dkify (DKIFY-HOOKFIX, -ANNOT, -SPEND, -ATTR, -TAGSMD) and to DK-OS (DKOS-WO1).
- **Negative test [GATENEG]:** Existing FRESH plan rule: a work order without a live `**Status**:` header is a finding (add fixture `.github/fixtures/freshness/work-order-no-status.md` in S07).
- **Note:** Port from DK-OS v3.

### BL-REPO-15 — .dk/tags.yaml

*Tier:* minimum · *State:* **met** · *Stage:* S06 · *Effort:* S · *Depends on:* S02 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.dk/tags.yaml:1-17 (enforce[] rule; refused at load)`
  - `dk-alchemy/.dk/tags.yaml:19-470 (15 tags, 12 active, all severity error)`
  - `dk-alchemy/.github/workflows/principle-tags.yaml:49-80 (CI runs them)`
  - TL-022, TL-027, TL-044
- **Target:** Alchemy is best-in-class for P3 (TL-023/044). Target unchanged; later stages add MEMSYN, CIHYG, LOUD, EMIT, ATTRB, ORIGN, each activated in the commit that makes it green.
- **Alchemy is the source:** dkify's scaffold tags.yaml should offer GATENEG, FRESH and (after S10) LOUD as generic starters with their checkers (TL-142); DK-OS should replace its 15 `[ ! -f test ] ||` guards with Alchemy-style command legs.
- **Change:** S06 honesty edits (VERLOG, SPEND); tag additions ride their stages.
- **Negative test [GATENEG]:** Existing planted-NOLOG step; each new tag's own --selftest.

### BL-REPO-16 — .dk/gates.yaml

*Tier:* standard · *State:* **partial** · *Stage:* S06 · *Effort:* S · *Depends on:* S02 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.dk/gates.yaml:32-35 (tags gate enumerates 10 tags; omits APPCON and FRESH)`
  - `dk-alchemy/.dk/gates.yaml:21-30 (ruff/mypy diff-scoped by design)`
  - no forbid_output on any gate
- **Target:** Per-task gates run every active tag (no hand list to drift) and refuse vacuous output.
- **Change:** S06: tags gate -> `command: "dkify tag check --changed --severity error --quiet"`, keep `must_exit: 0`, `timeout_s: 180`; add `forbid_output: ["no active tags", "0 checks"]` (confirm the exact dkify 3.x zero-check wording in the PR and quote it in a comment). Leave ruff/mypy as is (their header explains B004).
- **Negative test [GATENEG]:** S07 leg M11: gates.yaml `tags` gate must not contain `--tag` (or its --tag set must equal the active set); fixture `gates-enumerated.yaml` rejected.

### BL-REPO-17 — .dk/models.yaml

*Tier:* standard · *State:* **partial** · *Stage:* S06 · *Effort:* S · *Depends on:* S02 · *Arrives via:* dkify-upgrade+applied-here

- **Evidence:**
  - `dk-alchemy/.dk/models.yaml:22-30 (pre-3.0 aliases impl-premium/impl-mid/docs-cheap)`
  - `dk-alchemy/.dk/models.yaml:26-29 (columns for retired agents cursor/gemini/qwen)`
  - TL-087, TL-170
- **Target:** 3.0 lanes fast/docs/mid/premium/judge mapped for claude, codex, goose only.
- **Change:** S02: `dkify upgrade` runs config/lane_migrate.py (renames aliases in models.yaml and `[model:...]` markers). S06: delete the cursor/gemini/qwen columns by hand (seeded file).
- **Negative test [GATENEG]:** S07 leg M12: no `impl-premium|impl-mid|docs-cheap|bulk-mechanical` in .dk/models.yaml or non-archived .dk/specs/*/tasks.md; no model column outside {claude, codex, goose}; fixture rejected.

### BL-REPO-18 — .claude/settings.json

*Tier:* minimum · *State:* **partial** · *Stage:* S02 · *Effort:* S · *Depends on:* S01 · *Arrives via:* dkify-upgrade

- **Evidence:**
  - `dk-alchemy/.claude/settings.json:3-13 (PreToolUse Edit|Write -> plan-before-edit only)`
  - `dk-alchemy/.claude/settings.json:14-33 (SessionStart: mesh + distributor briefs)`
  - `dk-alchemy/.claude/settings.json:34-44 (PostToolUse tag-check)`
  - no cross-repo-edit, session-name or SessionEnd (TL-040, TL-049)
- **Target:** The 3.x hook set wired exactly as the hook contract (dkify is the reference, TL-040).
- **Change:** S02: upgrade merges the 3.x hooks block (file is merge-class and untouched, sha matches manifest). Keep the distributor-status-brief SessionStart entry. S03 adds a hand `permissions.deny` block (see BL-WORK-15).
- **Negative test [GATENEG]:** S04 hook-contract leg H-S: `jq` asserts PreToolUse{plan-before-edit, cross-repo-edit}, PostToolUse{tag-check}, SessionStart{session-name, mesh-status-brief}, SessionEnd{session-end}; fixture settings without SessionEnd rejected.

### BL-REPO-19 — .dk/manifest.json

*Tier:* standard · *State:* **partial** · *Stage:* S03 · *Effort:* S · *Depends on:* S02 · *Arrives via:* dkify-upgrade+applied-here

- **Evidence:**
  - `dk-alchemy/.dk/manifest.json:2 (dkify_version 2.5.1; 142 entries 125/13/4)`
  - `dk-alchemy/.dk/manifest.json:1036 (lists deleted CLAUDE.md; tombstones [])`
  - .goosehints hash mismatch vs manifest
  - no workflow runs `dkify check` (grep .github/workflows)
- **Target:** Manifest true to the tree; CI fails on stale generated bytes.
- **Change:** S02 refreshes the manifest; S03 re-creates CLAUDE.md so the entry is true; S03 adds to principle-tags.yaml after the tag check: `dkify check` (fails on STALE) and `dkify upgrade --check | grep -q 'Up to date'`.
- **Negative test [GATENEG]:** S03: planted stale byte in a generated file (copy of .claude/hooks/tag-check.sh modified in the workspace) -> `dkify check` must exit non-zero; restore -> 0.

### BL-REPO-20 — Scaffold/install commits contain only scaffold-owned files and land as their own PR (dkify principle 7).

*Tier:* standard · *State:* **partial** · *Stage:* S09 · *Effort:* M · *Depends on:* S08, S02 · *Arrives via:* applied-here

- **Evidence:**
  - TL-167 (rule 7 only in dkify principles)
  - no CI check in any repo
- **Target:** Scaffold/install commits contain only scaffold-owned files and land as their own PR — mechanically checked.
- **Change:** S02 is executed as the model scaffold PR. S05 adds the principle. S09 rule H8 `scaffold-purity`: if a PR changes any manifest entry of class `generated`, every changed path must be a manifest entry, `.dk/manifest.json` or `.dk/config.yaml`; else ::error 'split: scaffold files land alone (principle 6)'. A hand edit to a generated file in a normal PR also trips it (desired).
- **Negative test [GATENEG]:** S09 fixtures: changed-path lists `mixed.txt` (generated hook + src file) rejected, `pure.txt` accepted.
- **Note:** Port the checker to dkify's scaffold CI template.

### BL-REPO-21 — Put .dk/memory under the freshness gate (Alchemy exempts it today, alch-C-05).

*Tier:* standard · *State:* **missing** · *Stage:* S07 · *Effort:* M · *Depends on:* S05 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/docs/reference/freshness.yaml:130-134 (`dk-state`: signal none, include .dk/**, exclude specs/plans)`
  - `dk-alchemy/.dk/memory/progress.md:5 (last written 2026-08-26)`
  - `dk-alchemy/.dk/memory/issue-label-system.md:7 (2026-05-15 snapshot contradicting the classifier, alch-A-11)`
  - TL-011, alch-C-05
- **Target:** Every .dk/memory file is judged by a freshness rule: append-only logs by index/format sync (S07), everything else by a date budget or a live Status header.
- **Change:** S05 first fixes the stale files (progress.md -> `**Status**: idle — /dk.drive has no backlog; last checkpoint 2026-08-26` + date; issue-label-system.md -> `**Status**: superseded by .github/labels.yml (S17) and .github/path-classifier.yaml`). S07: add rule `dk-memory` before `dk-state` in freshness.yaml: include `.dk/memory/**`, exclude `decisions.md`, `lessons*.md`, `index.md` (covered by MEMSYN); signal `date` with a 90-day budget read from `**Last reviewed**: YYYY-MM-DD` or a `**Status**: superseded|idle` header.
- **Negative test [GATENEG]:** S07: freshness selftest fixture `.github/fixtures/freshness/dk-memory/stale.md` (Last reviewed 120 days ago, no Status) must be a finding; fresh control passes; baseline unchanged or shrinking.

### BL-REPO-22 — .dk/** except .dk/*.sqlite, raw run logs, .venv

*Tier:* standard · *State:* **met** · *Stage:* S07 · *Effort:* S · *Depends on:* S05 · *Arrives via:* n/a

- **Evidence:**
  - `dk-alchemy/.gitignore:67-68,77,121-127 (.dk/runs/, .dk/telemetry/, .dk/.venv/, .dk/dkify.sqlite*)`
- **Target:** As baseline.
- **Change:** None.
- **Negative test [GATENEG]:** S07 leg M13: `git ls-files .dk | grep -E '\.sqlite|/runs/|\.venv/'` is empty; fixture list with a sqlite path rejected.

### BL-HOOK-01 — An edit under .dk/specs/<feature>/ needs that feature's plan.md; pre-plan artifacts (spec.md, clarify output, plan.md) are exempt.

*Tier:* minimum · *State:* **missing** · *Stage:* S04 · *Effort:* S · *Depends on:* S02, DKIFY-HOOKFIX · *Arrives via:* dkify-upgrade

- **Evidence:**
  - `dk-alchemy/.claude/hooks/plan-before-edit.sh:4-5 (`cat > /dev/null` — discards the path)`
  - `dk-alchemy/.claude/hooks/plan-before-edit.sh:10-44 (any plan anywhere, incl. root todo.md/*.plan.md)`
  - `dk-alchemy/.claude/hooks/plan-before-edit.sh:56 (exit 1: non-blocking)`
  - `dk-alchemy/.claude/settings.json:5 (matcher Edit|Write)`
  - .dk/plans holds 90 files -> the hook can never fire (TL-081)
  - `dk-alchemy/.dk/manifest.json (generated, version 2.0.0, untouched)`
- **Target:** dkify 3.x feature-scoped hook, exit 2, code paths scoped to the active feature via stage-status.md (hook-contract fix). dkify is the source.
- **Change:** S02 (with DKIFY-HOOKFIX in the release): upgrade overwrites the untouched 2.0.0 file. No local edits — the fix belongs upstream (AGENTS.md:15-16 says the same).
- **Negative test [GATENEG]:** S04 hook-contract cases: (1) payload `{"tool_input":{"file_path":"$PWD/.dk/specs/999-fixture/tasks.md"}}` with no plan -> exit 2 and stderr contains `plan.md`; (2) same with `.dk/specs/999-fixture/plan.md` present -> 0; (3) `spec.md` -> 0; (4) root `todo.md` present does not satisfy (1). Commit 1 of the PR runs the cases against the 2.0.0 hook copy in fixtures and must show red.

### BL-HOOK-02 — Warn when a write lands outside the session's project; a hook cannot judge whether that is instrumental or a new mandate.

*Tier:* standard · *State:* **missing** · *Stage:* S04 · *Effort:* S · *Depends on:* S02 · *Arrives via:* dkify-upgrade

- **Evidence:**
  - TL-040 (Alchemy has no cross-repo-edit hook)
  - `dk-alchemy/.claude/settings.json:3-13`
- **Target:** Warn-only cross-repo hook from dkify 3.x.
- **Change:** S02 upgrade adds it.
- **Negative test [GATENEG]:** S04: payload with file_path `/tmp/elsewhere/x.py` -> exit 0 and stderr non-empty mentioning the project; in-repo path -> exit 0 and empty stderr.

### BL-HOOK-03 — Run `dkify tag check --changed --severity error`; on failure tell the agent to fix the violation or change the tag, never to switch it off.

*Tier:* minimum · *State:* **partial** · *Stage:* S04 · *Effort:* S · *Depends on:* S02, DKIFY-HOOKFIX · *Arrives via:* dkify-upgrade

- **Evidence:**
  - `dk-alchemy/.claude/hooks/tag-check.sh:4-16 (honest header)`
  - `dk-alchemy/.claude/hooks/tag-check.sh:28-29 ('do not switch a tag off')`
  - `dk-alchemy/.claude/hooks/tag-check.sh:19-20 (exit 0 when dkify or tags.yaml absent)`
  - `dk-alchemy/.claude/hooks/tag-check.sh:30 (exit 1)`
  - alch-B-01, alch-B-03
- **Target:** exit 2 on violation (stderr reaches the agent); exit 2 with 'dkify not installed' instead of 0.
- **Change:** S02 with DKIFY-HOOKFIX.
- **Negative test [GATENEG]:** S04: plant `src/__plant__.py` with a NOLOG violation (git-add it so --changed sees it) -> exit 2, stderr contains 'do not switch a tag off'; PATH without dkify -> exit 2, stderr contains 'not installed'; clean tree -> 0.

### BL-HOOK-04 — Name the session for its mandate (<org>/[<program>/]<project>/<focus>); append spawn to ~/.dk/sessions.jsonl; brief cross-repo status.

*Tier:* standard · *State:* **partial** · *Stage:* S04 · *Effort:* S · *Depends on:* S02 · *Arrives via:* dkify-upgrade

- **Evidence:**
  - `dk-alchemy/.claude/settings.json:14-33 (mesh + distributor briefs; no session-name.sh)`
  - `dk-alchemy/AGENTS.md:245-290 (naming grammar is documented)`
- **Target:** SessionStart names the session and appends to ~/.dk/sessions.jsonl.
- **Change:** S02 upgrade adds session-name.sh (keep the distributor brief).
- **Negative test [GATENEG]:** S04: run session-name.sh with `{"session_id":"t-1"}` and HOME=$(mktemp -d) -> $HOME/.dk/sessions.jsonl gains one line with `t-1`.

### BL-HOOK-05 — The harness, not the agent, records session close (P7). Alchemy defines no SessionEnd hook today (alch-B-06).

*Tier:* standard · *State:* **missing** · *Stage:* S04 · *Effort:* S · *Depends on:* S02 · *Arrives via:* dkify-upgrade

- **Evidence:**
  - `dk-alchemy/.claude/settings.json:1-46 (no SessionEnd)`
  - `dk-alchemy/AGENTS.md:283-284 ('only the SessionEnd hook can observe' close)`
  - TL-049, TL-074, alch-B-06
- **Target:** SessionEnd hook records close (P7: the harness, not the agent).
- **Change:** S02 upgrade adds session-end.sh + SessionEnd wiring.
- **Negative test [GATENEG]:** S04: settings has SessionEnd -> session-end.sh; running it with `{"session_id":"t-1"}` after the session-name case appends a close record for t-1; missing session_id -> exit 0 and no write.

### BL-HOOK-06 — sed -i / shell writes bypass Edit|Write matchers -> CI tag check over the whole tree

*Tier:* standard · *State:* **met** · *Stage:* S01 · *Effort:* S · *Depends on:* S00, DKIFY-RC3-IMAGE · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.github/workflows/principle-tags.yaml:17-21 (PR unfiltered + push main)`
  - `dk-alchemy/.github/workflows/principle-tags.yaml:63 (whole tree)`
  - `dk-alchemy/.github/workflows/principle-tags.yaml:65-80 (planted NOLOG)`
  - TL-044
- **Target:** Alchemy is the only live CI twin (source).
- **Alchemy is the source:** principle-tags.yaml is the template for dkify's scaffold ci.yml fix (gap 2) and for DK-OS's no-op tag step: pinned image, whole tree, planted violation first.
- **Change:** S01 refreshes the pin; no other change.
- **Negative test [GATENEG]:** Existing planted-NOLOG step.

### BL-HOOK-07 — Codex and Goose have no hooks -> same CI gates apply to every PR regardless of author

*Tier:* standard · *State:* **met** · *Stage:* - · *Effort:* S · *Depends on:* — · *Arrives via:* n/a

- **Evidence:**
  - `dk-alchemy/.dk/config.yaml:8-9 (goose only)`
  - `dk-alchemy/AGENTS.md:243 ('goose cannot enforce it')`
  - principle-tags, path-classifier, ci-trigger-policy run on every PR regardless of author
- **Target:** As baseline.
- **Change:** None.
- **Negative test [GATENEG]:** n/a (CI gates are author-agnostic by construction).

### BL-HOOK-08 — hooks exit 0 when dkify is missing -> CI runs dkify from a pinned image

*Tier:* standard · *State:* **partial** · *Stage:* S01 · *Effort:* S · *Depends on:* S00, DKIFY-RC3-IMAGE · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.github/workflows/principle-tags.yaml:55 (PIN=4dc5757..., dkify 2026-09-10)`
  - `dk-alchemy/.github/workflows/principle-tags.yaml:58 (image by tag, not digest)`
  - TL-093 (17 days and a major version behind rc3)
- **Target:** CI runs the version of record from a digest-pinned image.
- **Change:** S01: replace :55-58 with `IMAGE="ghcr.io/data-kinetic/dkify@sha256:<digest>"  # dkify 3.0.0rc3 abe65074`; create `.github/dkify-pin.json` `{"version":"3.0.0rc3","commit":"abe65074b6e2a94ac4a26f82c5cdaa01082a558e","digest":"sha256:..."}`; read IMAGE from it with `jq`.
- **Negative test [GATENEG]:** S01 step: `test "$(dkify --version | awk '{print $NF}')" = "$(jq -r .version .github/dkify-pin.json)"`; S09 rule H6 rejects any `ghcr.io/data-kinetic/dkify:` reference without `@sha256:` (fixture).

### BL-HOOK-09 — Hooks are plain bash, read the JSON payload from stdin, and never discard it (the old hook `cat > /dev/null`-ed the path it needed).

*Tier:* standard · *State:* **partial** · *Stage:* S04 · *Effort:* S · *Depends on:* S02 · *Arrives via:* dkify-upgrade

- **Evidence:**
  - `dk-alchemy/.claude/hooks/plan-before-edit.sh:4-5 (`cat > /dev/null`)`
  - TL-050
- **Target:** Hooks read stdin and keep the payload.
- **Change:** S02 upgrade replaces the hook.
- **Negative test [GATENEG]:** S04 leg: `grep -l 'cat > /dev/null' .claude/hooks/*.sh` must be empty; fixture hook containing it rejected.

### BL-HOOK-10 — Each hook's header states what it cannot catch.

*Tier:* standard · *State:* **partial** · *Stage:* S04 · *Effort:* S · *Depends on:* S02 · *Arrives via:* dkify-upgrade

- **Evidence:**
  - `dk-alchemy/.claude/hooks/tag-check.sh:1-16 (states its gap)`
  - `dk-alchemy/.claude/hooks/plan-before-edit.sh:1-6 (2.0.0, no limits stated)`
  - TL-041
- **Target:** Every hook header states what it cannot catch.
- **Change:** S02 upgrade (3.x headers carry 'HONEST LIMIT').
- **Negative test [GATENEG]:** S04 leg: each .claude/hooks/*.sh has a line matching `(?i)honest limit|cannot catch|does not catch|walks straight past` in its first 40 lines; fixture without it rejected.

### BL-HOOK-11 — Tests assert the blocking exit code (today tests pin 1 — change to 2).

*Tier:* standard · *State:* **missing** · *Stage:* S04 · *Effort:* M · *Depends on:* S03, DKIFY-HOOKFIX · *Arrives via:* applied-here

- **Evidence:**
  - no test in the repo exercises .claude/hooks/* (grep)
  - dkify's own tests pin exit 1 (gap 1)
- **Target:** Tests assert exit 2 for every blocking case, in this repo's CI, pre-merge.
- **Change:** S04: `.github/scripts/test-hook-contract.sh` (cases listed under HOOK-01..05/09/10) + job `hook-contract` in ci-trigger-policy.yaml (unfiltered PR, 5-minute timeout, standard concurrency, step summary via S13 helper once available). Tag the job [GATENEG].
- **Negative test [GATENEG]:** The job is its own negative test: first commit points it at `.github/fixtures/hook-contract/legacy-hooks/` (the 2.0.0/2.5.1 hooks) and must be red; second commit points it at `.claude/hooks/` and must be green. GATENEG placement check accepts it (pull_request).
- **Note:** Port to dkify's scaffold as a generated test so every repo carries the hook CI twin.

### BL-CI-G-01 — A pull_request trigger is never restricted by base branch.

*Tier:* minimum · *State:* **met** · *Stage:* S10 · *Effort:* S · *Depends on:* S09 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.github/workflows/ci-trigger-policy.yaml:1-9 (origin #1144)`
  - `dk-alchemy/.github/scripts/check-pr-trigger-policy.py`
  - TL-051, TL-052
- **Target:** Alchemy is the source (self-applied, with selftest).
- **Alchemy is the source:** Port check-pr-trigger-policy.py + its job to dkify and DK-OS unchanged.
- **Change:** S10 fixes the checker's vacuous pass on an empty glob (check-pr-trigger-policy.py:54-55 -> exit 2).
- **Negative test [GATENEG]:** Existing selftest + S10 empty-glob fixture must exit 2.

### BL-CI-G-02 — Workflows that provide a required check carry no `paths:` filter; never rename them (add jobs instead).

*Tier:* minimum · *State:* **partial** · *Stage:* S09 · *Effort:* M · *Depends on:* S08 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.github/workflows/codeql.yml:6-14`
  - `dk-alchemy/.github/workflows/yaml-lint.yaml:3-8`
  - `dk-alchemy/.github/workflows/security-scan.yaml:15-25 (header convention only)`
  - `dk-alchemy/.github/workflows/grafana-folder-validation.yaml:17 (never rename)`
  - alch-A-05, alch-CI-03 (no checker)
- **Target:** Mechanically: every required context has exactly one provider, whose PR trigger has no paths/paths-ignore/branches.
- **Alchemy is the source:** Alchemy is the source of the rule; the checker is new and should be ported with the ruleset export pattern.
- **Change:** S09 rule H5 in check-workflow-hygiene.py: read contexts from `.github/rulesets/protect-main.json` (S08); map each to `name:` of a job (or `jobs.<id>.name`) in a workflow; fail if none (renamed provider), more than one, or if the provider's `pull_request` has `paths`, `paths-ignore` or `branches`.
- **Negative test [GATENEG]:** S09 fixtures: provider for `lint` with `paths:` rejected; ruleset naming `lint-renamed` with no provider rejected; clean accepted.

### BL-CI-G-03 — group: ${{ github.workflow }}-${{ github.ref }}; cancel-in-progress only for pull_request. Never cancel main/schedule — a cancelled main run reads as verified.

*Tier:* minimum · *State:* **partial** · *Stage:* S09 · *Effort:* S · *Depends on:* S08 · *Arrives via:* applied-here

- **Evidence:**
  - 50/59 workflows carry the standard block (catalogue)
  - missing on non-reusable: argocd-sync-check, enrollment-audit, grafana-dashboards, postgres-restore-test (the 5 workflow_call callees are n/a)
  - `dk-alchemy/.github/workflows/ci-trigger-policy.yaml:26-31 (the convention)`
  - TL-140 (Alchemy best: never cancels main)
- **Target:** Standard block everywhere a workflow can be triggered directly; never cancel push/schedule.
- **Alchemy is the source:** dkify ci.yml should copy this block (it cancels main today).
- **Change:** S09: add to the 4 workflows `concurrency: {group: ${{ github.workflow }}-${{ github.ref }}, cancel-in-progress: ${{ github.event_name == 'pull_request' }}}` (postgres-restore-test and argocd-sync-check: `cancel-in-progress: false`). Rule H3: a non-reusable workflow must have a concurrency block and `cancel-in-progress` must be `false` or exactly the PR-only expression if it has push/schedule triggers.
- **Negative test [GATENEG]:** S09 fixture: push:main workflow with `cancel-in-progress: true` rejected; missing block rejected.

### BL-CI-G-04 — timeout-minutes on every job

*Tier:* minimum · *State:* **met** · *Stage:* S09 · *Effort:* S · *Depends on:* S08 · *Arrives via:* applied-here

- **Evidence:**
  - parsed all 59: every job without `uses:` has timeout-minutes (self-enrollment-check's only job calls a reusable, where timeout-minutes is not allowed)
  - ci-dk-alchemy-07 (sweep 9fd1d0e1)
- **Target:** As baseline (Alchemy source for P10 cost controls).
- **Change:** S09 rule H2 keeps it true.
- **Negative test [GATENEG]:** S09 fixture: job without timeout-minutes rejected; reusable-calling job exempt.

### BL-CI-G-05 — top-level permissions: contents: read; widen per job

*Tier:* minimum · *State:* **missing** · *Stage:* S09 · *Effort:* M · *Depends on:* S08 · *Arrives via:* applied-here

- **Evidence:**
  - 14/59 lack top-level permissions: argocd-sync-check, build-ddns, build-observability, build-platform-api, build-probe, consumer-coupling-check, error-docs-lint, grafana-dashboards, kubeconform, kustomize-validate, kyverno-policy-check, lint-node-config, postgres-restore-test, yaml-lint
  - TL-141
- **Target:** Top-level `permissions: contents: read` on all 59; widen per job only.
- **Change:** S09: add top-level `permissions: {contents: read}` to the 14. Per-job widening, from each file's steps: build-ddns/build-platform-api/build-probe push jobs `packages: write`; SARIF-uploading jobs `security-events: write` + `actions: read`; build-observability publish job `id-token: write` only if it uses npm provenance (check the step); others read-only. Rule H1: top-level `permissions` present and not `write-all`.
- **Negative test [GATENEG]:** S09 fixtures: workflow without top-level permissions rejected; `permissions: write-all` rejected. Each widened workflow must go green on the S09 PR (proves no job lost a needed scope).

### BL-CI-G-06 — Third-party actions pinned by full SHA + version comment; grouped Dependabot

*Tier:* minimum · *State:* **partial** · *Stage:* S09 · *Effort:* S · *Depends on:* S08 · *Arrives via:* applied-here

- **Evidence:**
  - codeql-action/{init,analyze,upload-sarif}@v4 — 9 uses: codeql.yml:45,50; security-scan.yaml:76,109; build-alert-series-sweep.yaml:84; build-grafana-github-webhook.yaml:125; build-litellm-database.yaml:96; build-platform-api.yaml:151; build-postgres-rag-age.yaml:110
  - `dk-alchemy/.github/dependabot.yml:56-65 (grouped github-actions updates — met)`
  - `dk-alchemy/.github/workflows/security-scan.yaml:53,68 (trufflehog '# main', trivy-action '# master': SHA of a branch)`
  - alch-CI-03 (C8 enforced for consumers, not self-applied)
- **Target:** Every third-party action pinned by full SHA with a release-version comment; grouped Dependabot (present).
- **Alchemy is the source:** Alchemy (with DK-OS) is the reference for pinning; dkify (4/30 pinned, no Dependabot) should port dependabot.yml's actions group and this checker.
- **Change:** S09: pin the 9 codeql-action uses to the SHA of the current v4 release tag with `# v4.x.y`; re-pin trufflehog and trivy-action to release-tag SHAs with version comments. Rule H4 = self-apply check-scaffold-conformance.py's C8 rule to .github/workflows (import its function rather than copy).
- **Negative test [GATENEG]:** S09 fixtures: `uses: foo/bar@v1` rejected; SHA without version comment rejected; `./.github/workflows/x.yaml` and `docker://...@sha256:` accepted.

### BL-CI-G-07 — Org tooling consumed as a pinned image digest, never a moving tag

*Tier:* standard · *State:* **partial** · *Stage:* S01 · *Effort:* S · *Depends on:* DKIFY-RC3-IMAGE · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.github/workflows/principle-tags.yaml:9-11,55-58 (dkify pulled as ghcr.io/data-kinetic/dkify:<commit sha> — immutable by convention, not a digest)`
  - TL-092
- **Target:** Org tooling by digest; version recorded in one place.
- **Alchemy is the source:** Alchemy + DK-OS (packages/contracts/dkify/dkify-pin.json) are the sources; the pin file shape here copies DK-OS.
- **Change:** S01 (see BL-HOOK-08): digest + .github/dkify-pin.json.
- **Negative test [GATENEG]:** S09 rule H6 fixture: `ghcr.io/data-kinetic/dkify:abc` rejected, `@sha256:` accepted.

### BL-CI-G-08 — Bot PRs opened with a GitHub App token (GITHUB_TOKEN PRs trigger no checks)

*Tier:* standard · *State:* **met** · *Stage:* S09 · *Effort:* S · *Depends on:* S08 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.github/workflows/open-gitops-pr.yaml:4-6`
  - `dk-alchemy/.github/workflows/assign-version.yaml:27-35`
  - freshness-weekly App token (alch-CI-07)
  - TL-099, TL-125
- **Target:** Alchemy is the source.
- **Alchemy is the source:** Port the App-token PR pattern (assign-version.yaml:94-128) to dkify/DK-OS bots.
- **Change:** S09 rule H7 keeps it true.
- **Negative test [GATENEG]:** S09 fixture: a workflow that runs `gh pr create` with `GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}` rejected.

### BL-CI-G-09 — `|| true` on a gating command (Alchemy lint: yamllint || true, then grep 'error')

*Tier:* minimum · *State:* **missing** · *Stage:* S10 · *Effort:* S · *Depends on:* S09 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.github/workflows/yaml-lint.yaml:59 (`yamllint -f colored k8s/ grafana/ || true`)`
  - `dk-alchemy/.github/workflows/yaml-lint.yaml:62 (verdict = grep -c 'error')`
  - REQ context `lint`; TL-060
- **Target:** Required lint fails on yamllint's own exit code and annotates file/line.
- **Change:** S10: move the heredoc config (:31-54) to `.github/yamllint.yaml`; pin `pip install yamllint==<current>`; replace :56-73 with a selftest step then `yamllint -c .github/yamllint.yaml -f github k8s/ grafana/` (exit 1 on any error; `-f github` gives ::error file=,line= annotations — also P6). Keep the job name `lint` (required context).
- **Negative test [GATENEG]:** S10 selftest step first: `yamllint -c .github/yamllint.yaml .github/fixtures/yamllint/bad.yaml` (duplicate key) must exit 1 and good.yaml exit 0. LOUD checker (check-fail-closed.py rule F1) rejects `|| true` on a gating line; fixture copy of the old step rejected.

### BL-CI-G-10 — continue-on-error / soft_fail on a required leg

*Tier:* minimum · *State:* **missing** · *Stage:* S10 · *Effort:* M · *Depends on:* S09, S08 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.github/workflows/security-scan.yaml:54 (TruffleHog continue-on-error)`
  - `dk-alchemy/.github/workflows/security-scan.yaml:105 (Checkov soft_fail, 278 findings)`
  - `dk-alchemy/.github/workflows/security-scan.yaml:67-74 (Trivy SARIF leg exit-code 0; the :81-90 CRITICAL leg blocks)`
  - REQ contexts `Scan for secrets`, `Infrastructure policy check`; TL-061, alch-CI-06
- **Target:** No required leg can be soft: TruffleHog verified secrets fail; Checkov fails on NEW findings against a committed, shrink-only baseline.
- **Change:** S10: delete `continue-on-error: true` at :54 (it already runs `--only-verified`). Checkov: generate `.github/checkov/baseline.json` from main (`checkov -d k8s/ --framework kubernetes --skip-check CKV_K8S_21,CKV_K8S_22,CKV_K8S_28,CKV_K8S_43 --create-baseline`), set `baseline: .github/checkov/baseline.json` and remove `soft_fail`. Add a step that fails if the baseline's finding count grew vs main (shrink-only, same rule as FRESH). The Trivy SARIF leg stays report-only and is listed in `.github/fail-closed-allowlist.yaml` with reason 'SARIF feed; CRITICAL leg :81-90 is the gate' and expiry tied to #912.
- **Negative test [GATENEG]:** S10 selftests: `.github/fixtures/checkov/new-violation/deploy.yaml` (privileged: true, not in baseline) must fail Checkov-with-baseline; LOUD rule F2 rejects `continue-on-error: true` / `soft_fail: true` on any job that supplies a required context (reads the S08 export); fixture copies of the old steps rejected.

### BL-CI-G-11 — exit 0 when the checking tool is missing (dkify scaffold ci.yml template — ships to every repo)

*Tier:* minimum · *State:* **partial** · *Stage:* S10 · *Effort:* M · *Depends on:* S09, DKOS-WO1, DKIFY-HOOKFIX · *Arrives via:* dkify-upgrade+applied-here

- **Evidence:**
  - `dk-alchemy/.claude/hooks/tag-check.sh:19 (exit 0 when dkify missing)`
  - `dk-alchemy/.github/workflows/consumer-standards-check.yaml:24,243 (missing token -> verdict unknown -> green; inherited by DK-OS)`
  - `dk-alchemy/.github/workflows/principle-tags.yaml:54 (`set -euo pipefail`: missing image fails — met)`
  - alch-CI-08, ci-emissions S22-S23
- **Target:** A missing checking tool or credential never yields green on an automatic trigger.
- **Change:** Hook: S02 with DKIFY-HOOKFIX. Reusable: S10 adds `inputs.on-unknown` (`fail`|`warn`) to consumer-standards-check.yaml and consumer-enrollment-check.yaml; `fail` exits 1 with `::error title=[LOUD]::verdict unknown — no checkout token; fix: grant ...`. Default `warn` until DKOS-WO1 pins the reusables by SHA, then default flips to `fail` in the same S10 PR if WO1 is done, else in a follow-up tracked in stage-status.
- **Negative test [GATENEG]:** S10 fixture caller workflow invoking the reusable with no token and `on-unknown: fail` must go red (run via `act`-free script test of the verdict function with an empty token); LOUD rule F3.

### BL-CI-G-12 — treating 'zero suites/checks ran' as success (DK-OS make test: 'all 0 suites passed')

*Tier:* minimum · *State:* **partial** · *Stage:* S10 · *Effort:* M · *Depends on:* S09 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.github/scripts/check-pr-trigger-policy.py:54-55 (WARN + return 0 on empty glob)`
  - `dk-alchemy/.github/workflows/promotion-lint.yaml:~113 ('No services enrolled - skipping')`
  - `dk-alchemy/.github/workflows/argocd-sync-check.yaml:~140-149 (Unknown not failing; zero apps -> PASS)`
  - `dk-alchemy/.github/workflows/kyverno-policy-check.yaml:~406-411 (no rendered manifests -> skip)`
  - ci-dk-alchemy-08, ci-emissions S20/S24/S26/S28
- **Target:** Zero items evaluated is a failure (exit 2 'cannot evaluate'), except where the empty state is itself declared and printed.
- **Change:** S10: check-pr-trigger-policy.py:54-55 -> print `::error` and return 2; argocd-sync-check: `apps == 0` -> fail, `Unknown` sync -> fail on push; kyverno: overlay that fails to render -> fail (kustomize-validate already builds them, so this is a real regression signal); promotion-lint: pass on zero enrollments only when docs/staging-enrollment-registry.yaml has `pilot: false` explicitly, and print `::notice title=[LOUD]::0 services enrolled (declared)`.
- **Negative test [GATENEG]:** Each script/step gets an empty-input fixture that must exit non-zero (selftest). LOUD rule F4: a `.github/scripts/check-*.py` without an empty-input case in its --selftest is listed as a finding (ratchet via allowlist).

### BL-CI-G-13 — test-guarded checks `[ ! -f <test> ] || …` that pass when the test is deleted

*Tier:* minimum · *State:* **met** · *Stage:* S10 · *Effort:* S · *Depends on:* S09 · *Arrives via:* applied-here

- **Evidence:**
  - `grep -n '\[ ! -f' .dk/tags.yaml` -> none
- **Target:** As baseline (DK-OS has 15 such guards; Alchemy none).
- **Change:** S10 LOUD rule F5 keeps it true: a tags.yaml command leg matching `\[ ! -f .* \] \|\|` is rejected.
- **Negative test [GATENEG]:** S10 fixture tags.yaml with a guarded leg rejected.

### BL-CI-G-14 — skip-green on a missing secret on automatic triggers ([LOUD], alch-D-06)

*Tier:* minimum · *State:* **partial** · *Stage:* S10 · *Effort:* S · *Depends on:* S09 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.github/workflows/webhook-app-drift.yaml:74-77 (missing DOPPLER_TOKEN -> warning, exit 0; triggers PR + weekly schedule)`
  - `dk-alchemy/.github/workflows/webhook-app-drift.yaml:87-90 (unreadable scope -> exit 0)`
  - `dk-alchemy/.github/workflows/gh-projects-sync.yaml:~75 (PAT missing -> skip)`
  - `dk-alchemy/.github/workflows/argocd-sync-check.yaml:3-19 ([LOUD] reference fix)`
  - alch-A-15, alch-D-06
- **Target:** Skip-green only on manual dispatch; automatic triggers fail loudly (Alchemy's own [LOUD] rule applied everywhere).
- **Alchemy is the source:** Register [LOUD] as a runnable tag (S10). dkify/DK-OS should port check-fail-closed.py; DK-OS's standards 'unknown -> green' is the first consumer.
- **Change:** S10: webhook-app-drift both branches -> `echo "::error title=[LOUD]::DOPPLER_TOKEN missing — cannot verify FR-016 App permissions; fix: set the repo secret (operator-stage-0.md §4)"; exit 1` unless `github.event_name == 'workflow_dispatch'`. gh-projects-sync: fail on missing token (a silent card-sync outage is the LOUD case).
- **Negative test [GATENEG]:** LOUD rule F3: in a workflow whose triggers include pull_request/push/schedule, `exit 0` within 3 lines after a `-z "${...TOKEN` / secret test and not guarded by `workflow_dispatch` is rejected; fixture = the current webhook-app-drift step.

### BL-CI-G-15 — Unrecognized or mixed paths fail the path classifier (.github/path-classifier.yaml)

*Tier:* minimum · *State:* **met** · *Stage:* - · *Effort:* S · *Depends on:* — · *Arrives via:* n/a

- **Evidence:**
  - `dk-alchemy/.github/workflows/path-classifier.yaml:193-200 (unrecognized or mixed -> ::error, exit 1; single audited override label)`
  - `dk-alchemy/.github/path-classifier.yaml:303-440 (ignore_paths)`
  - TL-053, alch-A-02..04
- **Target:** Alchemy is the source.
- **Alchemy is the source:** DK-OS consumes it in warn mode; the port is flipping DK-OS to block once its classifier config is complete.
- **Change:** None (S05 adds the `.gitattributes` ignore entry the rule requires).
- **Negative test [GATENEG]:** Existing classifier tests run by path-classifier.yaml (alch-D-03).

### BL-CI-G-16 — Shallow clone fails freshness rather than guessing (exit 2)

*Tier:* minimum · *State:* **met** · *Stage:* - · *Effort:* S · *Depends on:* — · *Arrives via:* n/a

- **Evidence:**
  - `dk-alchemy/.github/scripts/check-freshness.py:51,434 (CannotEvaluate -> exit 2 on shallow clone)`
  - `dk-alchemy/.github/workflows/principle-tags.yaml:41-44 (fetch-depth 0)`
  - TL-054
- **Target:** Alchemy is the source.
- **Alchemy is the source:** Port check-freshness.py + freshness.yaml pattern.
- **Change:** None.
- **Negative test [GATENEG]:** Existing FRESH selftest.

### BL-CI-G-17 — Every tag declares enforce[] (grep must:absent | command must_exit:0 | file_exists | manual); none -> refused at load

*Tier:* minimum · *State:* **met** · *Stage:* - · *Effort:* S · *Depends on:* — · *Arrives via:* n/a

- **Evidence:**
  - `dk-alchemy/.dk/tags.yaml:8-9`
  - TL-022
- **Target:** As baseline.
- **Change:** None.
- **Negative test [GATENEG]:** dkify loader tests (upstream).

### BL-CI-G-18 — manual legs report SKIP, never PASS

*Tier:* minimum · *State:* **met** · *Stage:* - · *Effort:* S · *Depends on:* — · *Arrives via:* n/a

- **Evidence:**
  - `dk-alchemy/AGENTS.md:202-209 (SIGOBS/GITOP/VERLOG manual legs report SKIP)`
  - TL-028
- **Target:** Alchemy is the source (largest use of manual legs).
- **Change:** None.
- **Negative test [GATENEG]:** dkify tag runner tests (upstream).

### BL-CI-G-19 — Activate a tag only in the commit that makes its check pass (alch-D-12)

*Tier:* minimum · *State:* **met** · *Stage:* S07 · *Effort:* S · *Depends on:* S02 · *Arrives via:* n/a

- **Evidence:**
  - `dk-alchemy/.dk/tags.yaml:247-258 (PINEX registered inactive, activated with its check)`
  - `dk-alchemy/.dk/tags.yaml:446-457 (FRESH activated in S1's commit)`
  - principle-tags runs the whole tree on the activating PR, so a red activation cannot merge
- **Target:** Alchemy is the source.
- **Change:** Every new tag in this plan (MEMSYN S07, CIHYG S09, LOUD S10, EMIT S13, ATTRB S16, ORIGN S18) is registered `active: true` only in the commit that lands its green checker.
- **Negative test [GATENEG]:** principle-tags on each of those PRs.

### BL-CI-G-20 — Budgets say how they are enforced — hard (refused at spend time) or scored (measured after); SPEND says hard but only warns today

*Tier:* minimum · *State:* **missing** · *Stage:* S06 · *Effort:* S · *Depends on:* S02, DKIFY-SPEND · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.dk/tags.yaml:493-501 (SPEND enforcement: hard, on_exceed: halt, $100/run)`
  - TL-032 (dkify budgets.py/invoke.py only warn)
- **Target:** Budget labels are honest: SPEND is `scored`/`warn` until dkify enforces it.
- **Change:** S06: SPEND -> `enforcement: scored`, `on_exceed: warn`, comment 'dkify warns only (budgets.py); flip back to hard when DKIFY-SPEND lands'. MDLFL and PARLL stay hard (enforced in code).
- **Negative test [GATENEG]:** S07 leg M14: a budget with `enforcement: hard` must be in {MDLFL, PARLL} (constant in the checker, citing dkify budgets.py); fixture with SPEND hard rejected.

### BL-CI-G-21 — CI tag job: dkify tag check --severity error on every PR and main push, from the pinned image

*Tier:* minimum · *State:* **partial** · *Stage:* S01 · *Effort:* S · *Depends on:* DKIFY-RC3-IMAGE · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.github/workflows/principle-tags.yaml:17-21,63 (every PR + main push, --severity error)`
  - `dk-alchemy/.github/workflows/principle-tags.yaml:55 (stale pin)`
  - TL-044, TL-093
- **Target:** Alchemy is the source; target is the same job on the version of record.
- **Alchemy is the source:** Port principle-tags.yaml as-is to DK-OS (replacing its no-op) and to dkify's scaffold ci.yml.
- **Change:** S01.
- **Negative test [GATENEG]:** Existing planted-NOLOG + S01 version assertion.

### BL-CI-G-22 — Every gate ships a deliberately broken fixture and a self-test that must reject it (and accept a good one), reachable from a pull_request workflow.

*Tier:* standard · *State:* **partial** · *Stage:* S19 · *Effort:* M · *Depends on:* S10 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.github/scripts/check-gateneg-placement.py:1-23 (placement only)`
  - `dk-alchemy/.dk/tags.yaml:305-330 (two obligations; only #2 checked)`
  - 23 workflows self-test; 26 carry [GATENEG] (catalogue)
  - TL-023, alch-CI-04
- **Target:** Both obligations checked: (1) a negative fixture/selftest runs and runs first, (2) pre-merge placement. Alchemy is the source.
- **Alchemy is the source:** Port check-gateneg-placement.py (both legs) and the [GATENEG] tag to dkify/DK-OS.
- **Change:** S19: add obligation-1 leg to check-gateneg-placement.py: for each [GATENEG] workflow, some step before the gate step runs `--selftest`, references `.github/fixtures/**`, or plants a violation (reuse check-step-order.py's step-order logic); current gaps written to `.github/gateneg-fixture-baseline.txt` (shrink-only).
- **Negative test [GATENEG]:** S19 fixtures: tagged workflow with no selftest rejected; selftest after the real check rejected; compliant accepted; a baseline that grew rejected.

### BL-CI-G-23 — One file maps changed paths to classes (infra-direct-to-main, staging-first, gitops-two-approver, manual-promotion-only, npm-publish; mixed-requires-split emitted); fail closed; one labelled override.

*Tier:* advanced · *State:* **partial** · *Stage:* S08 · *Effort:* M · *Depends on:* GH-ADMIN · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.github/path-classifier.yaml:63-71 (gitops-two-approver: required_approving_review_count 2)`
  - `dk-alchemy/.dk/memory/constitution.md:35`
  - `dk-alchemy/.dk/scripts/bash/apply-branch-protection.sh:6-10 (contract: 0 approvals)`
  - no CODEOWNERS (find)
  - TL-135, alch-A-07
- **Target:** Classifier is best-in-class (source); the two-approver class is enforced in-repo.
- **Change:** S08: `.github/CODEOWNERS`: `/.gitops/ @data-kinetic/platform-gitops-approvers`; `.github/gitops-approvers.txt` (logins; avoids needing read:org). New job `gitops-approvals` in path-classifier.yaml (trigger adds `pull_request_review: [submitted, dismissed]`): if classification is gitops-two-approver, count latest APPROVED reviews by distinct listed logins, excluding the PR author; < 2 -> `::error title=[GITOP]::.gitops change has N/2 approvals — fix: request review from .github/gitops-approvers.txt`; other classes pass with a summary line. Admin adds `gitops-approvals` to protect-main (GH-ADMIN) and the export is updated in the same PR. Update apply-branch-protection.sh:6-10 to 'main protection is the ruleset in .github/rulesets/protect-main.json'.
- **Negative test [GATENEG]:** S08 `check-gitops-approvals.py --selftest` with review JSON fixtures: 1 approval -> fail; 2 from the same login -> fail; author self-approval not counted; 2 distinct listed -> pass; non-gitops class -> pass.

### BL-CI-G-24 — emissions

*Tier:* minimum · *State:* **missing** · *Stage:* S13 · *Effort:* L · *Depends on:* S10, DKIFY-ANNOT · *Arrives via:* applied-here

- **Evidence:**
  - step summaries 6/59 (alert-delivery-gate, assign-version, consumer-enrollment-check, consumer-standards-check, grafana-dashboards, path-classifier)
  - ::error file= 4/59 (consumer-coupling-check, consumer-enrollment-check, kyverno-policy-check, promotion-lint); line= 1/59
  - `dk-alchemy/.github/workflows/consumer-coupling-check.yaml:152 (the one file+line+fix annotation)`
  - TL-063..065, ci-dk-alchemy-03
- **Target:** Every PR workflow writes a one-screen verdict to $GITHUB_STEP_SUMMARY; every path-bearing finding is `::error file=,line=,title=[TAG]::what — fix: how`. No repo is strong on P6 today; Alchemy becomes the source.
- **Alchemy is the source:** dk_emit.py is the shared helper gap 9 asks for; port it into dkify's templates so DK-OS/dkify workflows use the same format.
- **Change:** S13: `.github/scripts/lib/dk_emit.py` — `error(path, line, tag, what, fix)`, `warning(...)`, `summary(title, verdict, rows)`; escapes `%`, `\r`, `\n` per the workflow-command spec; `dk_emit.sh` wrapper for bash steps. Migrate required providers first (path-classifier classify+ledger-check, yaml-lint via -f github, principle-tags by parsing `dkify tag check` output until DKIFY-ANNOT, security-scan leg verdict table, ci-trigger-policy's 13 jobs' scripts). `check-emissions.py`: PR-triggered workflow must write the summary and its scripts must use dk_emit; non-compliant listed in `.github/emissions-baseline.txt` (shrink-only). S14 migrates the rest to an empty baseline.
- **Negative test [GATENEG]:** S13: dk_emit selftest golden output (path with spaces, message with newline and %); check-emissions fixtures: PR workflow without summary not in baseline rejected; baseline growth rejected.
- **Note:** S14 carries the rollout (L).

### BL-CI-G-25 — PRs write '## Unreleased'; a bot assigns VERSION after merge via App PR. One place sets each version; CI passes no override (alch-D-11).

*Tier:* standard · *State:* **partial** · *Stage:* S15 · *Effort:* S · *Depends on:* S05, S06 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.github/workflows/assign-version.yaml:1-41 (deferred ledger, App PR)`
  - `dk-alchemy/AGENTS.md:40-47 (rule 1: never touch VERSION)`
  - `dk-alchemy/.dk/memory/constitution.md:37 and .dk/tags.yaml:420-445 (VERLOG: bump VERSION in the same commit — contradicted, TL-096)`
  - `dk-alchemy/scripts/dk-alchemy-3/ledger_check.py:~335-380 (legacy VERSION-bump form still accepted, alch-A-18)`
  - `dk-alchemy/.github/workflows/assign-version.yaml:45-50 (runs on every main push touching CHANGELOG)`
  - 126/257 commits since 2026-09-22 are version-bot commits, each a PR running the unfiltered PR set (TL-097)
- **Target:** Alchemy is the source for 'one place per version, bot assigns after merge'. Target: prose agrees, legacy path closed, bot batched.
- **Alchemy is the source:** Port assign-version.yaml + ledger_check.py to repos that hand-bump versions.
- **Change:** S05 constitution :37; S06 VERLOG title -> 'Every platform change appends `## Unreleased` to CHANGELOG.md; VERSION is assigned after merge' and guidance rewritten (no 'same commit'). S15: assign-version `on:` -> `schedule: - cron: '41 */3 * * 1-5'` + `workflow_dispatch` (drop push; assign_version.py already numbers every Unreleased section in one pass, :97); ledger_check.py: a PR that changes VERSION fails unless the author is the dk-auto-promoter App; keep the job name `ledger-check`.
- **Negative test [GATENEG]:** S15 tests: test_ledger_check.py human PR bumping VERSION -> fail, App PR -> pass; test_assign_version.py two Unreleased sections -> two consecutive numbers in one commit. Metric check in S20: bot commits <= 10% of main commits over 14 days.

### BL-CI-G-26 — flake rate by workflow (re-runs that pass with no code change)

*Tier:* standard · *State:* **missing** · *Stage:* S20 · *Effort:* M · *Depends on:* S08, S13 · *Arrives via:* applied-here

- **Evidence:**
  - no metrics workflow or script in .github/
  - ci-emissions.md §6 (API access needed)
- **Target:** flake rate by workflow computed weekly from the Actions API and published as a step summary + JSON artifact.
- **Change:** S20: `.github/workflows/ci-metrics.yaml` (schedule `23 6 * * 1`, workflow_dispatch; permissions actions:read, pull-requests:read, checks:read, contents:read) runs `.github/scripts/ci_metrics.py`. Flake = runs with run_attempt > 1 whose conclusion flipped failure->success at the same head_sha, per workflow, 30 days. Missing API access -> exit 2 (LOUD).
- **Negative test [GATENEG]:** S20 selftest on `.github/fixtures/ci-metrics/runs.json` (recorded API pages) reproduces known numbers; empty input -> exit 2.

### BL-CI-G-27 — runner minutes per PR, by workflow

*Tier:* standard · *State:* **missing** · *Stage:* S20 · *Effort:* S · *Depends on:* S08, S13 · *Arrives via:* applied-here

- **Evidence:**
  - no metrics workflow or script in .github/
  - ci-emissions.md §6 (API access needed)
- **Target:** runner minutes per PR computed weekly from the Actions API and published as a step summary + JSON artifact.
- **Change:** S20: `.github/workflows/ci-metrics.yaml` (schedule `23 6 * * 1`, workflow_dispatch; permissions actions:read, pull-requests:read, checks:read, contents:read) runs `.github/scripts/ci_metrics.py`. Minutes = sum of job durations per PR, split by actor (dk-auto-promoter[bot] vs human) to size the version-bot cost. Missing API access -> exit 2 (LOUD).
- **Negative test [GATENEG]:** S20 selftest on `.github/fixtures/ci-metrics/runs.json` (recorded API pages) reproduces known numbers; empty input -> exit 2.

### BL-CI-G-28 — time to green per PR

*Tier:* standard · *State:* **missing** · *Stage:* S20 · *Effort:* S · *Depends on:* S08, S13 · *Arrives via:* applied-here

- **Evidence:**
  - no metrics workflow or script in .github/
  - ci-emissions.md §6 (API access needed)
- **Target:** time to green per PR computed weekly from the Actions API and published as a step summary + JSON artifact.
- **Change:** S20: `.github/workflows/ci-metrics.yaml` (schedule `23 6 * * 1`, workflow_dispatch; permissions actions:read, pull-requests:read, checks:read, contents:read) runs `.github/scripts/ci_metrics.py`. Time to green = first PR push to the last required context (from .github/rulesets/protect-main.json) succeeding. Missing API access -> exit 2 (LOUD).
- **Negative test [GATENEG]:** S20 selftest on `.github/fixtures/ci-metrics/runs.json` (recorded API pages) reproduces known numbers; empty input -> exit 2.

### BL-CI-G-29 — checks that ran vs checks required, per PR (catches

*Tier:* standard · *State:* **missing** · *Stage:* S20 · *Effort:* S · *Depends on:* S08, S13 · *Arrives via:* applied-here

- **Evidence:**
  - no metrics workflow or script in .github/
  - ci-emissions.md §6 (API access needed)
- **Target:** checks that ran vs checks required computed weekly from the Actions API and published as a step summary + JSON artifact.
- **Change:** S20: `.github/workflows/ci-metrics.yaml` (schedule `23 6 * * 1`, workflow_dispatch; permissions actions:read, pull-requests:read, checks:read, contents:read) runs `.github/scripts/ci_metrics.py`. Ran vs required = required contexts (export) absent from the PR head's check-runs; any hit is also emitted as ::warning. Missing API access -> exit 2 (LOUD).
- **Negative test [GATENEG]:** S20 selftest on `.github/fixtures/ci-metrics/runs.json` (recorded API pages) reproduces known numbers; empty input -> exit 2.

### BL-CI-G-30 — share of failures whose annotation led to a fix without human input

*Tier:* standard · *State:* **missing** · *Stage:* S20 · *Effort:* S · *Depends on:* S08, S13 · *Arrives via:* applied-here

- **Evidence:**
  - no metrics workflow or script in .github/
  - ci-emissions.md §6 (API access needed)
- **Target:** share of failures whose annotation led to a fix computed weekly from the Actions API and published as a step summary + JSON artifact.
- **Change:** S20: `.github/workflows/ci-metrics.yaml` (schedule `23 6 * * 1`, workflow_dispatch; permissions actions:read, pull-requests:read, checks:read, contents:read) runs `.github/scripts/ci_metrics.py`. Annotation yield = failed runs whose annotations carry a path / all failed runs, and (proxy) the next commit touches an annotated path without a human review comment in between. Label it a proxy. Missing API access -> exit 2 (LOUD).
- **Negative test [GATENEG]:** S20 selftest on `.github/fixtures/ci-metrics/runs.json` (recorded API pages) reproduces known numbers; empty input -> exit 2.

### BL-WORK-01 — 3+ steps -> plan file first; clear-root-cause bug fixes may skip (significant bugs get .dk/bugs/<date>/{report,fix}.md)

*Tier:* standard · *State:* **met** · *Stage:* S05 · *Effort:* S · *Depends on:* S02 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.dk/memory/principles.md:16-26 (3+ steps -> plan; bug carve-out)`
  - `dk-alchemy/.dk/bugs/ (present)`
- **Target:** As baseline.
- **Change:** S05 restates the approval sentence (BL-REPO-04).
- **Negative test [GATENEG]:** n/a (S04 hook test covers the plan gate).

### BL-WORK-02 — implement/swarm refuse without a refinement certificate fingerprinting spec/plan/tasks (require_refinement)

*Tier:* standard · *State:* **missing** · *Stage:* S02 · *Effort:* S · *Depends on:* S01 · *Arrives via:* dkify-upgrade

- **Evidence:**
  - Alchemy runs the 2.5.1 harness; require_refinement() is dkify 3.x (repos/dkify/src/dkify/pipeline/refinement.py:320)
  - TL-070
- **Target:** implement/swarm refuse without a refinement certificate.
- **Change:** S02 upgrade. S02 exit: operator runs `dkify graph adopt` for in-flight 060 and 062 (explicit adoption certificate) and records it in their stage-status.
- **Negative test [GATENEG]:** S02 exit evidence: `dkify implement` on `.dk/specs/999-fixture/` (no certificate) refuses non-zero; output pasted into the PR. (Ledger is local SQLite, so this is an exit-gate check, not CI.)

### BL-WORK-03 — each phase runs as its own process (dk-auto) so every boundary is a resumable checkpoint

*Tier:* standard · *State:* **partial** · *Stage:* S02 · *Effort:* S · *Depends on:* S01 · *Arrives via:* dkify-upgrade

- **Evidence:**
  - `dk-alchemy/.dk/commands/dk-auto.md (2.5.1 rendering)`
  - TL-076 (3.x runs one process per phase)
- **Target:** Each phase its own process.
- **Change:** S02 upgrade.
- **Negative test [GATENEG]:** Upstream dkify tests; none here.

### BL-WORK-04 — drive phases through the CLI, not an in-context skill call — a skill call has no process boundary

*Tier:* standard · *State:* **met** · *Stage:* S03 · *Effort:* S · *Depends on:* S02 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/AGENTS.md:70-73 ('invoke dkify, not the Skill tool')`
  - TL-146
- **Target:** As baseline.
- **Change:** S03 drops the stale 'six commands diverged' justification (TL-147).
- **Negative test [GATENEG]:** n/a

### BL-WORK-05 — One stage = one PR. stage-status.md records each stage's PR URL and merge SHA and a non-empty Next action.

*Tier:* minimum · *State:* **partial** · *Stage:* S07 · *Effort:* S · *Depends on:* S05 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.dk/specs/060-v3-tree-freshness/stage-status.md:9-12,25-31 (19 stages, PR + merge SHA per stage)`
  - `dk-alchemy/.dk/specs/060-v3-tree-freshness/stage-status.md:402-404 (Next action stale)`
- **Target:** One stage = one PR; stage-status records PR URL, merge SHA and a live Next action (DK-OS best). This plan itself follows it (S00-S20).
- **Change:** S05 fixes 060's Next action; S07 checks it.
- **Negative test [GATENEG]:** S07 leg M9 (see BL-REPO-12) + leg M15: every ✅ stage section cites `#\d+` and a 7-40 hex SHA; fixture missing SHA rejected.

### BL-WORK-06 — CODEOWNERS + ruleset required reviews

*Tier:* standard · *State:* **missing** · *Stage:* S08 · *Effort:* M · *Depends on:* GH-ADMIN · *Arrives via:* applied-here

- **Evidence:**
  - no CODEOWNERS (find)
  - `dk-alchemy/.dk/scripts/bash/apply-branch-protection.sh:7 (0 approvals)`
  - alch-A-07
- **Target:** CODEOWNERS + required reviews for .gitops/**.
- **Change:** S08 (see BL-CI-G-23).
- **Negative test [GATENEG]:** S08 gitops-approvals selftest.

### BL-WORK-07 — sub-issues + `Closes #n` in PR body

*Tier:* standard · *State:* **partial** · *Stage:* S17 · *Effort:* S · *Depends on:* S08 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.dk/memory/constitution.md:43 ('Closes #<n>:' first commit)`
  - 36 of 941 commits since July use it (alch-A-12)
  - `dk-alchemy/.claude/skills/dk-taskstoissues/SKILL.md:20 ('Blocked by' as text)`
- **Target:** PR body links its issue with a closing keyword; sub-issues from dk-taskstoissues (upstream).
- **Change:** S17: PR template field `Closes #`; job `pr-linkage` in path-classifier.yaml (unfiltered; events opened/edited/synchronize/labeled): body must match `(?i)(closes|fixes|resolves|refs) #\d+` or carry label `no-issue` (warning, audited like the classifier override). Sub-issue creation is filed on the dkify work order.
- **Negative test [GATENEG]:** S17 `check-pr-linkage.py --selftest`: empty body -> fail; `Closes #12` -> pass; `no-issue` label -> pass with ::warning.

### BL-WORK-08 — PR template with stage/spec/plan links

*Tier:* standard · *State:* **missing** · *Stage:* S17 · *Effort:* S · *Depends on:* S08 · *Arrives via:* applied-here

- **Evidence:**
  - no .github/pull_request_template.md (find)
  - `dk-alchemy/.github/ISSUE_TEMPLATE/consumer-coupling-tracking.md (issue template exists, TL-131)`
- **Target:** PR template with spec/plan/stage links.
- **Change:** S17: `.github/pull_request_template.md` sections: Stage (`063/S07`), links to spec.md / plan.md / stage-status.md, Path class (from the classifier comment), Closes #, CHANGELOG `## Unreleased` line or 'n/a (ignore class)', Negative test added (name it), Attribution (bot author + trailer).
- **Negative test [GATENEG]:** S17: check-repo-layout.py requires the template file (fixture tree without it rejected).

### BL-WORK-09 — versioned ruleset export (gh api) in repo

*Tier:* standard · *State:* **missing** · *Stage:* S08 · *Effort:* M · *Depends on:* GH-ADMIN · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.github/workflows/path-classifier.yaml:26 and security-scan.yaml:24 (point at live ruleset 12974058 via gh api)`
  - TL-123 (unverifiable from the repo), TL-134
- **Target:** Ruleset versioned in repo; drift detected.
- **Change:** S08: `.github/rulesets/protect-main.json` = `gh api repos/data-kinetic/dk-alchemy/rulesets/12974058 | jq 'del(.id,.node_id,._links,.created_at,.updated_at,.current_user_can_bypass)'`; `ruleset-drift.yaml` (daily schedule + PR on `.github/rulesets/**` + dispatch) runs `check-ruleset-drift.py` with GITHUB_RULESET_READ_TOKEN from Doppler (pinned CLI per S11 pattern); missing token fails on schedule/PR (LOUD).
- **Negative test [GATENEG]:** S08 `check-ruleset-drift.py --selftest`: identical -> pass; extra bypass actor -> fail; removed required context -> fail; token missing -> exit 2.
- **Note:** Port to DK-OS and dkify (their rulesets are equally invisible).

### BL-WORK-10 — committed labels file + sync workflow

*Tier:* standard · *State:* **missing** · *Stage:* S17 · *Effort:* M · *Depends on:* S08 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.dk/memory/issue-label-system.md:17,172 ('convention, not enforced')`
  - canonical taxonomy: src/platform-api/src/platform_api/routers/labels.py LABEL_TAXONOMY (alch-A-10)
- **Target:** Committed labels file + sync workflow, with one source of truth.
- **Change:** S17: `.github/scripts/export-label-taxonomy.py` imports LABEL_TAXONOMY (read-only; no src/ change keeps the PR single-class) and writes `.github/labels.yml`; `labels-sync.yaml` (push to main on .github/labels.yml, weekly schedule, dispatch; permissions issues:write) applies it with `gh label create --force` and never deletes; a parity step fails if labels.yml != export output.
- **Negative test [GATENEG]:** S17 selftest: labels.yml edited by hand (fixture) -> parity fails; clean -> pass; sync dry-run prints zero diff.

### BL-WORK-11 — waves come from the dependency graph (dk-graph), never from [P] markers; conflicts abort, not auto-resolve

*Tier:* standard · *State:* **partial** · *Stage:* S02 · *Effort:* S · *Depends on:* S01 · *Arrives via:* dkify-upgrade

- **Evidence:**
  - `dk-alchemy/.dk/commands/dk-graph.md (2.5.1)`
  - `dk-alchemy/.dk/specs/060-v3-tree-freshness/stage-status.md:9-12 (parallelism from plan text, not from the graph)`
  - TL-084
- **Target:** Waves from dk-graph with inferred conflicts-with edges; conflicts abort.
- **Change:** S02 upgrade (3.x graph). Stages S05-S19 of this plan are run as graph waves.
- **Negative test [GATENEG]:** Upstream tests.

### BL-WORK-12 — one agent per git worktree; one session per tree, named <org>/[<program>/]<project>/<focus>

*Tier:* standard · *State:* **partial** · *Stage:* S04 · *Effort:* S · *Depends on:* S02 · *Arrives via:* dkify-upgrade

- **Evidence:**
  - `dk-alchemy/AGENTS.md:245-290 (session grammar, DK051-053)`
  - `dk-alchemy/.claude/settings.json:14-33 (no session-name hook)`
- **Target:** Named session per worktree, recorded by hook.
- **Change:** S02 upgrade (session-name hook).
- **Negative test [GATENEG]:** S04 session-name case (BL-HOOK-04).

### BL-WORK-13 — one throwaway test DB per worktree (PR

*Tier:* standard · *State:* **n-a** · *Stage:* - · *Effort:* S · *Depends on:* — · *Arrives via:* n/a

- **Evidence:**
  - `dk-alchemy/src/platform-api/tests/conftest.py:99 (tests stub the lifespan that would connect to Postgres/Redis)`
  - no DB-backed test suite in the repo
- **Target:** Not applicable while no suite needs a database. If one is added, copy DK-OS scripts/test-db.sh (throwaway Postgres per worktree).
- **Change:** None.
- **Negative test [GATENEG]:** n/a

### BL-WORK-14 — hard caps, e.g. 4 workers / 4 worktrees (PARLL)

*Tier:* standard · *State:* **met** · *Stage:* - · *Effort:* S · *Depends on:* — · *Arrives via:* dkify-upgrade

- **Evidence:**
  - `dk-alchemy/.dk/tags.yaml:~515-521 (PARLL hard 4/4)`
  - TL-089 (enforced in dkify swarm)
- **Target:** As baseline.
- **Change:** None (S02 brings the 3.x swarm that reads it).
- **Negative test [GATENEG]:** Upstream tests.

### BL-WORK-15 — sub-agents cannot push; publishing is a human (or App) step — today a regex denylist in dkd only; enforce with branch protection instead

*Tier:* standard · *State:* **partial** · *Stage:* S03 · *Effort:* S · *Depends on:* S02, S08 · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.github/workflows/assign-version.yaml:17-25 (ruleset enforces pull_request, required_status_checks, non_fast_forward even for the App)`
  - `dk-alchemy/.claude/skills/dk.supervisor/SKILL.md:2 (brief -> merged PR)`
  - `dk-alchemy/.dk/scripts/bash/apply-branch-protection.sh:7 (0 approvals)`
  - TL-091
- **Target:** Branch protection is the real control (not a denylist); prose says so; local agents also carry a deny-list for the obvious bypasses.
- **Change:** S08 export makes the enforcement visible. S03 adds to .claude/settings.json (hand part of the merge file): `"permissions": {"deny": ["Bash(git push --force:*)", "Bash(git push origin main:*)", "Bash(gh pr merge --admin:*)", "Bash(gh api -X PUT repos/*/rulesets/*:*)"]}`. S05 restates the claim in constitution/AGENTS: 'agent sessions may open PRs and merge on green; required checks and the ruleset are the control'.
- **Negative test [GATENEG]:** S04 leg: jq asserts the four deny entries; fixture settings without them rejected. S08 drift check fails if `pull_request`/`required_status_checks` rules disappear from the live ruleset.

### BL-WORK-16 — Tasks carry [model:<lane>] / [fallback:<lane>]; lanes (impl-premium, impl-mid, docs-cheap) map to each CLI's model id. Budgets SPEND, MDLFL, PARLL, CTXBG.

*Tier:* standard · *State:* **partial** · *Stage:* S06 · *Effort:* S · *Depends on:* S02 · *Arrives via:* dkify-upgrade+applied-here

- **Evidence:**
  - `dk-alchemy/.dk/models.yaml:22-30 (pre-3.0 aliases)`
  - `dk-alchemy/.dk/tags.yaml:493-535 (SPEND/MDLFL/PARLL/CTXBG/REREAD declared)`
  - TL-087, TL-032
- **Target:** 3.0 lanes; budgets declared with honest enforcement labels.
- **Change:** S02 lane migration; S06 SPEND relabel and retired columns.
- **Negative test [GATENEG]:** S07 legs M12 and M14.

### BL-WORK-17 — supervisor runs brief -> merged PR and escalates on exactly four triggers (destructive, unresolvable ambiguity, …)

*Tier:* advanced · *State:* **met** · *Stage:* - · *Effort:* S · *Depends on:* — · *Arrives via:* n/a

- **Evidence:**
  - `dk-alchemy/.claude/skills/dk.supervisor/SKILL.md:79,92 (four escalation triggers; options/impact/recommendation)`
  - `dk-alchemy/AGENTS.md:80`
  - TL-144
- **Target:** Alchemy is the only repo with it (source).
- **Alchemy is the source:** Package /dk.supervisor + critics as an optional dkify pack so DK-OS/dkify can adopt the four-trigger escalation contract.
- **Change:** None.
- **Negative test [GATENEG]:** n/a (behavioural).

### BL-WORK-18 — critic subagents end with a machine-parseable VERDICT line; irreversible items need an ADR + two-critic quorum

*Tier:* advanced · *State:* **met** · *Stage:* S07 · *Effort:* S · *Depends on:* S05 · *Arrives via:* n/a

- **Evidence:**
  - `dk-alchemy/.claude/agents/architecture-critic.md:37-39, completeness-critic.md:38-39, po-critic.md:34 (VERDICT lines)`
  - `dk-alchemy/.claude/skills/dk.drive/SKILL.md:98 (ADR + two-critic quorum; idle — no .dk/backlog.md)`
  - TL-145
- **Target:** Alchemy is the source.
- **Alchemy is the source:** Ship with the dk.supervisor pack.
- **Change:** None.
- **Negative test [GATENEG]:** S07 leg M16: each .claude/agents/*critic*.md and delivery-reviewer.md instructs `VERDICT: pass|revise|escalate`; fixture without it rejected.

### BL-WORK-19 — attribution

*Tier:* minimum · *State:* **missing** · *Stage:* S16 · *Effort:* M · *Depends on:* S02, DKIFY-ATTR, GH-ADMIN · *Arrives via:* applied-here

- **Evidence:**
  - `dk-alchemy/.dk/memory/attribution.md:6-20 (identity + trailer)`
  - `dk-alchemy/AGENTS.md:211-235 (banned trailers listed)`
  - `dk-alchemy/.dk/distributor.yaml:152 (commit_identity — distributor off)`
  - no hook or CI check (alch-A-16)
  - TL-106, TL-157 (~40 commits under a human identity, DK-OS)
- **Target:** One bot author + fixed trailer, enforced by a commit-msg hook and a CI check on PR commits.
- **Change:** S16: `.dk/scripts/git/commit-msg` (bash; enabled with `git config core.hooksPath .dk/scripts/git`, one line added to the AGENTS.md hand header): reject banned trailers (list parsed from attribution.md); if author email is dkify@datakinetic.com require the exact three-line trailer. `.github/scripts/check-attribution.py` + job `attribution` in path-classifier.yaml over `base..head`: banned trailers fail; bot-authored commits need the trailer; commits carrying agent markers (Run-Id trailer, `Co-Authored-By: Dkify`, `Generated with`) must be bot-authored. Register [ATTRB] (command: `python3 .github/scripts/check-attribution.py --selftest`). Admin adds `attribution` to required contexts (GH-ADMIN).
- **Negative test [GATENEG]:** S16 selftest fixtures: message with `Co-Authored-By: Claude` rejected; bot author without trailer rejected; human author with agent marker rejected; human plain commit accepted; bot with exact trailer accepted. The S16 PR's own commits must pass.
- **Note:** Agents working this plan must commit per attribution.md; harness-appended per-model trailers will fail the S16 check by design.

### BL-WORK-20 — telemetry

*Tier:* advanced · *State:* **met** · *Stage:* S02 · *Effort:* S · *Depends on:* S01 · *Arrives via:* dkify-upgrade

- **Evidence:**
  - `dk-alchemy/.dk/config.yaml:77-83 (telemetry.enabled false; otlp off)`
  - TL-109/110 (3.x consent keys, DK_TELEMETRY=0)
- **Target:** Off by default; standalone. DK-OS W5 (run-sync endpoint) is irrelevant while off.
- **Change:** S02 upgrade migrates config keys; verify `enabled: false` survives.
- **Negative test [GATENEG]:** S02 exit: `grep -A1 '^telemetry:' .dk/config.yaml` shows enabled false.

