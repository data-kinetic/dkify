# DK-OS v3: unification plan to the common baseline

*2026-09-28. Snapshot: `DK-OS-v3` @ `a1b59f53` (`feature/003-stage-6`), scaffolded by dkify 3.0.0rc2. Baseline: the 83 items in `pres/baseline-items.json`. Where a manifest and the truth ledger disagree, the truth ledger wins: lanes are `fast`/`docs`/`mid`/`premium`/`judge`, DK-OS v3 is the control plane, and run sync is `POST /v1/run-sync` with `dk.run.sync.v2`. Drop this file into `.dk/specs/004-unify-baseline/` as `plan.md`. The stage table is the seed for `stage-status.md`.*

**How to read this plan**

- **States.** *met* means the repo satisfies the rule today; a met item may still get a guard so it cannot regress. *partial* means a real mechanism exists but has a named hole. *missing* means there is nothing, or only prose. *n-a* means the item does not apply to this repo yet.
- **[GATENEG].** Every item names a planted violation that must fail. A guard with no planted failure is not done.
- **Arrives via.** *dkify-upgrade* means the file is `generated` or `merge` in `.dk/manifest.json`, so `dkify upgrade` rewrites it. *here* means the file is `seeded` or project-owned and must be edited in DK-OS. TL-152 is the reason this matters: fixing the dkify scaffold template does not change DK-OS's `ci.yml` or `tags.yaml`.
- **Line numbers** are from the snapshot. Re-check them before editing, because branch 003-stage-6 is still moving.

## Summary

**Counts by state (83 baseline items):** met 30, partial 29, missing 23, n-a 1.

| Tier | met | partial | missing | n-a |
|---|---|---|---|---|
| minimum | 9 | 17 | 6 | 0 |
| standard | 18 | 10 | 15 | 1 |
| advanced | 3 | 2 | 2 | 0 |

The plan has 11 stages, one PR each, plus 17 DK-OS-specific items (DKOS-01 to DKOS-17). Seven baseline items need no stage. All seven are met, and their guard already exists, either in dkify's own tests or in existing DK-OS tests.

### Highest-leverage changes

- **1. Real tag gate in CI from the pinned dkify image, with file_exists legs (Stage 1).** Turns 21 declared-but-unchecked tags (RLS, RBAC, audit, append-only, sandbox key isolation…) into a gate of record in one PR, and makes the external claim "tags are enforced in CI" true for DK-OS. Closes BL-CI-G-21/-13/-11/-19, BL-HOOK-06/-08, DKOS-01/-03.
- **2. Fail-closed sweep + workflow-policy lint (Stage 2).** Removes every "green without checking" path DK-OS owns (0-suite make test, `|| true` build detection, vacuous brief check, orphan test files) and adds one lint with fixtures so they cannot come back. Covers 13 CI-contract items and DKOS-02/-04/-06/-12.
- **3. Attribution check + commit-msg hook (Stage 3).** The two rules that match the actual incidents: "trailer says Dkify ⇒ author must be Dkify" (the ~40-commit lesson) and "harness subject ⇒ bot author" (the 127). Cheap, DK-OS-only, portable to the other repos.
- **4. Adopt the dkify release with exit-2 hooks, then prove it with a hook selftest (Stages 8-9).** The only way "hooks block" becomes true. The fix is upstream, but DK-OS gets it only through a scaffold-only upgrade PR plus a selftest that proves the shipped bytes block.
- **5. Accept dkify's W5 sync client on /v1/run-sync, with the real client required in CI (Stage 10).** Settles the #1 contradicted claim (TL-113). DK-OS stops passing through a path-rewriting adapter and a contract suite that skips silently.

### All 83 baseline items

| # | Id | Tier | Item | State | Stage | Effort | Arrives via |
|---|---|---|---|---|---|---|---|
| 1 | BL-REPO-01 | minimum | AGENTS.md | **partial** | 4 | S | here |
| 2 | BL-REPO-02 | minimum | CLAUDE.md | **met** | 4 | S | dkify-upgrade |
| 3 | BL-REPO-03 | standard | .goosehints / .codex / other agent surfaces | **met** | 1 | S | dkify-upgrade |
| 4 | BL-REPO-04 | minimum | .dk/memory/principles.md | **met** | 4 | S | here |
| 5 | BL-REPO-05 | minimum | .dk/memory/lessons.md | **met** | 4 | S | here |
| 6 | BL-REPO-06 | minimum | .dk/memory/decisions.md | **partial** | 4 | S | here |
| 7 | BL-REPO-07 | standard | .dk/memory/attribution.md | **met** | 3 | S | dkify-upgrade |
| 8 | BL-REPO-08 | standard | .dk/memory/tags.md | **partial** | 4 | S | here |
| 9 | BL-REPO-09 | advanced | .dk/memory/constitution.md | **missing** | 11 | S | here |
| 10 | BL-REPO-10 | minimum | .dk/plans/YYYY-MM-DD-<topic>.md | **partial** | 4 | S | here |
| 11 | BL-REPO-11 | standard | .dk/specs/<NNN-feature>/{spec,plan,tasks}.md | **met** | 4 | S | n-a |
| 12 | BL-REPO-12 | standard | .dk/specs/<NNN-feature>/stage-status.md | **met** | 4 | S | here |
| 13 | BL-REPO-13 | advanced | .dk/specs/<NNN-feature>/memory/{context,blockers,changelog}.md | **met** | 4 | S | dkify-upgrade |
| 14 | BL-REPO-14 | advanced | .dk/plans/work-orders/ | **met** | 4 | S | here |
| 15 | BL-REPO-15 | minimum | .dk/tags.yaml | **partial** | 1 | S | here |
| 16 | BL-REPO-16 | standard | .dk/gates.yaml | **partial** | 2 | S | here |
| 17 | BL-REPO-17 | standard | .dk/models.yaml | **met** | — | S | here |
| 18 | BL-REPO-18 | minimum | .claude/settings.json | **partial** | 8 | S | dkify-upgrade |
| 19 | BL-REPO-19 | standard | .dk/manifest.json | **partial** | 1 | S | here |
| 20 | BL-REPO-20 | standard | Scaffold/install commits contain only scaffold-owned files and land… | **partial** | 4 | S | here |
| 21 | BL-REPO-21 | standard | Put .dk/memory under the freshness gate (Alchemy exempts it today, … | **missing** | 4 | M | here |
| 22 | BL-REPO-22 | standard | .dk/** except .dk/*.sqlite, raw run logs, .venv | **met** | 4 | S | dkify-upgrade |
| 23 | BL-HOOK-01 | minimum | An edit under .dk/specs/<feature>/ needs that feature's plan.md; pr… | **partial** | 9 | S | dkify-upgrade |
| 24 | BL-HOOK-02 | standard | Warn when a write lands outside the session's project; a hook canno… | **partial** | 9 | S | dkify-upgrade |
| 25 | BL-HOOK-03 | minimum | Run `dkify tag check --changed --severity error`; on failure tell t… | **partial** | 9 | S | dkify-upgrade |
| 26 | BL-HOOK-04 | standard | Name the session for its mandate (<org>/[<program>/]<project>/<focu… | **met** | 9 | S | dkify-upgrade |
| 27 | BL-HOOK-05 | standard | The harness, not the agent, records session close (P7). Alchemy def… | **met** | 9 | S | dkify-upgrade |
| 28 | BL-HOOK-06 | standard | sed -i / shell writes bypass Edit\|Write matchers -> CI tag check ov… | **missing** | 1 | M | here |
| 29 | BL-HOOK-07 | standard | Codex and Goose have no hooks -> same CI gates apply to every PR re… | **partial** | 1 | S | here |
| 30 | BL-HOOK-08 | standard | hooks exit 0 when dkify is missing -> CI runs dkify from a pinned i… | **missing** | 1 | S | here |
| 31 | BL-HOOK-09 | standard | Hooks are plain bash, read the JSON payload from stdin, and never d… | **met** | 9 | S | dkify-upgrade |
| 32 | BL-HOOK-10 | standard | Each hook's header states what it cannot catch. | **partial** | 9 | S | dkify-upgrade |
| 33 | BL-HOOK-11 | standard | Tests assert the blocking exit code (today tests pin 1 — change to … | **missing** | 9 | S | dkify-upgrade |
| 34 | BL-CI-G-01 | minimum | A pull_request trigger is never restricted by base branch. | **met** | 2 | S | here |
| 35 | BL-CI-G-02 | minimum | Workflows that provide a required check carry no `paths:` filter; n… | **met** | 2 | S | here |
| 36 | BL-CI-G-03 | minimum | group: ${{ github.workflow }}-${{ github.ref }}; cancel-in-progress… | **partial** | 2 | S | here |
| 37 | BL-CI-G-04 | minimum | timeout-minutes on every job | **partial** | 2 | S | here |
| 38 | BL-CI-G-05 | minimum | top-level permissions: contents: read; widen per job | **partial** | 2 | S | here |
| 39 | BL-CI-G-06 | minimum | Third-party actions pinned by full SHA + version comment; grouped D… | **met** | 2 | S | here |
| 40 | BL-CI-G-07 | standard | Org tooling consumed as a pinned image digest, never a moving tag | **partial** | 5 | S | here |
| 41 | BL-CI-G-08 | standard | Bot PRs opened with a GitHub App token (GITHUB_TOKEN PRs trigger no… | **n-a** | 2 | S | here |
| 42 | BL-CI-G-09 | minimum | `\|\| true` on a gating command (Alchemy lint: yamllint \|\| true, then… | **partial** | 2 | S | here |
| 43 | BL-CI-G-10 | minimum | continue-on-error / soft_fail on a required leg | **met** | 2 | S | here |
| 44 | BL-CI-G-11 | minimum | exit 0 when the checking tool is missing (dkify scaffold ci.yml tem… | **missing** | 1 | S | here |
| 45 | BL-CI-G-12 | minimum | treating 'zero suites/checks ran' as success (DK-OS make test: 'all… | **missing** | 2 | S | here |
| 46 | BL-CI-G-13 | minimum | test-guarded checks `[ ! -f <test> ] \|\| …` that pass when the test … | **missing** | 1 | S | here |
| 47 | BL-CI-G-14 | minimum | skip-green on a missing secret on automatic triggers ([LOUD], alch-… | **partial** | 5 | S | here |
| 48 | BL-CI-G-15 | minimum | Unrecognized or mixed paths fail the path classifier (.github/path-… | **partial** | 7 | M | here |
| 49 | BL-CI-G-16 | minimum | Shallow clone fails freshness rather than guessing (exit 2) | **missing** | 2 | S | here |
| 50 | BL-CI-G-17 | minimum | Every tag declares enforce[] (grep must:absent \| command must_exit:… | **met** | 1 | S | dkify |
| 51 | BL-CI-G-18 | minimum | manual legs report SKIP, never PASS | **met** | 1 | S | dkify — test here |
| 52 | BL-CI-G-19 | minimum | Activate a tag only in the commit that makes its check pass (alch-D… | **partial** | 1 | S | here |
| 53 | BL-CI-G-20 | minimum | Budgets say how they are enforced — hard (refused at spend time) or… | **partial** | 1 | S | here |
| 54 | BL-CI-G-21 | minimum | CI tag job: dkify tag check --severity error on every PR and main p… | **missing** | 1 | M | here |
| 55 | BL-CI-G-22 | standard | Every gate ships a deliberately broken fixture and a self-test that… | **missing** | 6 | M | here |
| 56 | BL-CI-G-23 | advanced | One file maps changed paths to classes (infra-direct-to-main, stagi… | **partial** | 7 | M | here |
| 57 | BL-CI-G-24 | minimum | emissions | **missing** | 6 | M | here |
| 58 | BL-CI-G-25 | standard | PRs write '## Unreleased'; a bot assigns VERSION after merge via Ap… | **partial** | 5 | S | here |
| 59 | BL-CI-G-26 | standard | flake rate by workflow (re-runs that pass with no code change) | **missing** | 11 | S | here |
| 60 | BL-CI-G-27 | standard | runner minutes per PR, by workflow | **missing** | 11 | S | here |
| 61 | BL-CI-G-28 | standard | time to green per PR | **missing** | 11 | S | here |
| 62 | BL-CI-G-29 | standard | checks that ran vs checks required, per PR (catches | **missing** | 11 | M | here |
| 63 | BL-CI-G-30 | standard | share of failures whose annotation led to a fix without human input | **missing** | 11 | M | here |
| 64 | BL-WORK-01 | standard | 3+ steps -> plan file first; clear-root-cause bug fixes may skip (s… | **met** | 9 | S | dkify-upgrade |
| 65 | BL-WORK-02 | standard | implement/swarm refuse without a refinement certificate fingerprint… | **met** | — | S | dkify |
| 66 | BL-WORK-03 | standard | each phase runs as its own process (dk-auto) so every boundary is a… | **met** | — | S | dkify |
| 67 | BL-WORK-04 | standard | drive phases through the CLI, not an in-context skill call — a skil… | **met** | — | S | dkify |
| 68 | BL-WORK-05 | minimum | One stage = one PR. stage-status.md records each stage's PR URL and… | **partial** | 4 | S | here |
| 69 | BL-WORK-06 | standard | CODEOWNERS + ruleset required reviews | **missing** | 7 | S | here |
| 70 | BL-WORK-07 | standard | sub-issues + `Closes #n` in PR body | **missing** | 7 | S | here |
| 71 | BL-WORK-08 | standard | PR template with stage/spec/plan links | **missing** | 7 | S | here |
| 72 | BL-WORK-09 | standard | versioned ruleset export (gh api) in repo | **missing** | 7 | M | here |
| 73 | BL-WORK-10 | standard | committed labels file + sync workflow | **missing** | 7 | S | here |
| 74 | BL-WORK-11 | standard | waves come from the dependency graph (dk-graph), never from [P] mar… | **met** | — | S | dkify |
| 75 | BL-WORK-12 | standard | one agent per git worktree; one session per tree, named <org>/[<pro… | **met** | — | S | dkify |
| 76 | BL-WORK-13 | standard | one throwaway test DB per worktree (PR | **met** | 2 | S | here |
| 77 | BL-WORK-14 | standard | hard caps, e.g. 4 workers / 4 worktrees (PARLL) | **met** | 4 | S | here |
| 78 | BL-WORK-15 | standard | sub-agents cannot push; publishing is a human (or App) step — today… | **partial** | 7 | S | here |
| 79 | BL-WORK-16 | standard | Tasks carry [model:<lane>] / [fallback:<lane>]; lanes (impl-premium… | **met** | 4 | S | here |
| 80 | BL-WORK-17 | advanced | supervisor runs brief -> merged PR and escalates on exactly four tr… | **partial** | 11 | M | dkify-upgrade |
| 81 | BL-WORK-18 | advanced | critic subagents end with a machine-parseable VERDICT line; irrever… | **missing** | 11 | M | dkify-upgrade + here |
| 82 | BL-WORK-19 | minimum | attribution | **partial** | 3 | M | here now |
| 83 | BL-WORK-20 | advanced | telemetry | **met** | — | S | here |

### DK-OS-specific items

| Id | Item | State | Stage | Effort | Baseline items |
|---|---|---|---|---|---|
| DKOS-01 | No-op tag gate in ci.yml → dkify from the pinned image | **missing** | 1 | M | BL-CI-G-21, BL-CI-G-11, BL-HOOK-06, BL-HOOK-08 |
| DKOS-02 | `make test` passes with 0 suites | **missing** | 2 | S | BL-CI-G-12 |
| DKOS-03 | `[ ! -f test ] ||` guards → file_exists legs | **missing** | 1 | S | BL-CI-G-13 |
| DKOS-04 | Two workflows named `ci` and `CI` | **partial** | 7 | S | BL-CI-G-02 |
| DKOS-05 | standards.yaml @main + unknown-is-green | **partial** | 5 | S | BL-CI-G-07, BL-CI-G-14 |
| DKOS-06 | Build change-detection fails open | **partial** | 2 | S | BL-CI-G-09, BL-CI-G-16 |
| DKOS-07 | AGENTS.md hand-written drift | **partial** | 4 | S | BL-REPO-01 |
| DKOS-08 | Attribution enforcement (127 harness commits under the founder identity) | **partial** | 3 | M | BL-WORK-19 |
| DKOS-09 | CODEOWNERS / PR template / rulesets-as-code | **missing** | 7 | M | BL-WORK-06, BL-WORK-08, BL-WORK-09, BL-WORK-10 |
| DKOS-10 | Step summaries + file= annotations on the core CI workflow | **missing** | 6 | M | BL-CI-G-24 |
| DKOS-11 | Accept dkify's sync client (W5) on /v1/run-sync | **partial** | 10 | M | BL-WORK-20 |
| DKOS-12 | Root `pnpm test` suites that CI never runs | **missing** | 2 | S | BL-CI-G-12 |
| DKOS-13 | A11Y tag guidance claims CI runs Playwright + axe; no e2e suite exists | **partial** | 4 | S | BL-CI-G-17 |
| DKOS-14 | dkify pins disagree (ci.yaml literals vs runner manifest) | **partial** | 5 | S | BL-CI-G-25 |
| DKOS-15 | CHANGELOG.md documents the deleted probe CLI | **partial** | 5 | S | BL-CI-G-25 |
| DKOS-16 | Contract suite for the real dkify client skips silently in CI | **missing** | 10 | S | BL-CI-G-12 |
| DKOS-17 | Classifier warn mode with prod overlays present | **partial** | 7 | M | BL-CI-G-15, BL-CI-G-23 |

## External dependencies

| Id | Owner | Ask |
|---|---|---|
| D-1 | dkify | Blocking hooks exit 2: plan-before-edit.sh and tag-check.sh exit 2 on a block; tag-check.sh exits 2 with "dkify not installed" instead of 0; plan hook scopes code paths to the active feature from stage-status.md; tests/test_plan_hook.py pins 2 (gaps #1, TL-042/045). |
| D-2 | dkify | settings.json merge block: PreToolUse matcher "Edit|Write|MultiEdit" (hook-contract BL-HOOK-01). |
| D-3 | dkify | Scaffold CI template fix (templates/scaffold/github-ci.yml:55-65): install dkify from the pinned image, fail on missing tool and on exit 2 (gaps #2, TL-058). Does NOT reach DK-OS (ci.yml is seeded); it is the convergence reference for DK-OS's own job. |
| D-4 | dkify | .dk/make/suites.mk (generated): zero registered suites fails `make test`; add a `DK_TEST_DELEGATE := <command>` hook so a repo whose tests are not pytest suites runs them through `make test` (TL-059). |
| D-5 | dkify | tags.md/tags.yaml templates: hand section reduced to a pointer to the generated block; "Tags are enforced at CI" only when a CI tag job exists; drop the "Distributor preset" that cites the non-existent .dk/distributor/tests/ (TL-168); SPEND labelled `scored`; schema spelled dk.tags.v1 (TL-032, TL-039). |
| D-6 | dkify | Ship a commit-msg hook template (generated) and `dkify attribution check --range <a>..<b>` so every scaffolded repo gets the author/trailer check (P12, lessons pattern 12). |
| D-7 | dkify | `dkify tag check --format github`: one `::error file=<path>,line=<n>,title=[<TAG>]::<message> — fix: <guidance first line>` per failing file, plus a step-summary table (P6). |
| D-8 | dkify | dk-taskstoissues command body: create sub-issues and write `Closes #n` into stage PR bodies instead of "Blocked by #XX" text (dkos-A-03). |
| D-9 | dkify | Port DK Alchemy's dk.supervisor four escalation triggers and critic VERDICT-line/two-critic quorum into the dk-conductor command body (advanced roles). |
| D-10 | dkify | Work order W5: run-sync client posts `POST {api_base}/v1/run-sync` with `X-DKOS-Org`, `Idempotency-Key`, body `dk.run.sync.v2` by default and never falls back to v1; mesh http backend targets `/v1/mesh/*` (TL-113, TL-120; DK-OS spec 003 spec.md:296). |
| D-11 | dkify | AGENTS.md generated block wording: "an edit without a plan file is blocked" true only after D-1; replace "they cannot drift" with "the generated block cannot drift" (TL-021, TL-045). |
| D-12 | dkify | cross-repo-edit.sh: surface the warning to the agent (stderr+exit 0 on PreToolUse is shown to the user, not the model) — e.g. JSON `permissionDecision: "ask"` with the reason. Needs verification against the Claude Code hook docs; inferred in this pass, not in the research findings. |
| D-13 | dkify | Publish a dkify release commit containing D-1, D-2, D-4, D-5, D-6, D-11 (and D-12/D-7 if ready) and its runner image ghcr.io/data-kinetic/dkify:<sha> (build-runner.yaml already tags every main commit by full SHA). |
| A-1 | dk-alchemy | Reusable consumer-*.yaml workflows callable at a commit SHA with `dk_alchemy_ref` set to the same SHA (inputs exist today: consumer-standards-check.yaml workflow_call inputs, consumer-enrollment-check.yaml). Ask: publish release tags for the reusables so consumers pin and Dependabot bumps them. |
| A-2 | dk-alchemy | consumer-standards-check.yaml: add a `fail_on_unknown` input (default false) so consumers can make `verdict=unknown` red without a wrapper job; DK-OS wraps it locally until then. |
| A-3 | dk-alchemy | Consumer path classifier supports `enforcement: block` (exists; DK-OS path-classifier.yaml:18-26). |
| O-1 | org admin | Grant data-kinetic/dk-os read on the ghcr.io/data-kinetic/dkify package (Alchemy has this grant: principle-tags.yaml:13-14). |
| O-2 | org admin | Org secrets DK_ALCHEMY_APP_ID / DK_ALCHEMY_APP_PRIVATE_KEY visible to dk-os (standards.yaml:47-52 expects them). |
| O-3 | org admin | A GitHub App (or fine-grained token) with administration:read on dk-os for ruleset export/drift, stored as DK_OS_ADMIN_APP_ID / DK_OS_ADMIN_APP_PRIVATE_KEY; teams @data-kinetic/dk-os-maintainers and @data-kinetic/dk-os-prod-approvers. |

## Stages

Stages are listed in merge order, and each stage is one PR. Stage 8 is the only scaffold-only PR (principle 7). It can land as soon as D-13 exists and Stages 1-4 are merged. Stage 10 waits for dkify's W5 release.

| Stage | Title | Items | External deps |
|---|---|---|---|
| 1 | Principle tags become the CI gate of record | 15 | D-3, D-5, D-13, O-1 |
| 2 | Fail-closed sweep of DK-OS-owned CI + workflow policy lint | 16 | D-4 |
| 3 | Attribution is enforced, not remembered | 3 | D-6 |
| 4 | Context and memory hygiene, with lints that fail | 19 | D-5, D-11 |
| 5 | Standards pinned; unknown is red; one place per pin | 6 | A-1, A-2, O-1, O-2 |
| 6 | CI talks back: annotations, step summaries, GATENEG | 3 | D-7 |
| 7 | Governance as code; one CI workflow | 11 | A-1, A-3, D-8, O-3 |
| 8 | Adopt the dkify release (scaffold-only PR) | 1 | D-2, D-13 |
| 9 | Post-upgrade adoption: hook selftest, test delegate, remove interims | 9 | D-1, D-2, D-12, D-13 |
| 10 | Accept dkify's sync client on POST /v1/run-sync (W5) | 2 | D-10, D-13, O-1 |
| 11 | Measurement and advanced roles | 8 | D-9, O-3 |

### Stage 1: Principle tags become the CI gate of record

**Goal.** The 21 active tags run in CI from a pinned dkify image, and deleting a backing test fails the tag instead of passing it.

**Entry gate**

- O-1 granted (dk-os can pull ghcr.io/data-kinetic/dkify)
- Runner image for dkify abe65074 (3.0.0rc3) exists; digest resolved with `docker buildx imagetools inspect`
- 003 Stage 6 PR merged or rebased (no conflict on ci.yaml)

**Exit gate**

- `CI / tags` green on the stage PR and on the merge commit
- Both planted-violation steps fail-as-expected inside the job (their own step logs show the non-zero exit)
- `dkify check` green (no STALE generated bytes)
- No `[ ! -f` remains in .dk/tags.yaml (`grep -c` = 0)
- stage-status.md records PR URL + merge SHA; Next action names Stage 2

**Items:** BL-REPO-03, BL-REPO-15, BL-REPO-19, BL-HOOK-06, BL-HOOK-07, BL-HOOK-08, BL-CI-G-11, BL-CI-G-13, BL-CI-G-17, BL-CI-G-18, BL-CI-G-19, BL-CI-G-20, BL-CI-G-21, DKOS-01, DKOS-03

**Files:** `.github/workflows/ci.yaml` (new job `tags`), `.github/workflows/ci.yml` (delete lines 49-67), `.github/dkify-image.txt` (new), `scripts/ci/install-dkify.sh` (new), `.dk/tags.yaml` (guards → file_exists legs, header, SPEND label)

### Stage 2: Fail-closed sweep of DK-OS-owned CI + workflow policy lint

**Goal.** No DK-OS workflow can go green without checking: zero-suite runs, `|| true` gates, fail-open build detection and vacuous brief checks are gone, and a lint keeps them gone.

**Entry gate**

- Stage 1 merged

**Exit gate**

- `CI / workflow-policy` green, and its `--selftest` rejects every fixture under .github/fixtures/workflow-policy/bad-*
- `ci / test` no longer prints "all 0 suites passed"
- `CI / aux-tests` runs scripts/briefs/verify.test.mjs, infra/e2b/shim/test_ingest_shim.py and scripts/ci/*.test.sh
- stage-status updated

**Items:** BL-REPO-16, BL-CI-G-01, BL-CI-G-02, BL-CI-G-03, BL-CI-G-04, BL-CI-G-05, BL-CI-G-06, BL-CI-G-08, BL-CI-G-09, BL-CI-G-10, BL-CI-G-12, BL-CI-G-16, BL-WORK-13, DKOS-02, DKOS-06, DKOS-12

**Files:** `.github/scripts/check-workflow-policy.py` + `.github/fixtures/workflow-policy/*` (new), `.github/workflows/ci.yaml` (jobs `workflow-policy`, `aux-tests`, `make-guards`, `secrets`), `.github/workflows/ci.yml` (make guards, permissions, timeout, concurrency, secret-scan allowlist), `.github/workflows/build.yaml` + `scripts/ci/select-services.sh`, `.github/workflows/briefs-upstream.yaml`, `scripts/briefs/verify.mjs`, `.dk/gates.yaml`, `scripts/ci/*.test.sh`

### Stage 3: Attribution is enforced, not remembered

**Goal.** A commit whose subject or trailer says "harness/agent" but whose author is a human fails the PR; banned per-model trailers fail; agent sessions get a local commit-msg refusal.

**Entry gate**

- Stage 2 merged
- dkify ≥ 3.0.0rc3 installed on the workstation (engine merge commits carry the bot author since #260: implement.py:1980-1987, swarm.py:407)
- Cutoff date chosen (the stage-3 merge time) so pre-existing history is not re-litigated

**Exit gate**

- `CI / attribution` required-ready and green
- `node scripts/ci/check-attribution.mjs --selftest` rejects the four planted commits
- commit-msg hook installed by `make hooks` and by worktree_setup

**Items:** BL-REPO-07, BL-WORK-19, DKOS-08

**Files:** `scripts/ci/check-attribution.mjs`, `scripts/git-hooks/commit-msg`, `.github/attribution-since`, `.dk/make/dkos.mk` (target `hooks`), `.dk/config.yaml` (worktree_setup), `.dk/tags.yaml` (ATTRB), `.github/workflows/ci.yaml` (job `attribution`)

### Stage 4: Context and memory hygiene, with lints that fail

**Goal.** AGENTS.md's hand-written header is short and true; memory files have mechanical checks (unique decision IDs, lesson format, plan naming, stage-status Next action and merged SHAs, merge=union, freshness).

**Entry gate**

- Stage 3 merged

**Exit gate**

- `CI / memory-lint` and `CI / context-lint` green with selftests rejecting planted fixtures
- AGENTS.md hand header ≤ 30 lines, no path it names is missing
- Freshness check exits 2 on a shallow clone

**Items:** BL-REPO-01, BL-REPO-02, BL-REPO-04, BL-REPO-05, BL-REPO-06, BL-REPO-08, BL-REPO-10, BL-REPO-11, BL-REPO-12, BL-REPO-13, BL-REPO-14, BL-REPO-20, BL-REPO-21, BL-REPO-22, BL-WORK-05, BL-WORK-14, BL-WORK-16, DKOS-07, DKOS-13

**Files:** `AGENTS.md` (hand section), `scripts/ci/check-context.mjs`, `scripts/ci/check-memory.mjs`, `scripts/ci/check-stage-merges.mjs`, `scripts/ci/check-freshness.mjs` + `docs/reference/freshness.yaml` + `.github/freshness-baseline.txt`, `scripts/ci/check-scaffold-only.mjs`, `.dk/memory/{principles,tags}.md`, plan rename, `.github/workflows/ci.yaml` (jobs `memory-lint`, `context-lint`, `scaffold-only`)

### Stage 5: Standards pinned; unknown is red; one place per pin

**Goal.** DK Alchemy reusables run at a reviewed SHA, a missing credential turns the standards check red, and every dkify pin in the repo agrees.

**Entry gate**

- Stage 4 merged
- O-2 secrets present in dk-os (verify with a dry run on a branch)
- dk-alchemy SHA chosen (snapshot 941d24fe or newer main)

**Exit gate**

- standards.yaml has no `@main`; `dk_alchemy_ref` equals the `uses:` SHA
- `Standards / verdict` red when secrets are removed on a scratch branch (recorded)
- `node scripts/ci/check-pins.mjs --selftest` green

**Items:** BL-CI-G-07, BL-CI-G-14, BL-CI-G-25, DKOS-05, DKOS-14, DKOS-15

**Files:** `.github/workflows/standards.yaml` (SHA pins, `dk_alchemy_ref`, job `verdict`), `scripts/ci/standards-verdict.sh`, `scripts/ci/check-pins.mjs`, `.github/dependabot.yml` (comment), `.github/workflows/ci.yaml` (fresh-db-install reads the runner manifest), `CHANGELOG.md`

### Stage 6: CI talks back: annotations, step summaries, GATENEG

**Goal.** Every PR job ends with a one-screen verdict in $GITHUB_STEP_SUMMARY and every failure path names file + rule + fix; every gate has a planted negative reachable from pull_request.

**Entry gate**

- Stage 5 merged

**Exit gate**

- Every job in PR-triggered workflows writes a step summary (lint rule WP-SUMMARY green)
- `[GATENEG]` active in .dk/tags.yaml, placement check + selftest green
- A planted stale openapi.json produces `::error file=apps/api/openapi.json,title=[GENCL]::… — fix: …`

**Items:** BL-CI-G-22, BL-CI-G-24, DKOS-10

**Files:** `scripts/ci/emit.sh` + `emit.test.sh`, `scripts/ci/tags-to-annotations.mjs`, `.github/workflows/ci.yaml` (reporters, summaries, stale-client annotation), `.github/scripts/check-gateneg-placement.py`, `.dk/tags.yaml` (GATENEG), workflow-policy rule WP-SUMMARY

### Stage 7: Governance as code; one CI workflow

**Goal.** Rulesets, CODEOWNERS, PR template and labels live in the repo with drift checks; the classifier fails closed; `ci` is folded into `CI` and deleted.

**Entry gate**

- Stage 6 merged
- O-3 App/teams exist
- Decision recorded on the two-approver rule (see BL-WORK-06)

**Exit gate**

- .github/rulesets/*.json matches live (`rulesets-drift` green)
- Required contexts in the committed ruleset all appear on the stage PR
- .github/workflows/ci.yml deleted; `dkify upgrade --check` reports it as seeded-deleted, not missing
- path-classifier.yaml `enforcement: block` with every tracked top-level path classified

**Items:** BL-CI-G-15, BL-CI-G-23, BL-WORK-06, BL-WORK-07, BL-WORK-08, BL-WORK-09, BL-WORK-10, BL-WORK-15, DKOS-04, DKOS-09, DKOS-17

**Files:** `.github/rulesets/*.json`, `.github/workflows/rulesets-drift.yaml`, `.github/CODEOWNERS`, `.github/pull_request_template.md`, `scripts/ci/pr-lint.mjs`, `.github/labels.yml` + `labels-sync.yaml`, `.github/path-classifier.yaml` (block), `scripts/ci/classifier-selftest.sh`, `git rm .github/workflows/ci.yml`

### Stage 8: Adopt the dkify release (scaffold-only PR)

**Goal.** `dkify upgrade` to the release carrying D-1/D-2/D-4/D-5/D-6/D-11 lands as its own PR containing only manifest-listed files (principle 7).

**Entry gate**

- D-13 released (dkify tag + runner image)
- Stages 1-7 merged (or at least 1-4; this stage has no ordering dependency on 5-7)

**Exit gate**

- `dkify upgrade --check` prints "Up to date"
- `CI / scaffold-only` green (every changed path is in .dk/manifest.json)
- hooks in .claude/hooks/ exit 2 on block (verified by Stage 9 selftest)

**Items:** BL-REPO-18

**Bytes delivered here, proven in Stage 9:** BL-HOOK-01, -02, -03, -05, -09, -10 and -11, BL-REPO-18, BL-WORK-01, and the generated AGENTS.md wording (D-11).

**Files:** Only `dkify upgrade` output, which means files listed in `.dk/manifest.json`, plus `.dk/manifest.json` itself

### Stage 9: Post-upgrade adoption: hook selftest, test delegate, remove interims

**Goal.** The upgraded hooks are proven to block in CI, `make test` runs the real suites or fails, and the Stage 1-2 interim code is removed.

**Entry gate**

- Stage 8 merged

**Exit gate**

- `CI / hook-selftest` green; planted plan-less tasks.md edit gets exit 2
- `make test` runs `pnpm test` through DK_TEST_DELEGATE; with the delegate removed it fails
- tags.md hand section ≤ 5 lines and the tag job pin moved to the D-13 image

**Items:** BL-HOOK-01, BL-HOOK-02, BL-HOOK-03, BL-HOOK-04, BL-HOOK-05, BL-HOOK-09, BL-HOOK-10, BL-HOOK-11, BL-WORK-01

**Files:** `scripts/ci/hook-selftest.sh` + `test/fixtures/hooks/`, `.dk/make/dkos.mk` (`DK_TEST_DELEGATE`), `.github/dkify-image.txt` (re-pin to D-13), `.dk/memory/tags.md` (if D-5 leaves a hand section), remove the Stage 2 interim step names

### Stage 10: Accept dkify's sync client on POST /v1/run-sync (W5)

**Goal.** The real dkify client, pinned by SHA, syncs a finished run to /v1/run-sync as dk.run.sync.v2 in CI; the path-rewriting adapter is deleted; a v1 envelope is refused.

**Entry gate**

- D-10 released; its runner image exists
- Stage 9 merged

**Exit gate**

- `CI / contract` runs the dkify real-client suites with DKIFY_CONTRACT_REQUIRED=1 (skip = fail)
- B121 adapter removed from apps/api/test/mesh/dkify-client.contract.test.ts
- dkify-pin.json ref == runner-manifest.json sha == image pin (check-pins green)
- E2B templates rebuilt on merge (e2b-templates.yaml summary shows the new SHA)

**Items:** DKOS-11, DKOS-16

**Files:** `packages/contracts/dkify/dkify-pin.json`, `infra/e2b/runner-manifest.json`, `.dk/briefs/004-*` (re-file if needed), `apps/api/test/runs/dkify-run-sync.contract.test.ts` (new), `apps/api/test/mesh/dkify-client.contract.test.ts` (adapter removed), `.github/workflows/ci.yaml` (contract job installs dkify, `DKIFY_CONTRACT_REQUIRED=1`), `.github/dkify-image.txt`

### Stage 11: Measurement and advanced roles

**Goal.** CI run data (flake, minutes, time-to-green, ran-vs-required, annotation-led fixes) is computed weekly; advanced supervisor/critic roles and a constitution arrive or are explicitly declined.

**Entry gate**

- Stage 7 merged (ruleset required contexts known)
- Optional: D-9 released

**Exit gate**

- `ci-metrics.yaml` weekly run writes a step summary + artifact; its selftest over fixture run JSON reports the planted flake and the planted never-ran required context
- Constitution present or its pointers removed

**Items:** BL-REPO-09, BL-CI-G-26, BL-CI-G-27, BL-CI-G-28, BL-CI-G-29, BL-CI-G-30, BL-WORK-17, BL-WORK-18

**Files:** `scripts/ci/ci-metrics.mjs` + `test/fixtures/ci-metrics/`, `.github/workflows/ci-metrics.yaml`, `.dk/memory/constitution.md`, adoption of D-9 through a later scaffold-only upgrade

## Per-item detail

### Repo contract

#### BL-REPO-01: AGENTS.md

- **Tier:** minimum
- **State:** **partial**
- **Stage:** 4
- **Effort:** S
- **Arrives via:** here (merge-class file: hand section is project-owned) + dkify-upgrade for the generated block (Stage 8)
- **Depends on:** D-11 (generated line 172 wording arrives with Stage 8)

**Evidence**

- AGENTS.md:20 "This machine — `v2.5.1` at commit `043f2b2f91cd`" (manifest says 3.0.0rc2: .dk/manifest.json:2)
- AGENTS.md:29-30 lists Cursor surfaces (.cursor/ does not exist) and "no `CLAUDE.md`"; AGENTS.md:36 "there is no `CLAUDE.md`" while CLAUDE.md:2 is `@AGENTS.md` (TL-020, dkos-C-07)
- AGENTS.md:172 (generated) "an edit without a plan file is blocked" — the hook exits 1 (plan-before-edit.sh:72), contradicted (TL-045)
- AGENTS.md:38-230 generated block is otherwise accurate; manifest class merge (.dk/manifest.json:887-888)

**Target.** Hand header shaped like dkify's mechanism + DK-OS's own CLAUDE.md pointer (best-in-class: DK-OS for adoption, dkify for mechanism, best-in-class.md P2). Header content: repo role (DK-OS v3 = the control plane; Carbon is its predecessor, glossary.md), a routing table, non-skippable rules.

**Change.** Rewrite AGENTS.md lines 10-36 (the hand-written "DK tool" section; keep the agent-terminal block 1-8) to ≤ 30 lines: (1) "DK-OS v3 is the control plane: NestJS API + Next.js app; dkify is the CLI that scaffolds `.dk/` here — this repo is not the CLI." (2) routing table: task → first file (spec work → .dk/specs/<feature>/stage-status.md; CI → .github/workflows/ci.yaml; tags → .dk/tags.yaml; sandbox → packages/sandbox; run sync → apps/api/src/runs/run-sync.controller.ts). (3) non-skippable: read .dk/memory/principles.md and attribution.md; plan before 3+ steps; one session per worktree; never run kubectl apply. (4) version line replaced by "run `dkify --version`; the scaffold version is `.dk/manifest.json` → dkify_version". Delete every Cursor mention and "there is no CLAUDE.md". Add scripts/ci/check-context.mjs (Node, no deps): extracts every backticked path-like token (contains "/" or ends in .md/.yaml/.json/.sh) from AGENTS.md OUTSIDE the dk:generated markers and fails if it does not exist (allowlist: `~/...`, URLs, `<placeholders>`); fails if the hand section exceeds 40 lines; fails if a hand sentence says "no CLAUDE.md" while CLAUDE.md exists. Run it as job `CI / context-lint`.

**Negative test [GATENEG].** Planted: `node scripts/ci/check-context.mjs --selftest` copies AGENTS.md to a temp dir, appends "- Cursor — `.cursor/rules/dk.mdc`" outside the markers, and must exit 1 naming `.cursor/rules/dk.mdc`; a second fixture with the hand section padded to 41 lines must exit 1; the unmodified file must exit 0.

#### BL-REPO-02: CLAUDE.md

- **Tier:** minimum
- **State:** **met**
- **Stage:** 4
- **Effort:** S
- **Arrives via:** dkify-upgrade (merge class, .dk/manifest.json:894-895); guard is here
- **Depends on:** —

**Evidence**

- CLAUDE.md:1-5 is a generated pointer block with `@AGENTS.md` and nothing else (TL-014: only DK-OS matches; best-in-class)

**Target.** DK-OS is the best-in-class example (truth-ledger TL-014 repo_disagreement).

**Change.** No content change. Guard it: scripts/ci/check-context.mjs also fails if CLAUDE.md has any non-blank line outside the dk:generated markers or lacks `@AGENTS.md`.

**Negative test [GATENEG].** Planted: selftest appends "Always use pnpm." after the end marker of a temp CLAUDE.md → exit 1; removing `@AGENTS.md` → exit 1.

#### BL-REPO-03: .goosehints / .codex / other agent surfaces

- **Tier:** standard
- **State:** **met**
- **Stage:** 1
- **Effort:** S
- **Arrives via:** dkify-upgrade (merge/generated)
- **Depends on:** O-1

**Evidence**

- .goosehints:1-191 is exactly the dk:generated block (merge class .dk/manifest.json:871-872); .goose/recipes/ holds 21 rendered recipes
- AGENTS.md:28-31 hand text still names Cursor surfaces (fixed under BL-REPO-01)

**Target.** dkify mechanism (render_generated_block; `dkify check` fails on STALE bytes, TL-018/019).

**Change.** No content change. `dkify check` runs in `CI / tags` from Stage 1 (see BL-REPO-19), which covers .goosehints and .goose/recipes.

**Negative test [GATENEG].** Planted (Stage 1 tag job step "dkify check can fail"): append a line inside the generated block of .goosehints in the runner workspace, run `dkify check`, require non-zero, then `git checkout -- .goosehints`.

#### BL-REPO-04: .dk/memory/principles.md

- **Tier:** minimum
- **State:** **met**
- **Stage:** 4
- **Effort:** S
- **Arrives via:** here (seeded: .dk/manifest.json:379-380)
- **Depends on:** —

**Evidence**

- .dk/memory/principles.md:6-12 The Bar (Simple, Complete, Senior); :14-58 numbered rules 1-6 (58 lines)
- principles.md:24 "Present the plan, wait for approval, then execute" contradicted by dk-auto/supervisor autonomy (TL-082)
- Rule 7 (scaffold commits land alone) absent (TL-167: dkify only)

**Target.** dkify .dk/memory/principles.md rule 7 (scaffold/install commits contain only scaffold-owned files, verified with `dkify upgrade --check`).

**Change.** Edit .dk/memory/principles.md (seeded): rule 1 second paragraph → "Interactive sessions present the plan and wait for approval. Autonomous runs (dk-auto, dk-conductor) proceed without stopping and escalate only on their defined triggers." Add "### 7. Scaffold changes land alone — a `dkify upgrade` PR contains only files listed in .dk/manifest.json and is verified with `dkify upgrade --check`; CI enforces this (`CI / scaffold-only`)."

**Negative test [GATENEG].** Rule 7 is enforced by the scaffold-only check (BL-REPO-20 test). The file itself: memory-lint asserts principles.md contains "## The Bar" and numbered "### N." headings 1..7 contiguous; selftest removes "### 7." from a temp copy → exit 1.

#### BL-REPO-05: .dk/memory/lessons.md

- **Tier:** minimum
- **State:** **met**
- **Stage:** 4
- **Effort:** S
- **Arrives via:** here (seeded: .dk/manifest.json:372-373)
- **Depends on:** —

**Evidence**

- .dk/memory/lessons.md:6-16 format comment; 5 entries (:18-56), each with Context/What happened/Root cause/Lesson/Tags; 56 lines (best-in-class for size, best-in-class.md P1)

**Target.** DK-OS itself (56 lines vs dkify 504).

**Change.** Add to scripts/ci/check-memory.mjs: every `## YYYY-MM-DD — ` entry has the five bold fields in order; warn (summary only) above 150 lines so pruning is prompted.

**Negative test [GATENEG].** Planted: selftest writes a temp lessons.md with one entry lacking "**Root cause**:" → exit 1 naming the entry title; the real file → exit 0.

#### BL-REPO-06: .dk/memory/decisions.md

- **Tier:** minimum
- **State:** **partial**
- **Stage:** 4
- **Effort:** S
- **Arrives via:** here (seeded: .dk/manifest.json:352-353)
- **Depends on:** —

**Evidence**

- .dk/memory/decisions.md:7 `<!-- Next ID: D026 -->`; 25 headings D001-D025, no duplicates (checked in this pass) — but nothing in CI checks it (Alchemy has D043 ×5)

**Target.** New check (no repo has one; the rule is from repo-contract.yaml).

**Change.** scripts/ci/check-memory.mjs: parse `^## (D\d{3})`; fail on a duplicate ID, on an ID ≥ the Next ID counter, and if Next ID ≠ max+1.

**Negative test [GATENEG].** Planted: selftest duplicates the D025 heading in a temp copy → exit 1 "D025 appears 2×"; setting Next ID to D020 → exit 1.

#### BL-REPO-07: .dk/memory/attribution.md

- **Tier:** standard
- **State:** **met**
- **Stage:** 3
- **Effort:** S
- **Arrives via:** dkify-upgrade (generated)
- **Depends on:** —

**Evidence**

- .dk/memory/attribution.md:1-71 single statement of identity, generated (.dk/manifest.json:345-346); AGENTS.md:140-162 copy generated from it

**Target.** dkify (attribution resolver) — best-in-class.md P12.

**Change.** None here; enforcement is BL-WORK-19.

**Negative test [GATENEG].** Covered by BL-WORK-19 selftest (the check reads the identity and trailer from attribution.md; planted edit of the file's author line makes the selftest's "bot commit" fixture fail).

#### BL-REPO-08: .dk/memory/tags.md

- **Tier:** standard
- **State:** **partial**
- **Stage:** 4
- **Effort:** S
- **Arrives via:** here (seeded: .dk/manifest.json:393-394) until D-5 changes its class
- **Depends on:** D-5

**Evidence**

- .dk/memory/tags.md:108-161 generated block matches tags.yaml (TL-033: DK-OS best-in-class)
- tags.md:4 "Tags are enforced at CI" and :8 "Violation is a build failure" — false until Stage 1 (TL-035, dkos-TAGS-05)
- tags.md:15 Distributor preset cites `.dk/distributor/tests/` which does not exist (TL-168)

**Target.** DK-OS tags.md hand text that defers to the generated block (TL-033); dkify template change D-5.

**Change.** Stage 4 (interim, seeded file): replace tags.md lines 1-107 with 4 lines: title, "The live list is the generated block below, rendered from `.dk/tags.yaml` by `dkify tag render`.", "Active error-severity tags fail `CI / tags` on every PR and main push.", "Guidelines that cannot be checked go in `.dk/memory/constitution.md`." Delete the Distributor preset. Stage 9: accept D-5's template if it makes the file generated.

**Negative test [GATENEG].** Planted: check-memory.mjs compares the generated block of tags.md with `dkify tag render --stdout` output (run in `CI / tags` where dkify exists); selftest flips one tag title inside the block → exit 1. A path lint (check-context.mjs run over tags.md too) fails on `.dk/distributor/tests/`.

#### BL-REPO-09: .dk/memory/constitution.md

- **Tier:** advanced
- **State:** **missing**
- **Stage:** 11
- **Effort:** S
- **Arrives via:** here (project file; dkify ships constitution-template.md only as a template)
- **Depends on:** —

**Evidence**

- .dk/memory/constitution.md absent; .dk/tags.yaml:9 and tags.md:4 send guidelines there (TL-037)

**Target.** dk-alchemy/.dk/memory/constitution.md (76 lines, 10 non-negotiables, TL-137).

**Change.** Advanced tier. Either (a) create .dk/memory/constitution.md ≤ 40 lines holding the guidelines that have no command today (e.g. "never merge an ArgoCD hook while the overlay renders a placeholder tag" lessons.md:23; "reach for Doppler, never a Secret"), each with "why" and "guideline, not a tag"; or (b) delete the two pointers. Recommend (a) and list it in AGENTS.md's routing table.

**Negative test [GATENEG].** Planted: check-context.mjs path lint over .dk/tags.yaml comments + tags.md: a pointer to a missing .dk/memory/*.md fails (selftest deletes constitution.md in a temp tree → exit 1).

#### BL-REPO-10: .dk/plans/YYYY-MM-DD-<topic>.md

- **Tier:** minimum
- **State:** **partial**
- **Stage:** 4
- **Effort:** S
- **Arrives via:** here (project files)
- **Depends on:** —

**Evidence**

- .dk/plans/README.md:8 convention `YYYY-MM-DD-<short-topic>.md`; 5 of 6 plans conform
- .dk/plans/dk-os_v3_architecture_decisions_135f8415.plan.md violates the naming
- NOTES.md (114 lines) at repo root is the agent-terminal progress file (AGENTS.md:6), not a plan

**Target.** repo-contract rule alch-D-17 (never at repo root).

**Change.** `git mv .dk/plans/dk-os_v3_architecture_decisions_135f8415.plan.md .dk/plans/2026-09-24-v3-architecture-decisions.md` (date from its first commit) and update inbound links (grep). check-memory.mjs: every .dk/plans/*.md except README.md matches `^\d{4}-\d{2}-\d{2}-[a-z0-9-]+\.md$`; no `*.plan.md`, `plan*.md` or `todo.md` at repo root.

**Negative test [GATENEG].** Planted: selftest creates `.dk/plans/misc-notes.md` and `./foo.plan.md` in a temp tree → exit 1 naming both.

#### BL-REPO-11: .dk/specs/<NNN-feature>/{spec,plan,tasks}.md

- **Tier:** standard
- **State:** **met**
- **Stage:** 4
- **Effort:** S
- **Arrives via:** n-a (convention; guard here)
- **Depends on:** —

**Evidence**

- .dk/specs/002-dkos-v3-platform/ and 003-enable-dkify-enrollment/ each hold spec.md, plan.md, tasks.md (listing in this pass)

**Target.** dkify pipeline layout.

**Change.** None. check-memory.mjs asserts each .dk/specs/NNN-*/ dir with tasks.md also has spec.md and plan.md.

**Negative test [GATENEG].** Planted: selftest creates .dk/specs/999-x/tasks.md alone → exit 1.

#### BL-REPO-12: .dk/specs/<NNN-feature>/stage-status.md

- **Tier:** standard
- **State:** **met**
- **Stage:** 4
- **Effort:** S
- **Arrives via:** here (feature files; dk-stage body is generated)
- **Depends on:** —

**Evidence**

- .dk/specs/003-enable-dkify-enrollment/stage-status.md:163 `## Next action` non-empty; :22-24 PR URL + merge SHA; 002 stage-status.md:349 (TL-078, best-in-class P8)
- .claude/skills/dk-stage/SKILL.md:67 "Never leave it empty" — prose only

**Target.** DK-OS (best-in-class for P8).

**Change.** check-memory.mjs: each stage-status.md has a `## Next action` section whose first non-blank line is not empty/"TBD"/"none"; every stage heading marked ✅ carries a `**PR**:` line with a 40-hex merge SHA (verified against main in BL-WORK-05).

**Negative test [GATENEG].** Planted: selftest blanks the Next action body of a temp stage-status.md → exit 1; removes the SHA from a ✅ stage → exit 1.

#### BL-REPO-13: .dk/specs/<NNN-feature>/memory/{context,blockers,changelog}.md

- **Tier:** advanced
- **State:** **met**
- **Stage:** 4
- **Effort:** S
- **Arrives via:** dkify-upgrade (merge class .gitattributes)
- **Depends on:** —

**Evidence**

- .gitattributes:3-6 `.dk/specs/*/memory/{blockers,context,changelog}.md merge=union` (dkos-C-02, TL-138); merge class in manifest (:659-660)

**Target.** DK-OS (best-in-class P1).

**Change.** None. check-memory.mjs runs `git check-attr merge -- .dk/specs/*/memory/*.md` and requires `union` for the three names.

**Negative test [GATENEG].** Planted: selftest runs the check in a temp git repo whose .gitattributes lacks the changelog line → exit 1.

#### BL-REPO-14: .dk/plans/work-orders/

- **Tier:** advanced
- **State:** **met**
- **Stage:** 4
- **Effort:** S
- **Arrives via:** here (project files)
- **Depends on:** —

**Evidence**

- .dk/plans/work-orders/ holds 3 addressed work orders, e.g. 2026-09-24-dkify-split-and-enrolment.md:5 `**To**: data-kinetic/dkify` (TL-010)

**Target.** DK-OS (best-in-class).

**Change.** None. check-memory.mjs: each work-orders/*.md has `**To**:` and `**From**:` lines and dated filename.

**Negative test [GATENEG].** Planted: selftest drops `**To**:` from a temp work order → exit 1.

#### BL-REPO-15: .dk/tags.yaml

- **Tier:** minimum
- **State:** **partial**
- **Stage:** 1
- **Effort:** S
- **Arrives via:** here (seeded: .dk/manifest.json:547-548)
- **Depends on:** —

**Evidence**

- .dk/tags.yaml:1 spells the schema `dk-tags.v1` (TL-039: canonical dk.tags.v1)
- .dk/tags.yaml:9 points to a non-existent constitution.md
- 15 of 21 active tags guarded by `[ ! -f … ] ||` (BL-CI-G-13), SPEND labelled hard (BL-CI-G-20)

**Target.** dk-alchemy/.dk/tags.yaml (12 active, error severity, origins in comments; best-in-class P3).

**Change.** Edit .dk/tags.yaml header line 1 → `# Principle tags and efficiency budgets — dk.tags.v1`; lines 44-47 comment rewritten to "Every command leg is paired with a file_exists leg; a missing target fails the tag." The guard and budget changes are specified under BL-CI-G-13 and BL-CI-G-20.

**Negative test [GATENEG].** Covered by the Stage 1 planted steps (BL-CI-G-13, BL-CI-G-21).

#### BL-REPO-16: .dk/gates.yaml

- **Tier:** standard
- **State:** **partial**
- **Stage:** 2
- **Effort:** S
- **Arrives via:** here (seeded: .dk/manifest.json:324-325)
- **Depends on:** —

**Evidence**

- .dk/gates.yaml:35-42 pnpm gate with must_exit, timeout_s 600, min_tests 1, forbid_output "No test files found" (TL-055)
- gates.yaml:36 command starts `[ ! -f package.json ] && exit 0;` — deleting package.json turns the gate green (same pattern as BL-CI-G-13)
- .dk/config.yaml:89-93 jev mode enforce, on_error: open (semantic gate, deliberately not a hard gate)

**Target.** DK-OS gates.yaml (min_tests + forbid_output) is already the reference.

**Change.** Edit gates.yaml:36: drop `[ ! -f package.json ] && exit 0;` and the `if [ -x scripts/test-db.sh ]` guard → `bash -c 'set -euo pipefail; DKOS_TEST_DATABASE_URL=$(bash scripts/test-db.sh); export DKOS_TEST_DATABASE_URL; pnpm install --prefer-offline --silent && pnpm -s run lint && pnpm -s run typecheck && pnpm -s run test'` (drop `--if-present`: all three scripts exist in package.json:11-14). Leave jev on_error: open and say so in a comment ("advisory by design; lessons pattern 3").

**Negative test [GATENEG].** Planted: scripts/ci/gates-selftest.sh (run in `CI / aux-tests`) extracts the pnpm gate command with `yq`/node, runs it in a temp copy of the tree with package.json removed and requires non-zero; also runs it with a `forbid_output` string injected via a stub `pnpm` on PATH that prints "No test files found" and requires dkify's gate evaluator to reject (skip this half if dkify exposes no gate-eval command; do not invent one).

#### BL-REPO-17: .dk/models.yaml

- **Tier:** standard
- **State:** **met**
- **Stage:** none (met; guarded by dkify tests or existing DK-OS tests)
- **Effort:** S
- **Arrives via:** here (seeded .dk/models.yaml:400-401); lane renames arrive via dkify upgrade
- **Depends on:** —

**Evidence**

- .dk/models.yaml:3-7 lanes fast/docs/mid/premium/judge; :40-43 `inherit: defaults` (TL-087: canonical 3.0 names)
- .dk/distributor.yaml routes by lane (routes.by_task_kind: fast/mid/premium/docs/judge)

**Target.** dkify config/lane_migrate.py (lanes are canonical; truth ledger overrides the manifest's impl-premium/docs-cheap names).

**Change.** None.

**Negative test [GATENEG].** dkify-side (lane resolution tests). Local guard: `CI / tags` runs `dkify config validate` only if that command exists in the pinned dkify — otherwise no DK-OS test (do not invent a command).

#### BL-REPO-18: .claude/settings.json

- **Tier:** minimum
- **State:** **partial**
- **Stage:** 8
- **Effort:** S
- **Arrives via:** dkify-upgrade (merge class .dk/manifest.json:44-45)
- **Depends on:** D-2, D-13

**Evidence**

- .claude/settings.json:5 PreToolUse matcher "Edit|Write" (no MultiEdit) while PostToolUse :51 has "Edit|Write|MultiEdit"
- SessionStart :18-37, SessionEnd :38-48 wired (dkos-B-01)

**Target.** dkify .claude/settings.json (hooks best-in-class; identical wiring, TL-040/148) + D-2.

**Change.** No hand edit (merge block is regenerated). Take D-2 in the Stage 8 upgrade.

**Negative test [GATENEG].** Stage 9 hook-selftest: a MultiEdit payload for `.dk/specs/999-noplan/tasks.md` fed to every PreToolUse command listed in settings.json for tool "MultiEdit" (parse the matcher regex with node) must produce exit 2; today the matcher does not match and the test fails.

#### BL-REPO-19: .dk/manifest.json

- **Tier:** standard
- **State:** **partial**
- **Stage:** 1
- **Effort:** S
- **Arrives via:** here (CI job); manifest itself via dkify
- **Depends on:** O-1

**Evidence**

- .dk/manifest.json:2 dkify_version 3.0.0rc2; 122 entries with class+sha256 (dkos-C-06)
- No workflow runs `dkify check` or `dkify upgrade --check` (grep of .github/workflows)

**Target.** dkify/src/dkify/check.py (`dkify check` fails on STALE bytes, TL-018/019).

**Change.** In the Stage 1 `CI / tags` job, after installing dkify, run `dkify check` before the tag check. From Stage 8 onward also run `dkify upgrade --check` and require "Up to date" only on PRs labelled `scaffold` (otherwise a new upstream release would redden unrelated PRs).

**Negative test [GATENEG].** Planted step "dkify check can fail": append `# drift` to .dk/templates/plan-template.md (generated) in the runner workspace, run `dkify check`, require non-zero, restore with `git checkout --`.

#### BL-REPO-20: Scaffold/install commits contain only scaffold-owned files and land as their own PR (dkify principle 7).

- **Tier:** standard
- **State:** **partial**
- **Stage:** 4
- **Effort:** S
- **Arrives via:** here (project CI)
- **Depends on:** —

**Evidence**

- Upgrade commits mixed with other work: DK-OS-v3.gitlog:34 "Drop Cursor and upgrade the dkify instance to 3.0.0rc2", :141 "dkify upgrade to 3.0.0rc1 (a900122); worktree setup hook", :460 "Upgrade dkify to 0d8f940 (#363…); note prod host collision"
- DK-OS principles.md has no rule 7 (TL-167)

**Target.** dkify principles.md rule 7 (procedure); no repo enforces it in CI — new check.

**Change.** scripts/ci/check-scaffold-only.mjs, job `CI / scaffold-only` on pull_request: compute changed files (base...head); if any changed file is a `generated`-class entry in .dk/manifest.json (or .dk/manifest.json itself changed), then every changed file must be a manifest entry, .dk/manifest.json, or under .dk/.upgrade-backup/ (gitignored); else exit 1 listing the non-scaffold files. Add principles.md rule 7 (BL-REPO-04).

**Negative test [GATENEG].** Planted: selftest feeds (a) {.claude/hooks/tag-check.sh, apps/api/src/main.ts} → exit 1; (b) {.claude/hooks/tag-check.sh, .dk/manifest.json} → exit 0; (c) {apps/api/src/main.ts} → exit 0.

#### BL-REPO-21: Put .dk/memory under the freshness gate (Alchemy exempts it today, alch-C-05).

- **Tier:** standard
- **State:** **missing**
- **Stage:** 4
- **Effort:** M
- **Arrives via:** here (project CI)
- **Depends on:** —

**Evidence**

- No freshness gate in DK-OS (.github/workflows has none); .dk/memory files are never dated-checked
- AGENTS.md:20 still says v2.5.1 four days after the 3.0.0rc2 upgrade — the drift a freshness rule catches

**Target.** dk-alchemy/.github/scripts/check-freshness.py (rule table + shrink-only baseline; status/filename-date rules; exit 2 on shallow clone) — port the pattern at DK-OS size, and do not exempt .dk/memory (the Alchemy hole, alch-C-05).

**Change.** Add scripts/ci/check-freshness.mjs + docs/reference/freshness.yaml (rule table) + .github/freshness-baseline.txt (shrink-only). Rules: `.dk/memory/*.md` → last commit ≤ 30 days OR a `_Last verified: YYYY-MM-DD_` footer ≤ 30 days; `.dk/plans/*.md` → `**Status**: active|done|superseded` in the first 20 lines, and active plans ≤ 21 days old (filename date); `.dk/specs/*/spec.md` → `**Status**:` present. `git rev-parse --is-shallow-repository` = true → exit 2 "fetch-depth: 0 required". Job `CI / memory-lint` checks out with fetch-depth 0. Baseline starts with today's findings and may only shrink (a PR that adds a line fails).

**Negative test [GATENEG].** Planted: selftest (1) temp repo with a memory file whose last commit is backdated 40 days via GIT_COMMITTER_DATE → exit 1; (2) same with a fresh `_Last verified_` footer → exit 0; (3) `git clone --depth 1` of the temp repo → exit 2; (4) a baseline file with one added line vs HEAD~ → exit 1.

#### BL-REPO-22: .dk/** except .dk/*.sqlite, raw run logs, .venv

- **Tier:** standard
- **State:** **met**
- **Stage:** 4
- **Effort:** S
- **Arrives via:** dkify-upgrade (merge class .gitignore)
- **Depends on:** —

**Evidence**

- .gitignore:8-12 ignores .dk/telemetry/, .dk/runs/, .dk/dkify.sqlite{,-wal,-shm}; :23 .dk/.venv/; :78 .dk/.upgrade-backup/; everything else under .dk/ tracked (TL-007)

**Target.** dkify scaffold .gitignore block.

**Change.** None. check-memory.mjs asserts `git check-ignore -q .dk/dkify.sqlite` and that `git ls-files .dk/memory .dk/specs .dk/tags.yaml` is non-empty.

**Negative test [GATENEG].** Planted: selftest in a temp repo whose .gitignore lacks `.dk/dkify.sqlite` → exit 1.

### Hook contract

#### BL-HOOK-01: An edit under .dk/specs/<feature>/ needs that feature's plan.md; pre-plan artifacts (spec.md, clarify output, plan.md) are exempt.

- **Tier:** minimum
- **State:** **partial**
- **Stage:** 9
- **Effort:** S
- **Arrives via:** dkify-upgrade (generated)
- **Depends on:** D-1, D-2, D-13

**Evidence**

- .claude/hooks/plan-before-edit.sh:66-72 prints BLOCKED then `exit 1` (non-blocking in Claude Code; dkos-B-02/B-04, TL-042)
- plan-before-edit.sh:25-27 + :75-108: for code paths any plan anywhere passes (T131, TL-081)
- .claude/settings.json:5 matcher lacks MultiEdit
- hook is generated: .dk/manifest.json:12-13

**Target.** dkify/.claude/hooks/plan-before-edit.sh (identical today, TL-148) after D-1.

**Change.** Nothing hand-edited (generated). Stage 8 takes D-1+D-2; Stage 9 adds scripts/ci/hook-selftest.sh and job `CI / hook-selftest`.

**Negative test [GATENEG].** Planted (hook-selftest.sh): in a temp copy of the repo with no .dk/specs/999-noplan/plan.md, pipe `{"tool_name":"Edit","tool_input":{"file_path":"<tmp>/.dk/specs/999-noplan/tasks.md"}}` into `bash .claude/hooks/plan-before-edit.sh` → exit must be 2 and stderr must contain "BLOCKED"; the same payload for `spec.md` → exit 0. Against today's hook the first assertion fails (exit 1), which is the point.

#### BL-HOOK-02: Warn when a write lands outside the session's project; a hook cannot judge whether that is instrumental or a new mandate.

- **Tier:** standard
- **State:** **partial**
- **Stage:** 9
- **Effort:** S
- **Arrives via:** dkify-upgrade (generated)
- **Depends on:** D-12, D-13

**Evidence**

- .claude/hooks/cross-repo-edit.sh:9-14 warns by design; :30-41 writes the warning to stderr and exits 0
- Claude Code shows stderr of an exit-0 PreToolUse hook to the user, not the model — so the question never reaches the agent (inference in this pass; verify against the hook docs before acting)

**Target.** dkify hook + D-12.

**Change.** No hand edit (generated). If D-12 ships, it arrives with the Stage 8 upgrade. If the docs check shows stderr does reach the model, mark this met and drop D-12.

**Negative test [GATENEG].** hook-selftest.sh: payload with file_path `/tmp/other-repo/x.ts` and a stub `dkify` on PATH whose `namespace owns` exits 1 → hook must exit 0 AND emit the warning on the channel D-12 chooses (JSON stdout with permissionDecision "ask" or equivalent); assert on that output.

#### BL-HOOK-03: Run `dkify tag check --changed --severity error`; on failure tell the agent to fix the violation or change the tag, never to switch it off.

- **Tier:** minimum
- **State:** **partial**
- **Stage:** 9
- **Effort:** S
- **Arrives via:** dkify-upgrade (generated)
- **Depends on:** D-1, D-13

**Evidence**

- .claude/hooks/tag-check.sh:21 `command -v dkify … || exit 0` (silent when dkify is absent)
- tag-check.sh:26-32 blocks with `exit 1` (PostToolUse exit 1 is not fed back to the model; dkos-B-04)
- tag-check.sh:30-31 already says "do not switch a tag off"

**Target.** dkify tag-check.sh after D-1.

**Change.** Stage 8 upgrade (generated file).

**Negative test [GATENEG].** hook-selftest.sh: (1) PATH without dkify → exit 2 and stderr "dkify not installed"; (2) stub dkify whose `tag check` exits 1 → exit 2 with "BLOCKED by a principle tag"; (3) stub exiting 0 → exit 0.

#### BL-HOOK-04: Name the session for its mandate (<org>/[<program>/]<project>/<focus>); append spawn to ~/.dk/sessions.jsonl; brief cross-repo status.

- **Tier:** standard
- **State:** **met**
- **Stage:** 9
- **Effort:** S
- **Arrives via:** dkify-upgrade (generated)
- **Depends on:** —

**Evidence**

- .claude/settings.json:18-37 SessionStart → session-name.sh + distributor-status-brief.sh
- session-name.sh:44-48 records spawn to ~/.dk/sessions.jsonl via `dkify namespace record spawn` and prints the name prefix
- mesh is off (.dk/config.yaml:12-13) so the distributor brief is the cross-repo status

**Target.** dkify (TL-040).

**Change.** None.

**Negative test [GATENEG].** hook-selftest.sh: stub dkify whose `namespace resolve` prints `data-kinetic/dk-os` → stdout contains "data-kinetic/dk-os/<focus>" and the stub records a `namespace record spawn` call; stub exiting 2 → stdout names the missing namespace command.

#### BL-HOOK-05: The harness, not the agent, records session close (P7). Alchemy defines no SessionEnd hook today (alch-B-06).

- **Tier:** standard
- **State:** **met**
- **Stage:** 9
- **Effort:** S
- **Arrives via:** dkify-upgrade (generated)
- **Depends on:** —

**Evidence**

- .claude/settings.json:38-48 SessionEnd → session-end.sh
- session-end.sh:2 "Writes the `close` record, and is the ONLY thing that does"; :18 exits 0 without dkify (records nothing — not stated in the header)

**Target.** dkify session-end.sh (DK-OS already has it; Alchemy does not, alch-B-06).

**Change.** None here; D-1 also adds the header limit line (BL-HOOK-10).

**Negative test [GATENEG].** hook-selftest.sh: payload `{"session_id":"s1"}` with stub dkify → stub logs `namespace session-end --ref s1`; empty session_id → no call, exit 0.

#### BL-HOOK-06: sed -i / shell writes bypass Edit|Write matchers -> CI tag check over the whole tree

- **Tier:** standard
- **State:** **missing**
- **Stage:** 1
- **Effort:** M
- **Arrives via:** here (project CI)
- **Depends on:** O-1

**Evidence**

- tag-check.sh:10-11 admits `sed -i` walks past the Edit|Write matcher
- The CI whole-tree check that closes that bypass is a no-op: .github/workflows/ci.yml:55-57 exits 0 because dkify is never installed (TL-044, ci-emissions S1)

**Target.** dk-alchemy/.github/workflows/principle-tags.yaml:49-63 (pinned image, whole tree, planted violation).

**Change.** Stage 1 `CI / tags` job (spec under BL-CI-G-21) runs `dkify tag check --severity error` over the whole tree on every PR and main push.

**Negative test [GATENEG].** Planted NOLOG violation step (BL-CI-G-21) proves a file changed by any means (the step writes it with printf, not an agent edit) is caught.

#### BL-HOOK-07: Codex and Goose have no hooks -> same CI gates apply to every PR regardless of author

- **Tier:** standard
- **State:** **partial**
- **Stage:** 1
- **Effort:** S
- **Arrives via:** here
- **Depends on:** —

**Evidence**

- CI runs on every PR regardless of author (ci.yaml:36-39 unfiltered), but the gates that stand in for hooks are no-ops (tags, ci.yml:55-67) and attribution is unchecked
- .dk/config.yaml:2-4 agents claude + goose; AGENTS.md:173 "goose cannot enforce it"

**Target.** dk-alchemy principle-tags.yaml pattern.

**Change.** Closed by Stage 1 (tags), Stage 3 (attribution) and Stage 6 (GATENEG). No separate change.

**Negative test [GATENEG].** The Stage 1 planted steps run on every PR, including Goose- or Codex-authored ones; Stage 3 selftest includes a fixture commit authored by the bot with a Goose-style message.

#### BL-HOOK-08: hooks exit 0 when dkify is missing -> CI runs dkify from a pinned image

- **Tier:** standard
- **State:** **missing**
- **Stage:** 1
- **Effort:** S
- **Arrives via:** here (project CI)
- **Depends on:** O-1

**Evidence**

- cross-repo-edit.sh:18, session-end.sh:18, session-name.sh:22, tag-check.sh:21 all `exit 0` when dkify is absent (dkos-B-07)
- ci.yml:55-57 same pattern in CI

**Target.** dk-alchemy/.github/workflows/principle-tags.yaml:9-11,49-63 (org tooling from a SHA-pinned runner image).

**Change.** Stage 1: `CI / tags` installs dkify from the pinned image and fails if `dkify --version` fails. Hooks keep their local exit-0 for non-gating hooks (session naming) and move to exit 2 for tag-check via D-1.

**Negative test [GATENEG].** Planted: in `CI / tags`, a step runs the install block with DKIFY_IMAGE set to a non-existent tag and requires the step script (extracted to scripts/ci/install-dkify.sh) to exit non-zero — `bash scripts/ci/install-dkify.sh ghcr.io/data-kinetic/dkify:does-not-exist` must fail.

#### BL-HOOK-09: Hooks are plain bash, read the JSON payload from stdin, and never discard it (the old hook `cat > /dev/null`-ed the path it needed).

- **Tier:** standard
- **State:** **met**
- **Stage:** 9
- **Effort:** S
- **Arrives via:** dkify-upgrade (generated)
- **Depends on:** —

**Evidence**

- plan-before-edit.sh:30, cross-repo-edit.sh:17, session-end.sh:17, session-name.sh:21 read `payload=$(cat)`; tag-check.sh does not need the payload (uses --changed) (TL-050)

**Target.** dkify hooks (best-in-class).

**Change.** None.

**Negative test [GATENEG].** hook-selftest.sh feeds a payload whose file_path is the only signal (a plan-less feature path) — a hook that discards stdin would exit 0 and fail the assertion.

#### BL-HOOK-10: Each hook's header states what it cannot catch.

- **Tier:** standard
- **State:** **partial**
- **Stage:** 9
- **Effort:** S
- **Arrives via:** dkify-upgrade (generated)
- **Depends on:** D-1

**Evidence**

- plan-before-edit.sh:25-27, tag-check.sh:10-11, cross-repo-edit.sh:9-14, session-name.sh:17-18 state limits
- session-end.sh header (:2-14) does not say it records nothing when dkify is absent (:18)

**Target.** dkify hooks.

**Change.** Ask dkify (fold into D-1) for one line in session-end.sh: "LIMIT: without dkify on PATH no close is recorded." Arrives in Stage 8.

**Negative test [GATENEG].** hook-selftest.sh greps each .claude/hooks/*.sh header (lines before `set -`) for "LIMIT"/"cannot"/"HONEST LIMIT"/"does not"; a header without one fails (selftest: temp hook with a bare header → exit 1).

#### BL-HOOK-11: Tests assert the blocking exit code (today tests pin 1 — change to 2).

- **Tier:** standard
- **State:** **missing**
- **Stage:** 9
- **Effort:** S
- **Arrives via:** dkify-upgrade (tests in dkify) + here (selftest)
- **Depends on:** D-1, D-13

**Evidence**

- No hook tests in DK-OS; dkify/tests/test_plan_hook.py:41,60,83,94 assert returncode == 1 (gaps #1)

**Target.** dkify tests after D-1 (pin 2).

**Change.** dkify pins exit 2 in its own tests (D-1). DK-OS adds scripts/ci/hook-selftest.sh (Stage 9) so the shipped bytes are proven in this repo, not only in dkify.

**Negative test [GATENEG].** The hook-selftest assertions above; planted: running hook-selftest.sh against the pre-upgrade hook (kept as a fixture copy under test/fixtures/hooks/plan-before-edit.exit1.sh) must FAIL — the selftest proves it can tell exit 1 from exit 2.

### CI gate contract

#### BL-CI-G-01: A pull_request trigger is never restricted by base branch.

- **Tier:** minimum
- **State:** **met**
- **Stage:** 2
- **Effort:** S
- **Arrives via:** here (project CI)
- **Depends on:** —

**Evidence**

- ci.yaml:36-39, ci.yml:25-28, standards.yaml:25-27: `pull_request:` with no branches (unguarded — nothing checks it)

**Target.** dk-alchemy/.github/scripts/check-pr-trigger-policy.py + ci-trigger-policy.yaml (itself unfiltered).

**Change.** Port check-pr-trigger-policy.py into .github/scripts/check-workflow-policy.py rule WP-TRIGGER (pull_request/pull_request_target may not carry `branches:`/`branches-ignore:`). Job `CI / workflow-policy` (no paths filter).

**Negative test [GATENEG].** Planted: `python3 .github/scripts/check-workflow-policy.py --selftest` runs over .github/fixtures/workflow-policy/bad-trigger.yaml (`pull_request: {branches: [main]}`) and must exit 1 naming it; good-*.yaml must exit 0.

#### BL-CI-G-02: Workflows that provide a required check carry no `paths:` filter; never rename them (add jobs instead).

- **Tier:** minimum
- **State:** **met**
- **Stage:** 2
- **Effort:** S
- **Arrives via:** here (project CI)
- **Depends on:** —

**Evidence**

- No PR workflow providing checks has `paths:` (ci.yaml, ci.yml, standards.yaml); e2b-templates.yaml:116-119 has paths but is push-only
- Required contexts are not in the repo (rulesets live in the UI; ci-emissions §5)

**Target.** dk-alchemy convention (codeql.yml L6-14, prose there too).

**Change.** Stage 2: WP-PATHS forbids `paths:`/`paths-ignore:` on any workflow with a pull_request trigger unless it carries `# dk:not-required` on the `on:` line. Stage 7: WP-PATHS reads .github/rulesets/*.json required contexts and forbids paths on any workflow producing one; WP-NAMES forbids renaming a workflow whose name prefixes a required context.

**Negative test [GATENEG].** Planted: fixture bad-paths.yaml (pull_request with paths, no marker) → exit 1; Stage 7 fixture ruleset requiring "CI / test" + fixture workflow renamed to "Tests" → exit 1.

#### BL-CI-G-03: group: ${{ github.workflow }}-${{ github.ref }}; cancel-in-progress only for pull_request. Never cancel main/schedule — a cancelled main run reads as verified.

- **Tier:** minimum
- **State:** **partial**
- **Stage:** 2
- **Effort:** S
- **Arrives via:** here (seeded ci.yml .dk/manifest.json:666-667; other workflows project-owned)
- **Depends on:** —

**Evidence**

- ci.yaml:44-46, standards.yaml concurrency, build.yaml:35-39 correct
- ci.yml has no concurrency (ci-emissions §1 row 4)
- briefs-upstream.yaml:35-37 `cancel-in-progress: true` on a schedule-triggered workflow

**Target.** dk-alchemy principle-tags.yaml:27-32 block (verbatim).

**Change.** ci.yml: add top-level `concurrency: {group: ${{ github.workflow }}-${{ github.ref }}, cancel-in-progress: ${{ github.event_name == 'pull_request' }}}`. briefs-upstream.yaml:35-37 → `cancel-in-progress: false`. Rule WP-CONC: every workflow with pull_request or push:main has concurrency; cancel-in-progress must be `false` or exactly the pull_request expression.

**Negative test [GATENEG].** Planted: fixture bad-concurrency.yaml (`cancel-in-progress: true` + push:main) → exit 1; missing concurrency → exit 1.

#### BL-CI-G-04: timeout-minutes on every job

- **Tier:** minimum
- **State:** **partial**
- **Stage:** 2
- **Effort:** S
- **Arrives via:** here
- **Depends on:** —

**Evidence**

- ci.yml:31-32 job `test` has no timeout-minutes (6 h default)
- All other jobs have timeouts (ci.yaml:51,126,174; build.yaml:44,78; briefs:42; e2b:136); standards jobs are `uses:` calls (timeout not allowed)

**Target.** dk-alchemy (58/59 files).

**Change.** ci.yml job test: `timeout-minutes: 15`. Rule WP-TIMEOUT: every job without `uses:` has timeout-minutes ≤ 60.

**Negative test [GATENEG].** Planted: fixture bad-timeout.yaml → exit 1.

#### BL-CI-G-05: top-level permissions: contents: read; widen per job

- **Tier:** minimum
- **State:** **partial**
- **Stage:** 2
- **Effort:** S
- **Arrives via:** here
- **Depends on:** —

**Evidence**

- ci.yml declares no permissions (repo default token scope)
- build.yaml:30-33 grants packages: write + id-token: write at workflow level (detect job gets them too)
- ci.yaml:41-42, standards, briefs, e2b correct

**Target.** dk-alchemy principle-tags.yaml:23-25.

**Change.** ci.yml: top-level `permissions: {contents: read}`. build.yaml: top-level `permissions: {contents: read}`; job build: `permissions: {contents: read, packages: write, id-token: write}`. Rule WP-PERMS: top-level permissions present and equal to `contents: read` (or `{}`); anything wider only per job.

**Negative test [GATENEG].** Planted: fixture bad-perms.yaml (no top-level permissions) and bad-perms-wide.yaml (top-level packages: write) → exit 1 each.

#### BL-CI-G-06: Third-party actions pinned by full SHA + version comment; grouped Dependabot

- **Tier:** minimum
- **State:** **met**
- **Stage:** 2
- **Effort:** S
- **Arrives via:** here
- **Depends on:** —

**Evidence**

- 23/26 `uses:` pinned by full SHA + version comment (e.g. ci.yaml:84); grouped weekly Dependabot .github/dependabot.yml:6-15 (TL-094: DK-OS best-in-class); the 3 unpinned are the @main reusables (BL-CI-G-07)

**Target.** DK-OS itself.

**Change.** Rule WP-PIN: every `uses:` that is not `./…` is `owner/repo[/path]@<40-hex>` followed by `# v…` or `# main@YYYY-MM-DD`.

**Negative test [GATENEG].** Planted: fixture bad-pin.yaml (`actions/checkout@v4`) → exit 1; `@<sha>` without comment → exit 1.

#### BL-CI-G-07: Org tooling consumed as a pinned image digest, never a moving tag

- **Tier:** standard
- **State:** **partial**
- **Stage:** 5
- **Effort:** S
- **Arrives via:** here (project CI)
- **Depends on:** O-1, A-1

**Evidence**

- dkify is not consumed in CI at all (ci.yml:55-57); E2B builds pin dkify by SHA (infra/e2b/runner-manifest.json:9-11, e2b-templates.yaml:155-161) — good
- standards.yaml:44,58,66 call dk-alchemy reusables `@main` (TL-101, ci-emissions S6)

**Target.** dk-alchemy/.github/workflows/principle-tags.yaml:55-60 (dkify runner image by SHA); DK-OS packages/contracts/dkify/dkify-pin.json (digest pins).

**Change.** Stage 1: tag job consumes `ghcr.io/data-kinetic/dkify:abe65074b6e2a94ac4a26f82c5cdaa01082a558e@sha256:<digest>` (tag = full dkify SHA, plus digest). Stage 5: standards.yaml `uses: data-kinetic/dk-alchemy/.github/workflows/consumer-standards-check.yaml@<alchemy-sha> # main@<date>` (same for coupling, enrollment) and `with: dk_alchemy_ref: <alchemy-sha>`; dependabot.yml comment line 3 changed to say reusables are pinned and bumped by the actions group; scripts/ci/check-pins.mjs fails if any `dk_alchemy_ref` differs from its `uses:` SHA, or if the dkify image SHA in ci.yaml differs from a single `.github/dkify-image.txt` source.

**Negative test [GATENEG].** Planted: check-pins.mjs --selftest: fixture workflow with `uses: …@<sha1>` and `dk_alchemy_ref: <sha2>` → exit 1; `@main` → exit 1; image line in a workflow differing from .github/dkify-image.txt → exit 1.

#### BL-CI-G-08: Bot PRs opened with a GitHub App token (GITHUB_TOKEN PRs trigger no checks)

- **Tier:** standard
- **State:** **n-a**
- **Stage:** 2
- **Effort:** S
- **Arrives via:** here
- **Depends on:** —

**Evidence**

- DK-OS has no bot that opens PRs (no version bot, no label/ruleset bots); Dependabot is GitHub-native and triggers checks

**Target.** dk-alchemy assign-version.yaml (App-token PRs).

**Change.** None now. Rule WP-BOTPR added anyway: a workflow step that runs `gh pr create` or uses peter-evans/create-pull-request must take its token from actions/create-github-app-token, never GITHUB_TOKEN — so the first bot added later is born compliant.

**Negative test [GATENEG].** Planted: fixture bad-botpr.yaml (`gh pr create` with `GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}`) → exit 1.

#### BL-CI-G-09: `|| true` on a gating command (Alchemy lint: yamllint || true, then grep 'error')

- **Tier:** minimum
- **State:** **partial**
- **Stage:** 2
- **Effort:** S
- **Arrives via:** here (seeded ci.yml + project workflows)
- **Depends on:** —

**Evidence**

- build.yaml:61 `changed_files="$(git diff --name-only HEAD^ HEAD || true)"` (gating input)
- ci.yml:98 `| grep -v 'placeholder' || true)` — any credential-shaped line containing "placeholder" is exempt (ci-emissions S9)

**Target.** New lint (no repo has one; lessons-patterns.md §1 "Day one").

**Change.** build.yaml: see DKOS-06. ci.yml secret grep: replace the `grep -v placeholder` exemption with an explicit allowlist file .github/secret-scan-allow.txt (`<path>:<pattern>` per line, currently the fresh-db-install placeholders in ci.yaml:235-254 and test fixtures) and run `gitleaks detect --no-git --redact --config .gitleaks.toml` pinned (the API image already bakes a pinned gitleaks, gitlog d0013a7) — or keep git grep but filter by path allowlist only. Rule WP-ORTRUE: `|| true` is forbidden in `run:` unless the same line assigns to a variable that a later line in the step tests with `-n`/`-z`/`$?`, or carries `# dk:allow-or-true <reason>`.

**Negative test [GATENEG].** Planted: fixture bad-ortrue.yaml (`make lint || true`) → exit 1; secret-scan selftest writes `AKIA0000000000000000 placeholder` into a temp file outside the allowlist → scan must fail.

#### BL-CI-G-10: continue-on-error / soft_fail on a required leg

- **Tier:** minimum
- **State:** **met**
- **Stage:** 2
- **Effort:** S
- **Arrives via:** here
- **Depends on:** —

**Evidence**

- No `continue-on-error` or soft_fail in any DK-OS workflow (grep of .github/workflows)

**Target.** New lint.

**Change.** Rule WP-SOFT: `continue-on-error: true` forbidden on any job/step in a pull_request or push:main workflow.

**Negative test [GATENEG].** Planted: fixture bad-soft.yaml → exit 1.

#### BL-CI-G-11: exit 0 when the checking tool is missing (dkify scaffold ci.yml template — ships to every repo)

- **Tier:** minimum
- **State:** **missing**
- **Stage:** 1
- **Effort:** S
- **Arrives via:** here (seeded .github/workflows/ci.yml; dkify template fix D-3 does not reach this copy, TL-152)
- **Depends on:** O-1, D-3 (convergence only)

**Evidence**

- .github/workflows/ci.yml:55-57 `echo "dkify unavailable; tag checks not installed"` / `exit 0` (TL-035, ci-emissions S1) — copied from dkify templates/scaffold/github-ci.yml:55-57

**Target.** dk-alchemy principle-tags.yaml:49-63 (install from pinned image; no missing-tool branch).

**Change.** Stage 1: delete ci.yml lines 49-67 (the Principle tags step) in the same PR that adds `CI / tags`. Rule WP-MISSINGTOOL: `command -v <x> … || exit 0` / `then … exit 0` patterns forbidden in workflow `run:` blocks.

**Negative test [GATENEG].** Planted: fixture bad-missingtool.yaml containing the exact ci.yml:55-57 text → exit 1 (Stage 2 lint); the Stage 1 install selftest (BL-HOOK-08) proves the replacement fails when the image is missing.

#### BL-CI-G-12: treating 'zero suites/checks ran' as success (DK-OS make test: 'all 0 suites passed')

- **Tier:** minimum
- **State:** **missing**
- **Stage:** 2
- **Effort:** S
- **Arrives via:** here (seeded ci.yml, project verify.mjs) + dkify-upgrade (generated suites.mk)
- **Depends on:** D-4 (final form, Stage 9)

**Evidence**

- ci.yml:47 `make test` + .dk/make/suites.mk:58 prints "all 0 suites passed" — no .dk/make/<slug>.mk registers a suite (TL-059, ci-emissions S3)
- ci.yml:63-65 converts `dkify tag check` exit 2 ("zero checks ran") into success (S2)
- scripts/briefs/verify.mjs:275-276 `no briefs to verify` → return 0 (S8)

**Target.** dkify tags_cli.py:56-76 (exit 2 = zero checks) as the signal; DK-OS gates.yaml:41-42 (min_tests + forbid_output) as the pattern.

**Change.** Stage 1: tag job treats any non-zero from `dkify tag check` as failure (no exit-2 branch). Stage 2: ci.yml:46-47 → `run: make lint-make lint-suites` with step name "Make guards (no make suites are registered; tests run in CI / test)"; verify.mjs:275-276 → print "::error::no briefs found under .dk/briefs — discovery is broken" and return 1. Stage 9 (after D-4): `.dk/make/dkos.mk` sets `DK_TEST_DELEGATE := pnpm test` and ci.yml is gone (Stage 7), so `make test` is honest locally. Rule WP-ZERO: a `run:` that invokes `vitest run` must not pass `--passWithNoTests`.

**Negative test [GATENEG].** Planted: (1) aux-tests runs `DK_BRIEFS_DIR=$(mktemp -d) node scripts/briefs/verify.mjs` (add the env override) and requires exit 1; (2) after Stage 9, a CI step runs `make test DK_TEST_DELEGATE=` and requires non-zero with "0 suites"; (3) tag job step `dkify tag check --tag DOESNOTEXIST` must exit non-zero (exit 2 path).

#### BL-CI-G-13: test-guarded checks `[ ! -f <test> ] || …` that pass when the test is deleted

- **Tier:** minimum
- **State:** **missing**
- **Stage:** 1
- **Effort:** S
- **Arrives via:** here (seeded .dk/tags.yaml .dk/manifest.json:547-548)
- **Depends on:** —

**Evidence**

- .dk/tags.yaml:57,62,146,160,173,186,199,212,225,238,251,261,289,302,315,346 — 15 of 21 active tags wrapped in `[ ! -f <file> ] ||` (TYPED twice) (TL-031, ci-emissions S4)
- tags.yaml:146 etc. also `$(bash scripts/test-db.sh 2>/dev/null)` hides DB start-up errors

**Target.** dkify tags/model.py:22,48 + tags/check.py:101-105 `file_exists` kind with `must: present` (note: `must` defaults to "absent" — it must be set).

**Change.** Rewrite each guarded tag in .dk/tags.yaml as two legs, e.g. FAILC: `- {kind: file_exists, path: apps/api/test/health/rls-fail-closed.test.ts, must: present, message: "the test behind [FAILC] is gone — restore it, or retire the tag in the same commit"}` then `- {kind: command, run: "url=$(bash scripts/test-db.sh) && DKOS_TEST_DATABASE_URL=$url pnpm -s exec vitest run apps/api/test/health/rls-fail-closed.test.ts", must_exit: 0}`. Same for SEGMN, RBAC, AUDIT, IMMUT, IDMPT, RCPT, ZVAL, GENCL, NOKEY, MANIF, HUMAN (their test paths), VERSN (path apps/api/openapi.json; command = the node -e body without the guard), A11Y (path apps/app/package.json), TYPED (delete the pyproject.toml leg entirely — the Python probe was removed in D006; TS leg gets file_exists pnpm-workspace.yaml). Rewrite the comment at tags.yaml:44-47 and 134-137.

**Negative test [GATENEG].** Planted (Stage 1 tag job): `mv packages/sandbox/test/env-allowlist.test.ts "$RUNNER_TEMP/"`; `dkify tag check --tag NOKEY --severity error` must exit 1 and its output must contain `env-allowlist.test.ts`; move it back; `dkify tag check --tag NOKEY` must exit 0. Also `grep -c "\[ ! -f" .dk/tags.yaml` must print 0 (memory-lint).

#### BL-CI-G-14: skip-green on a missing secret on automatic triggers ([LOUD], alch-D-06)

- **Tier:** minimum
- **State:** **partial**
- **Stage:** 5
- **Effort:** S
- **Arrives via:** here (project workflow)
- **Depends on:** O-2, A-2 (optional)

**Evidence**

- standards.yaml:18-21 + consumer-standards-check.yaml Verdict step: no token → `verdict=unknown` and a green job (TL-101, ci-emissions S6)
- Counter-example to keep: briefs-upstream.yaml:63-71 fails loudly on a missing token

**Target.** DK-OS briefs-upstream.yaml:63-71 (missing secret fails) — best local example; A-2 for the callee.

**Change.** Stage 5: add job `verdict` to standards.yaml: `needs: [standards, enrollment]`, `if: always()`, `runs-on: ubuntu-latest`, `timeout-minutes: 5`, env STD=${{ needs.standards.outputs.verdict }}; fail (`::error title=[STDUNK]::standards verdict is "$STD" — the dk-alchemy App secrets are missing or the callee could not run — fix: set DK_ALCHEMY_APP_ID/DK_ALCHEMY_APP_PRIVATE_KEY for dk-os`) unless STD == conformant or violations-with-callee-failure; enrollment `unknown` stays allowed until promotion (it means "no registry row", not "no credential") but is written to the step summary. Rule WP-SECRETSKIP: an `if:` that skips a gating step on `secrets.X == ''` is forbidden on pull_request/push triggers.

**Negative test [GATENEG].** Planted: scripts/ci/standards-verdict.sh (the job body, extracted) with STD=unknown → exit 1; STD=conformant → exit 0. Record in stage-status a scratch-branch run with secrets withheld → red.

#### BL-CI-G-15: Unrecognized or mixed paths fail the path classifier (.github/path-classifier.yaml)

- **Tier:** minimum
- **State:** **partial**
- **Stage:** 7
- **Effort:** M
- **Arrives via:** here (project file .github/path-classifier.yaml)
- **Depends on:** A-3, A-1

**Evidence**

- .github/path-classifier.yaml:26 `enforcement: warn` (TL-053, dkos-A-02); rules :33-58 cover apps/**, k8s/**, .gitops/**, Dockerfile, docker-compose; packages/**, infra/**, scripts/**, docker/**, .dk/**, .claude/**, root configs are unclassified
- k8s/overlays/prod/ and .gitops/prod/ exist (listing in this pass)

**Target.** dk-alchemy/.github/path-classifier.yaml (fail closed on unrecognized and mixed paths; one audited override label `classifier-override/bootstrap`).

**Change.** Stage 7: add rule `workspace-code` (packages/**, infra/**, scripts/**, docker/**, turbo.json, pnpm-*.yaml, package.json, tsconfig.base.json, biome.json, vitest.*.ts → staging-first) and extend ignore_paths with `.dk/**`, `.claude/**`, `.goose/**`, `.goosehints`, `AGENTS.md`, `CLAUDE.md`, `NOTES.md`, `CONTRIBUTING.md`, `.cmux/**`, `.gitleaksignore`, `.npmrc`, `.nvmrc`, `.mcp.json`, `.gitattributes`. Then `enforcement: block`. Rewrite the header :18-26 to say why (prod overlays exist; every tracked path classified so new top-level dirs fail fast in the PR that adds them — the Alchemy cost, accepted). Add .github/labels.yml entry `classifier-override/bootstrap`.

**Negative test [GATENEG].** Planted: scripts/ci/classifier-selftest.sh runs dk-alchemy's classifier (from the pinned dk_alchemy_ref checkout, same as the standards callee) over fixture file lists: {k8s/overlays/prod/api/x.yaml, apps/api/src/a.ts} → non-zero "mixed-requires-split"; {newtopdir/x} → non-zero "unclassified"; {apps/api/src/a.ts} → zero. Before enabling, run the classifier over `git ls-files` and require zero unclassified.

#### BL-CI-G-16: Shallow clone fails freshness rather than guessing (exit 2)

- **Tier:** minimum
- **State:** **missing**
- **Stage:** 2
- **Effort:** S
- **Arrives via:** here
- **Depends on:** —

**Evidence**

- build.yaml:50-52 `fetch-depth: 2` then diffs HEAD^..HEAD (guesses on shallow history)
- No history-dependent check in DK-OS refuses a shallow clone

**Target.** dk-alchemy/.github/scripts/check-freshness.py (exit 2 on shallow clone) + principle-tags.yaml:41-44 (fetch-depth: 0 comment).

**Change.** Every history-dependent script added by this plan (check-freshness.mjs, check-attribution.mjs, check-scaffold-only.mjs, select-services.sh, check-stage-merges.mjs) starts with `git rev-parse --is-shallow-repository` and exits 2 with "::error::shallow clone — set fetch-depth: 0" when true; their jobs check out with fetch-depth: 0.

**Negative test [GATENEG].** Planted: each script's selftest clones its temp fixture repo with `--depth 1` and requires exit 2.

#### BL-CI-G-17: Every tag declares enforce[] (grep must:absent | command must_exit:0 | file_exists | manual); none -> refused at load

- **Tier:** minimum
- **State:** **met**
- **Stage:** 1
- **Effort:** S
- **Arrives via:** dkify (loader) — test here
- **Depends on:** —

**Evidence**

- All 26 tags in .dk/tags.yaml declare enforce[] (dkos-TAGS-01); dkify loader refuses a tag without one (tags/model.py; TL-022)

**Target.** dkify tags/model.py.

**Change.** None.

**Negative test [GATENEG].** Planted (tag job): append a tag `{id: ZZTEST, title: t, severity: error, active: true}` with no enforce to a temp copy of .dk/tags.yaml (`DKIFY_TAGS_FILE` if supported; otherwise copy the repo to $RUNNER_TEMP) → `dkify tag list` must exit non-zero.

#### BL-CI-G-18: manual legs report SKIP, never PASS

- **Tier:** minimum
- **State:** **met**
- **Stage:** 1
- **Effort:** S
- **Arrives via:** dkify — test here
- **Depends on:** —

**Evidence**

- DK-OS declares no manual legs; dkify tags/model.py:23 + :55-61 report manual as SKIP, never PASS (TL-028)

**Target.** dkify / dk-alchemy.

**Change.** None. Keep `dkify tag check --lint` in the tag job so a future manual leg is printed.

**Negative test [GATENEG].** Planted: temp-copy tag with a `{kind: manual, note: x}` leg → `dkify tag check --tag <id> --json` must show status "skip" not "pass" (jq assertion).

#### BL-CI-G-19: Activate a tag only in the commit that makes its check pass (alch-D-12)

- **Tier:** minimum
- **State:** **partial**
- **Stage:** 1
- **Effort:** S
- **Arrives via:** here (seeded tags.yaml)
- **Depends on:** —

**Evidence**

- Practice exists (tags.yaml:92-94: STDLB/BNDMEM/EXIT2 deactivated in the commit that removed their targets; D006), but CI never runs tags, so activating a failing tag passes CI today

**Target.** dk-alchemy rule alch-D-12 + its CI tag job.

**Change.** Closed by Stage 1: once `CI / tags` is required, a PR that flips `active: true` on a failing tag is red. Add a sentence to the tags.yaml header: "Activate a tag only in the commit that makes its check pass; CI / tags will refuse the PR otherwise."

**Negative test [GATENEG].** Planted: tag job step activates TESTD (inactive, `pytest -q`, which fails on this repo) in the workspace and requires `dkify tag check --severity warn --tag TESTD` to exit non-zero; restore.

#### BL-CI-G-20: Budgets say how they are enforced — hard (refused at spend time) or scored (measured after); SPEND says hard but only warns today

- **Tier:** minimum
- **State:** **partial**
- **Stage:** 1
- **Effort:** S
- **Arrives via:** here (seeded)
- **Depends on:** D-5 (template)

**Evidence**

- .dk/tags.yaml:390-393 SPEND `enforcement: hard`, `on_exceed: halt`; dkify budgets.py/invoke.py only warn (TL-032, dkos-TAGS-04); MDLFL/PARLL genuinely hard

**Target.** Truth-ledger resolution: restate (TL-032 deck-safe wording).

**Change.** Edit tags.yaml:390-393 → `enforcement: scored`, `on_exceed: warn`, comment "Measured and warned; only the claude CLI accepts a budget flag. Becomes hard when dkify refuses at spend time." (If dkify later enforces, flip back in that release's upgrade PR.) Take D-5 for the template.

**Negative test [GATENEG].** Planted: memory-lint rule: for each budget with `enforcement: hard`, its id must be in the allowlist {MDLFL, PARLL} kept in scripts/ci/check-memory.mjs with a link to dkify budgets.py; selftest sets SPEND hard → exit 1.

#### BL-CI-G-21: CI tag job: dkify tag check --severity error on every PR and main push, from the pinned image

- **Tier:** minimum
- **State:** **missing**
- **Stage:** 1
- **Effort:** M
- **Arrives via:** here (project workflow ci.yaml)
- **Depends on:** O-1, D-13 (re-pin in Stage 9)

**Evidence**

- ci.yml:53-67 tag step never runs a check (TL-035/044, ci-DK-OS-v3-01); dkos-TAGS-05

**Target.** dk-alchemy/.github/workflows/principle-tags.yaml:34-80 (the only live CI twin, best-in-class P3/P4).

**Change.** Add job `tags` (name: "principle tags") to .github/workflows/ci.yaml: runs-on ubuntu-latest, timeout-minutes 25, permissions {contents: read, packages: read}; steps: checkout@3d3c42e… (fetch-depth: 0, persist-credentials: false); setup-python@5fda3b9… 3.12; pnpm/action-setup@ea17c68…; setup-node@8207627… node 24 + pnpm cache; `pnpm install --frozen-lockfile`; `pnpm turbo run build`; `bash scripts/ci/install-dkify.sh "$(cat .github/dkify-image.txt)"` (new script: docker login with GITHUB_TOKEN via stdin, `docker create`, `docker cp <id>:/dkify/dist/. .dkify-dist/`, `python3 -m pip install --quiet .dkify-dist/*.whl`, `dkify --version`; set -euo pipefail; no fallback); `dkify check`; `dkify tag check --severity error` (no exit-code rewriting); planted steps (NOLOG, missing test file, dkify check drift, TESTD activation). New file .github/dkify-image.txt = `ghcr.io/data-kinetic/dkify:abe65074b6e2a94ac4a26f82c5cdaa01082a558e@sha256:<digest>`.

**Negative test [GATENEG].** Planted step "The gate can fail (planted NOLOG)": `printf 'export const f = (token: string) => console.log(token);\n' > apps/api/src/__plant__.ts`; `dkify tag check --tag NOLOG --severity error` must exit non-zero; `rm` it; the same command must exit 0. Emits `::error title=[NOLOG]::tag check passed a planted violation at apps/api/src/__plant__.ts` if it did not fail.

#### BL-CI-G-22: Every gate ships a deliberately broken fixture and a self-test that must reject it (and accept a good one), reachable from a pull_request workflow.

- **Tier:** standard
- **State:** **missing**
- **Stage:** 6
- **Effort:** M
- **Arrives via:** here (project scripts + seeded tags.yaml)
- **Depends on:** —

**Evidence**

- One negative step in DK-OS: ci.yml:69-86 (lint-suites probe) (TL-023)
- No [GATENEG] tag or placement check

**Target.** dk-alchemy/.github/scripts/check-gateneg-placement.py (+ `--selftest`, :176-243) and its [GATENEG] tag block in dk-alchemy/.dk/tags.yaml.

**Change.** Stage 6: copy check-gateneg-placement.py to .github/scripts/, set SCAN_EXT = {".sh", ".py", ".mjs"} and SKIP_DIRS += {"node_modules", ".turbo", "dist"}; extend it (DK-OS improvement, offer upstream) with obligation 1: every file tagged `[GATENEG]` must have either a `--selftest` entry point or a sibling `*.test.*` / fixtures dir, else exit 1 (closes TL-023's hole). Tag every gate script added by this plan `[GATENEG]` in its header. Add tag GATENEG to .dk/tags.yaml: severity error, active true, enforce: command `python3 .github/scripts/check-gateneg-placement.py --selftest` and command `python3 .github/scripts/check-gateneg-placement.py`.

**Negative test [GATENEG].** Planted: the ported selftest creates a tagged, unwired script and requires it REJECTED and NAMED; the new obligation-1 selftest creates a tagged script with no selftest/fixture and requires exit 1.

#### BL-CI-G-23: One file maps changed paths to classes (infra-direct-to-main, staging-first, gitops-two-approver, manual-promotion-only, npm-publish; mixed-requires-split emitted); fail closed; one labelled override.

- **Tier:** advanced
- **State:** **partial**
- **Stage:** 7
- **Effort:** M
- **Arrives via:** here
- **Depends on:** A-3, O-3

**Evidence**

- .github/path-classifier.yaml:33-40 maps prod paths to gitops-two-approver with required_approving_review_count: 2, enforced by nothing in repo (no CODEOWNERS, no ruleset; dkos-A-01/A-02)
- enforcement: warn (:26)

**Target.** dk-alchemy/.github/path-classifier.yaml (classes + override label); CODEOWNERS/ruleset per work contract.

**Change.** Stage 7: BL-CI-G-15 changes + CODEOWNERS and ruleset (BL-WORK-06). Change `required_approving_review_count` to what is actually enforced (see BL-WORK-06 decision) so the file stops claiming 2 if the ruleset requires 1.

**Negative test [GATENEG].** Planted: classifier-selftest.sh (BL-CI-G-15) + rulesets-drift selftest (BL-WORK-09) + a check-pins-style assertion that path-classifier `required_approving_review_count` for gitops-two-approver equals the committed ruleset's code-owner review count (fixture mismatch → exit 1).

#### BL-CI-G-24: emissions

- **Tier:** minimum
- **State:** **missing**
- **Stage:** 6
- **Effort:** M
- **Arrives via:** here (project workflows)
- **Depends on:** D-7 (optional; replaces tags-to-annotations.mjs)

**Evidence**

- Step summaries 2/6, neither on a PR workflow (e2b-templates.yaml:146-151, briefs-upstream.yaml:81-87; TL-065)
- 0 file-anchored annotations; 3/24 failure paths actionable (ci-emissions §2)
- ci.yaml:160-163 stale client fails with a bare `git diff --exit-code` though the fix is at :155-158 (TL-066)

**Target.** dk-alchemy/.github/workflows/consumer-coupling-check.yaml:147-152 (`::error file=,line=` + fix text) — best single example (best-in-class.md P6).

**Change.** Stage 6: add scripts/ci/emit.sh with `dk_error <file|-> <line|-> <TAG> <what> <fix>` → `::error file=…,line=…,title=[TAG]::<what> — fix: <fix>` and a matching row in $GITHUB_STEP_SUMMARY, and `dk_summary <job> <verdict>`. Apply: ci.yaml test step → `pnpm exec vitest run … --reporter=default --reporter=github-actions`; lint → `pnpm exec biome ci --reporter=github` (keep turbo for typecheck/build); stale client step → on diff, for each changed file `dk_error <file> - GENCL "committed OpenAPI/client is stale" "pnpm --filter api openapi:emit && pnpm --filter @repo/api-client generate, then commit"`; tag job → `dkify tag check --json` piped to scripts/ci/tags-to-annotations.mjs (file=, title=[TAG], fix = first line of the tag's guidance) until D-7 ships; fresh-db-install → on failure summary includes the last 50 lines of the API log. Every job in ci.yaml and standards.yaml `verdict` ends with an `if: always()` summary step. Lint rule WP-SUMMARY: every job in a pull_request workflow references GITHUB_STEP_SUMMARY or calls scripts/ci/emit.sh.

**Negative test [GATENEG].** Planted: `bash scripts/ci/emit.test.sh` asserts exact annotation text for a fixture call; contract job step "stale client is named": `echo ' ' >> apps/api/openapi.json`, run the check function, require non-zero AND stdout containing `::error file=apps/api/openapi.json` and `fix:`; restore. Fixture bad-nosummary.yaml → workflow-policy exit 1.

#### BL-CI-G-25: PRs write '## Unreleased'; a bot assigns VERSION after merge via App PR. One place sets each version; CI passes no override (alch-D-11).

- **Tier:** standard
- **State:** **partial**
- **Stage:** 5
- **Effort:** S
- **Arrives via:** here
- **Depends on:** —

**Evidence**

- DK-OS ships immutable `main-<sha>` images and no semver product (build.yaml:100-102) — the version bot is not needed
- One value, several places: dkify runner pinned at infra/e2b/runner-manifest.json:9-11 (8b2f369, 2.5.1) and packages/contracts/dkify/dkify-pin.json:9, but ci.yaml:241-242,255-256 hardcode E2B_TEMPLATE_* main-52d5359 and DKIFY_RUNNER_SHA 52d5359…/VERSION 2.5.1 (a different SHA)
- CHANGELOG.md:9-19 documents the deleted `probe` CLI

**Target.** dk-alchemy assign-version.yaml (one place per version; CI passes no override, alch-D-11) — applied to pins, not releases.

**Change.** Stage 5: fresh-db-install reads DKIFY_RUNNER_SHA/VERSION with `jq -er .dkify.sha/.version infra/e2b/runner-manifest.json` into $GITHUB_ENV (placeholders E2B_TEMPLATE_* derived as `dkos-standard:main-${SHA::7}`), so ci.yaml holds no dkify SHA literal. scripts/ci/check-pins.mjs asserts runner-manifest.sha == dkify-pin.ref and that no 40-hex or 7-hex dkify SHA literal appears in .github/workflows/*.y*ml except via .github/dkify-image.txt. Replace CHANGELOG.md with "# Changelog\n\n## Unreleased\n" plus a note that deploys are identified by image SHA.

**Negative test [GATENEG].** Planted: check-pins selftest with runner-manifest sha ≠ dkify-pin ref → exit 1; fixture workflow containing `DKIFY_RUNNER_SHA: 52d5359c…` → exit 1.

#### BL-CI-G-26: flake rate by workflow (re-runs that pass with no code change)

- **Tier:** standard
- **State:** **missing**
- **Stage:** 11
- **Effort:** S
- **Arrives via:** here (project CI)
- **Depends on:** —

**Evidence**

- No run-level measurement exists for DK-OS (ci-emissions §6 "Needs live run data"); NOTES.md:103 "all 10 checks green" is the only count in the repo

**Target.** New (no repo measures it). Portable: offer to dkify scaffold / DK Alchemy reusable once proven here.

**Change.** Stage 11: scripts/ci/ci-metrics.mjs (Node, `gh api` via GH_TOKEN, read-only) computing "flake rate by workflow" as: runs of the same workflow+head_sha where attempt 1 failed and a later attempt passed with no new commit. Workflow .github/workflows/ci-metrics.yaml: schedule weekly + workflow_dispatch, permissions {actions: read, contents: read, pull-requests: read}, concurrency no-cancel, timeout 15, writes a table to $GITHUB_STEP_SUMMARY and uploads ci-metrics.json as an artifact (no commit, so no bot PR needed).

**Negative test [GATENEG].** Planted: `node scripts/ci/ci-metrics.mjs --selftest` runs the flake rate by workflow computation over test/fixtures/ci-metrics/*.json (recorded API responses with one planted case — e.g. a re-run that passed at the same head_sha, a required context that never appears) and must report exactly the planted value; a fixture with the planted case removed must report 0.

#### BL-CI-G-27: runner minutes per PR, by workflow

- **Tier:** standard
- **State:** **missing**
- **Stage:** 11
- **Effort:** S
- **Arrives via:** here (project CI)
- **Depends on:** —

**Evidence**

- No run-level measurement exists for DK-OS (ci-emissions §6 "Needs live run data"); NOTES.md:103 "all 10 checks green" is the only count in the repo

**Target.** New (no repo measures it). Portable: offer to dkify scaffold / DK Alchemy reusable once proven here.

**Change.** Stage 11: scripts/ci/ci-metrics.mjs (Node, `gh api` via GH_TOKEN, read-only) computing "runner minutes per PR, by workflow" as: sum of job durations (`gh api …/actions/runs/{id}/jobs`) per PR, split bot vs human author. Workflow .github/workflows/ci-metrics.yaml: schedule weekly + workflow_dispatch, permissions {actions: read, contents: read, pull-requests: read}, concurrency no-cancel, timeout 15, writes a table to $GITHUB_STEP_SUMMARY and uploads ci-metrics.json as an artifact (no commit, so no bot PR needed).

**Negative test [GATENEG].** Planted: `node scripts/ci/ci-metrics.mjs --selftest` runs the runner minutes per PR, by workflow computation over test/fixtures/ci-metrics/*.json (recorded API responses with one planted case — e.g. a re-run that passed at the same head_sha, a required context that never appears) and must report exactly the planted value; a fixture with the planted case removed must report 0.

#### BL-CI-G-28: time to green per PR

- **Tier:** standard
- **State:** **missing**
- **Stage:** 11
- **Effort:** S
- **Arrives via:** here (project CI)
- **Depends on:** —

**Evidence**

- No run-level measurement exists for DK-OS (ci-emissions §6 "Needs live run data"); NOTES.md:103 "all 10 checks green" is the only count in the repo

**Target.** New (no repo measures it). Portable: offer to dkify scaffold / DK Alchemy reusable once proven here.

**Change.** Stage 11: scripts/ci/ci-metrics.mjs (Node, `gh api` via GH_TOKEN, read-only) computing "time to green per PR" as: first push → last required context success, per PR. Workflow .github/workflows/ci-metrics.yaml: schedule weekly + workflow_dispatch, permissions {actions: read, contents: read, pull-requests: read}, concurrency no-cancel, timeout 15, writes a table to $GITHUB_STEP_SUMMARY and uploads ci-metrics.json as an artifact (no commit, so no bot PR needed).

**Negative test [GATENEG].** Planted: `node scripts/ci/ci-metrics.mjs --selftest` runs the time to green per PR computation over test/fixtures/ci-metrics/*.json (recorded API responses with one planted case — e.g. a re-run that passed at the same head_sha, a required context that never appears) and must report exactly the planted value; a fixture with the planted case removed must report 0.

#### BL-CI-G-29: checks that ran vs checks required, per PR (catches

- **Tier:** standard
- **State:** **missing**
- **Stage:** 11
- **Effort:** M
- **Arrives via:** here (project CI)
- **Depends on:** O-3 (G-29 needs ruleset read)

**Evidence**

- No run-level measurement exists for DK-OS (ci-emissions §6 "Needs live run data"); NOTES.md:103 "all 10 checks green" is the only count in the repo

**Target.** New (no repo measures it). Portable: offer to dkify scaffold / DK Alchemy reusable once proven here.

**Change.** Stage 11: scripts/ci/ci-metrics.mjs (Node, `gh api` via GH_TOKEN, read-only) computing "checks that ran vs checks required, per PR" as: committed ruleset required contexts (Stage 7) minus check-run names produced on each of the last 50 PRs; any required context never produced = "Expected" wedge (#1144 class). Workflow .github/workflows/ci-metrics.yaml: schedule weekly + workflow_dispatch, permissions {actions: read, contents: read, pull-requests: read}, concurrency no-cancel, timeout 15, writes a table to $GITHUB_STEP_SUMMARY and uploads ci-metrics.json as an artifact (no commit, so no bot PR needed).

**Negative test [GATENEG].** Planted: `node scripts/ci/ci-metrics.mjs --selftest` runs the checks that ran vs checks required, per PR computation over test/fixtures/ci-metrics/*.json (recorded API responses with one planted case — e.g. a re-run that passed at the same head_sha, a required context that never appears) and must report exactly the planted value; a fixture with the planted case removed must report 0.

#### BL-CI-G-30: share of failures whose annotation led to a fix without human input

- **Tier:** standard
- **State:** **missing**
- **Stage:** 11
- **Effort:** M
- **Arrives via:** here (project CI)
- **Depends on:** —

**Evidence**

- No run-level measurement exists for DK-OS (ci-emissions §6 "Needs live run data"); NOTES.md:103 "all 10 checks green" is the only count in the repo

**Target.** New (no repo measures it). Portable: offer to dkify scaffold / DK Alchemy reusable once proven here.

**Change.** Stage 11: scripts/ci/ci-metrics.mjs (Node, `gh api` via GH_TOKEN, read-only) computing "share of failures whose annotation led to a fix without human input" as: failed run with ≥1 `::error file=` annotation → next commit on the PR by the bot author touching an annotated file → counted as agent-fixed. Workflow .github/workflows/ci-metrics.yaml: schedule weekly + workflow_dispatch, permissions {actions: read, contents: read, pull-requests: read}, concurrency no-cancel, timeout 15, writes a table to $GITHUB_STEP_SUMMARY and uploads ci-metrics.json as an artifact (no commit, so no bot PR needed).

**Negative test [GATENEG].** Planted: `node scripts/ci/ci-metrics.mjs --selftest` runs the share of failures whose annotation led to a fix without human input computation over test/fixtures/ci-metrics/*.json (recorded API responses with one planted case — e.g. a re-run that passed at the same head_sha, a required context that never appears) and must report exactly the planted value; a fixture with the planted case removed must report 0.

### Work contract

#### BL-WORK-01: 3+ steps -> plan file first; clear-root-cause bug fixes may skip (significant bugs get .dk/bugs/<date>/{report,fix}.md)

- **Tier:** standard
- **State:** **met**
- **Stage:** 9
- **Effort:** S
- **Arrives via:** dkify-upgrade
- **Depends on:** D-1

**Evidence**

- .dk/memory/principles.md:16-26 plan-first (3+ steps) with bug carve-out and .dk/bugs/<date>/{report,fix}.md; .dk/bugs/README.md exists; plan hook enforces it for spec artifacts (plan-before-edit.sh:56-73)

**Target.** dkify pipeline.

**Change.** None beyond BL-HOOK-01 (code paths become feature-scoped with D-1).

**Negative test [GATENEG].** hook-selftest.sh (BL-HOOK-01) is the negative test.

#### BL-WORK-02: implement/swarm refuse without a refinement certificate fingerprinting spec/plan/tasks (require_refinement)

- **Tier:** standard
- **State:** **met**
- **Stage:** none (met; guarded by dkify tests or existing DK-OS tests)
- **Effort:** S
- **Arrives via:** dkify (engine)
- **Depends on:** —

**Evidence**

- DK-OS runs dkify's require_refinement: .dk/memory/lessons.md:37 "`dkify implement begin` then refused every task with `RefinementRequired`" (dkos-C-10); dkify/src/dkify/pipeline/refinement.py:320

**Target.** dkify (best-in-class P7).

**Change.** None.

**Negative test [GATENEG].** dkify-side tests; no DK-OS test (engine behaviour, not repo config).

#### BL-WORK-03: each phase runs as its own process (dk-auto) so every boundary is a resumable checkpoint

- **Tier:** standard
- **State:** **met**
- **Stage:** none (met; guarded by dkify tests or existing DK-OS tests)
- **Effort:** S
- **Arrives via:** dkify (engine)
- **Depends on:** —

**Evidence**

- .dk/pipelines/auto.yaml (seeded) + supervisor log with one section per tick (.dk/plans/2026-09-24-v3-supervisor-log.md:3-4; dkos-C-03)

**Target.** dkify dk-auto.

**Change.** None.

**Negative test [GATENEG].** dkify-side.

#### BL-WORK-04: drive phases through the CLI, not an in-context skill call — a skill call has no process boundary

- **Tier:** standard
- **State:** **met**
- **Stage:** none (met; guarded by dkify tests or existing DK-OS tests)
- **Effort:** S
- **Arrives via:** dkify (engine)
- **Depends on:** —

**Evidence**

- DK-OS drives phases through the CLI: lessons.md:31 "query `dkify implement status` after every recovery", :37 `dkify implement begin`; stage-status.md:23 "Delegated via: /dk-swarm"

**Target.** dkify.

**Change.** None.

**Negative test [GATENEG].** dkify-side.

#### BL-WORK-05: One stage = one PR. stage-status.md records each stage's PR URL and merge SHA and a non-empty Next action.

- **Tier:** minimum
- **State:** **partial**
- **Stage:** 4
- **Effort:** S
- **Arrives via:** here
- **Depends on:** —

**Evidence**

- 003 stage-status.md:22-24 records PR #21 + merge SHA 1571883…; :163 Next action (TL-078)
- Nothing verifies the recorded SHA is on main ("merge proof is a lesson, not code", TL-071)

**Target.** DK-OS stage-status (best-in-class P8); new check for the proof.

**Change.** scripts/ci/check-stage-merges.mjs (job `CI / memory-lint`, fetch-depth 0): for every `**PR**: … merged … as \`<sha>\`` line in .dk/specs/*/stage-status.md, require `git merge-base --is-ancestor <sha> origin/main` (on main pushes: HEAD). Plus the Next-action rule in BL-REPO-12.

**Negative test [GATENEG].** Planted: selftest temp repo with a stage-status line citing a SHA that exists only on a side branch → exit 1; a SHA on main → exit 0; a malformed SHA → exit 1.

#### BL-WORK-06: CODEOWNERS + ruleset required reviews

- **Tier:** standard
- **State:** **missing**
- **Stage:** 7
- **Effort:** S
- **Arrives via:** here
- **Depends on:** O-3

**Evidence**

- No .github/CODEOWNERS (TL-130, dkos-A-01); path-classifier.yaml:33-40 declares two approvers for k8s/overlays/prod/** and .gitops/prod/** that nothing enforces

**Target.** Work contract recommendation (no repo has it; Alchemy has the same hole, alch-A-07).

**Change.** Stage 7: add .github/CODEOWNERS: `* @data-kinetic/dk-os-maintainers`; `/k8s/overlays/prod/ @data-kinetic/dk-os-prod-approvers`; `/.gitops/prod/ @data-kinetic/dk-os-prod-approvers`; `/.github/ /.dk/tags.yaml /.dk/gates.yaml /.claude/ @data-kinetic/dk-os-maintainers`. Ruleset (committed, BL-WORK-09) on main: pull_request rule with `require_code_owner_review: true`. DECISION NEEDED: with one active human (acceleration.md caveat 1), a hard 2-approver rule blocks every prod PR. Default in this plan: code-owner review (1) + classifier mixed-requires-split; set path-classifier required_approving_review_count to 1 and write the reason; raise to 2 when a second approver exists.

**Negative test [GATENEG].** Planted: rulesets-drift selftest (BL-WORK-09) with a fixture ruleset whose require_code_owner_review is false → exit 1; scripts/ci/check-codeowners.mjs fails if any path class gitops-two-approver in path-classifier.yaml lacks a CODEOWNERS line (fixture without the prod line → exit 1).

#### BL-WORK-07: sub-issues + `Closes #n` in PR body

- **Tier:** standard
- **State:** **missing**
- **Stage:** 7
- **Effort:** S
- **Arrives via:** here (template/lint) + dkify-upgrade (generated skill body)
- **Depends on:** D-8

**Evidence**

- .claude/skills/dk-taskstoissues/SKILL.md:44,58 write "Blocked by #XX" text; no sub-issues, no closing keywords (dkos-A-03, TL-132)
- In practice the stage PR is the unit (dkos-A-04)

**Target.** dk-alchemy constitution's `Closes #<n>:` first-commit convention (36 of 941 commits) + D-8.

**Change.** Stage 7: PR template (BL-WORK-08) carries `Closes #` and `Stage:` lines; pr-lint requires either `Closes #<n>` or a `Stage: .dk/specs/<NNN>/stage-status.md#stage-<k>` line. D-8 (dkify) makes /dk-taskstoissues create sub-issues; arrives via upgrade.

**Negative test [GATENEG].** Planted: scripts/ci/pr-lint.mjs --selftest over fixture bodies: body with neither `Closes #` nor `Stage:` → exit 1; each alone → exit 0.

#### BL-WORK-08: PR template with stage/spec/plan links

- **Tier:** standard
- **State:** **missing**
- **Stage:** 7
- **Effort:** S
- **Arrives via:** here
- **Depends on:** —

**Evidence**

- No .github/pull_request_template.md (TL-130)

**Target.** None in any repo (Alchemy has only an ISSUE_TEMPLATE).

**Change.** Stage 7: .github/pull_request_template.md with sections: `Spec:` (path), `Stage:` (stage-status anchor), `Plan:` (path), `Closes #`, "Tags touched" (list of [TAG]s), "Negative test" (the planted violation that proves the change), "Scaffold-only? yes/no", and the attribution trailer lines from .dk/memory/attribution.md. Job `CI / pr-lint` (pull_request only; reads the body from `github.event.pull_request.body` through an env var, never interpolated into the script) requires Spec/Stage (or `No-Spec: <reason>`) and a non-empty "Negative test" section.

**Negative test [GATENEG].** Planted: pr-lint selftest fixture with an empty "Negative test" section → exit 1.

#### BL-WORK-09: versioned ruleset export (gh api) in repo

- **Tier:** standard
- **State:** **missing**
- **Stage:** 7
- **Effort:** M
- **Arrives via:** here
- **Depends on:** O-3

**Evidence**

- Rulesets live only in the GitHub UI; required contexts unknown from the repo (ci-emissions §5 "No ruleset in the repo")

**Target.** Work contract recommendation (new in all three repos).

**Change.** Stage 7: export with `gh api repos/data-kinetic/dk-os/rulesets --jq '.[].id'` then `gh api repos/data-kinetic/dk-os/rulesets/<id>` for each, normalised with `jq -S 'del(.id,.node_id,._links,.created_at,.updated_at,.current_user_can_bypass,.source,.source_type)'` into .github/rulesets/<name>.json. Edit main.json to require: CI / test (api|mcp|workspace), CI / contract, CI / fresh-db-install, CI / tags, CI / workflow-policy, CI / aux-tests, CI / attribution, CI / memory-lint, CI / context-lint, CI / scaffold-only, CI / pr-lint, CI / make-guards, CI / secrets, Standards / verdict; non_fast_forward; deletion; pull_request (code-owner review). Apply with `gh api -X PUT repos/…/rulesets/<id> --input` (admin, recorded in stage-status). Workflow .github/workflows/rulesets-drift.yaml: schedule daily + workflow_dispatch + pull_request with paths .github/rulesets/** (marked `# dk:not-required`), App token via actions/create-github-app-token (pinned SHA), diff live vs committed, `::error file=.github/rulesets/<name>.json,title=[RULESET]::live ruleset differs — fix: export again or re-apply`.

**Negative test [GATENEG].** Planted: `node scripts/ci/rulesets-drift.mjs --selftest` compares fixture live JSON with one required context removed against the committed fixture → exit 1; identical → exit 0.

#### BL-WORK-10: committed labels file + sync workflow

- **Tier:** standard
- **State:** **missing**
- **Stage:** 7
- **Effort:** S
- **Arrives via:** here
- **Depends on:** —

**Evidence**

- No committed labels file; .dk/config.yaml:38-44 lists dormant Plane labels; .dk/memory/issue-label-system.md (generated memo) documents a taxonomy nothing enforces (dkos-A-05)

**Target.** Work contract recommendation.

**Change.** Stage 7: .github/labels.yml (name, color, description) for dk-task, dk-phase-*, the stage labels, `scaffold`, `classifier-override/bootstrap`; scripts/ci/labels-sync.mjs with `--apply` and `--check`; workflow labels-sync.yaml: push main (paths .github/labels.yml) runs `--apply` with GITHUB_TOKEN `issues: write`; weekly `--check` fails on drift (live label missing from file or vice versa, excluding GitHub defaults listed in the file).

**Negative test [GATENEG].** Planted: labels-sync --selftest with fixture live labels containing an extra `wip` label → `--check` exit 1.

#### BL-WORK-11: waves come from the dependency graph (dk-graph), never from [P] markers; conflicts abort, not auto-resolve

- **Tier:** standard
- **State:** **met**
- **Stage:** none (met; guarded by dkify tests or existing DK-OS tests)
- **Effort:** S
- **Arrives via:** dkify (engine + generated skill)
- **Depends on:** —

**Evidence**

- .claude/skills/dk-swarm/SKILL.md:110-111 "Never compute waves yourself"; :116-117 conflicts abort (dkos-C-13, TL-171)

**Target.** dkify swarm.py (best-in-class).

**Change.** None.

**Negative test [GATENEG].** dkify CI proves two writers of one file cannot share a wave (TL-171); no DK-OS test.

#### BL-WORK-12: one agent per git worktree; one session per tree, named <org>/[<program>/]<project>/<focus>

- **Tier:** standard
- **State:** **met**
- **Stage:** none (met; guarded by dkify tests or existing DK-OS tests)
- **Effort:** S
- **Arrives via:** dkify
- **Depends on:** —

**Evidence**

- AGENTS.md:175-219 session naming + one session per worktree (generated); session-name.sh; doctor DK051-DK053 (dkos-C-15)

**Target.** dkify.

**Change.** None.

**Negative test [GATENEG].** dkify doctor tests (dkify-side).

#### BL-WORK-13: one throwaway test DB per worktree (PR

- **Tier:** standard
- **State:** **met**
- **Stage:** 2
- **Effort:** S
- **Arrives via:** here (project script)
- **Depends on:** —

**Evidence**

- scripts/test-db.sh:14-22 one container per checkout, tmpfs + docker-assigned port for worktrees (TL-085: DK-OS only, best-in-class)

**Target.** DK-OS (source for the other repos).

**Change.** None. Offer upstream to dkify as a scaffold helper (not required for DK-OS).

**Negative test [GATENEG].** Planted: scripts/ci/test-db.test.sh (aux-tests): create a linked worktree in $RUNNER_TEMP, run test-db.sh in both checkouts, require two different container names and ports; `--stop` both.

#### BL-WORK-14: hard caps, e.g. 4 workers / 4 worktrees (PARLL)

- **Tier:** standard
- **State:** **met**
- **Stage:** 4
- **Effort:** S
- **Arrives via:** here (seeded configs)
- **Depends on:** —

**Evidence**

- .dk/tags.yaml:411-417 PARLL max_workers 4 / max_worktrees 4 (hard in code, TL-089); .dk/distributor.yaml policy.max_parallel: 4

**Target.** dkify.

**Change.** None. memory-lint asserts PARLL limits ≤ 4 and distributor policy.max_parallel ≤ PARLL.max_workers.

**Negative test [GATENEG].** Planted: selftest with max_parallel 8 vs max_workers 4 → exit 1.

#### BL-WORK-15: sub-agents cannot push; publishing is a human (or App) step — today a regex denylist in dkd only; enforce with branch protection instead

- **Tier:** standard
- **State:** **partial**
- **Stage:** 7
- **Effort:** S
- **Arrives via:** here
- **Depends on:** O-3

**Evidence**

- .dk/distributor.yaml:86-98 regex denylist (`\bgit\s+push\b`) applies to dkd's tool loop only and is bypassable (TL-090/091)
- No committed ruleset; branch protection unverifiable from the repo

**Target.** Work contract: enforce with branch protection (rulesets-as-code).

**Change.** Stage 7 ruleset (BL-WORK-09) on main: pull_request required, non_fast_forward, no bypass actors except the org admin role; restate AGENTS.md hand header: "Agent sessions can push branches; only PRs reach main."

**Negative test [GATENEG].** Planted: rulesets-drift selftest fixture missing the `pull_request` rule → exit 1; manual evidence in stage-status: `git push origin HEAD:main` from a scratch branch is rejected (record the rejection text).

#### BL-WORK-16: Tasks carry [model:<lane>] / [fallback:<lane>]; lanes (impl-premium, impl-mid, docs-cheap) map to each CLI's model id. Budgets SPEND, MDLFL, PARLL, CTXBG.

- **Tier:** standard
- **State:** **met**
- **Stage:** 4
- **Effort:** S
- **Arrives via:** here (lint) / dkify (resolution)
- **Depends on:** —

**Evidence**

- .dk/models.yaml:3-7 lanes fast/docs/mid/premium/judge; distributor routes by lane; 002 tasks.md keeps 172 pre-3.0 markers ([model:opus|sonnet|flash|docs]) which resolve by design — dkify config/lane_migrate.py docstring "TASKS.md IS NEVER REWRITTEN"
- The manifest's lane names (impl-premium, impl-mid, docs-cheap) are wrong; truth ledger TL-087 wins

**Target.** dkify 3.0 lanes.

**Change.** None. New specs (004 onward) use lane names only; memory-lint warns (summary, not fail) on pre-3.0 markers in specs created after 003.

**Negative test [GATENEG].** Planted: memory-lint selftest fixture .dk/specs/005-x/tasks.md with `[model:opus]` → warning line in summary; `[model:bogus]` → exit 1 (unknown lane).

#### BL-WORK-17: supervisor runs brief -> merged PR and escalates on exactly four triggers (destructive, unresolvable ambiguity, …)

- **Tier:** advanced
- **State:** **partial**
- **Stage:** 11
- **Effort:** M
- **Arrives via:** dkify-upgrade (generated skills)
- **Depends on:** D-9

**Evidence**

- DK-OS has /dk-conductor (.claude/skills/dk-conductor; .dk/specs/*/conductor-status.md) and a supervisor log, but no fixed escalation-trigger list (Alchemy dk.supervisor has four)

**Target.** dk-alchemy/.claude/skills/dk.supervisor (brief → merged PR, four escalation triggers).

**Change.** Advanced. Take D-9 via upgrade when released; no DK-OS hand edit (skill bodies are generated).

**Negative test [GATENEG].** dkify-side fixture: conductor given a destructive-action task must stop with the "destructive" trigger. DK-OS test: none beyond `dkify check`.

#### BL-WORK-18: critic subagents end with a machine-parseable VERDICT line; irreversible items need an ADR + two-critic quorum

- **Tier:** advanced
- **State:** **missing**
- **Stage:** 11
- **Effort:** M
- **Arrives via:** dkify-upgrade + here (pr-lint rule)
- **Depends on:** D-9

**Evidence**

- No critic VERDICT-line or two-critic quorum in DK-OS (Alchemy dk.drive only)

**Target.** dk-alchemy/.claude/skills/dk.drive.

**Change.** Advanced. Take D-9 via upgrade; until then record in stage-status that irreversible items (migrations on append-only tables, prod overlay changes) need an ADR in decisions.md.

**Negative test [GATENEG].** dkify-side (critic output parser rejects a missing VERDICT line). DK-OS: memory-lint rule — a PR touching packages/database/prisma/migrations/** that drops/alters an [IMMUT] table must cite a D-number in its body (pr-lint fixture without it → exit 1).

#### BL-WORK-19: attribution

- **Tier:** minimum
- **State:** **partial**
- **Stage:** 3
- **Effort:** M
- **Arrives via:** here now (project scripts); dkify-upgrade later if D-6 ships a generated hook
- **Depends on:** D-6 (converge on dkify's hook/`dkify attribution check` later), dkify ≥ rc3 on workstations

**Evidence**

- Rule is prose: .dk/memory/attribution.md:21-67; lesson .dk/memory/lessons.md:50-55 (~40 commits, dkos-A-07, TL-157)
- 127 harness commits under the founder identity (data/DK-OS-v3.gitlog-full.txt, this pass): 111 "dkify: merge <feature>/T### (…", 3 "Swarm: merge T###", 13 "Record T### ledger row"; 2026-09-24T00:52 → 2026-09-27T22:53; 81 further founder commits (incl. squash merges)
- dkify rc3 now attributes engine merges (dkify implement.py:1980-1987 #260, swarm.py:407); "Record T### ledger row" has no dkify source — it is agent-session output

**Target.** dkify attribution resolver (best-in-class P12, client side); commit-msg hook + CI check are new everywhere (lessons-patterns.md §12 "Day one").

**Change.** Stage 3: (1) scripts/ci/check-attribution.mjs `--range <base>..<head>` (Node, git only): reads identity and trailer from .dk/memory/attribution.md; for each non-merge-by-GitHub commit: R1 banned trailers (attribution.md:58-65 list) → fail; R2 author == bot ⇒ message ends with the 3-line trailer block; R3 message carries `Co-Authored-By: Dkify` or `Run-Id:` ⇒ author must be the bot (the lessons.md:50-55 case: trailer right, author wrong); R4 subject matches `^(dkify: merge |Swarm: merge |Record T\d+ ledger row|T\d{3}: )` ⇒ author must be the bot (the 127); commits authored before .github/attribution-since (ISO date = Stage 3 merge) are skipped; shallow → exit 2. Emits `::error title=[ATTRB]::<short sha> "<subject>" authored by <name> — fix: git rebase -x 'git commit --amend --no-edit --author="Dkify by Data Kinetic <dkify@datakinetic.com>"' <base>`. (2) Job `CI / attribution` (pull_request, fetch-depth 0, range = base.sha..head.sha). (3) scripts/git-hooks/commit-msg: rejects banned trailers always; when CLAUDECODE=1 or DKIFY_AGENT=1 (verify the variable Claude Code exports) and `git var GIT_AUTHOR_IDENT` is not the bot → reject with the fix text. Installed by new target `hooks` in .dk/make/dkos.mk (`git config core.hooksPath scripts/git-hooks`) and prepended to .dk/config.yaml:114 worktree_setup. (4) Tag ATTRB in .dk/tags.yaml: command `node scripts/ci/check-attribution.mjs --selftest`.

**Negative test [GATENEG].** Planted: `--selftest` builds a temp repo with four commits and requires: human author + `Co-Authored-By: Dkify` trailer → exit 1; human author + subject "Record T042 ledger row" → exit 1; bot author + `Co-Authored-By: Claude …` → exit 1; bot author + correct trailer → exit 0. commit-msg hook test: `CLAUDECODE=1 GIT_AUTHOR_NAME="Nick King" git commit` in a temp repo with core.hooksPath set → rejected.

#### BL-WORK-20: telemetry

- **Tier:** advanced
- **State:** **met**
- **Stage:** none (met; guarded by dkify tests or existing DK-OS tests)
- **Effort:** S
- **Arrives via:** here (server code)
- **Depends on:** —

**Evidence**

- Server side: apps/api/src/runs/redact.ts:2-3,44-46 scrub before persistence; packages/sandbox/src/env.ts:1-4 closed ten-variable allowlist + per-run LiteLLM key; run-sync.controller.ts:39-40 `/v1/run-sync` under dkos:runs:write (TL-112, TL-114, dkos-CONTROLPLANE-01..04)
- Client side off: .dk/config.yaml:71-79 telemetry.enabled false

**Target.** DK-OS v3 (server best-in-class) + dkify (client).

**Change.** None for the baseline item. The W5 client acceptance is DKOS-11.

**Negative test [GATENEG].** Existing: [NOKEY] tag test packages/sandbox/test/env-allowlist.test.ts and apps/api/test/runs/redact.test.ts, now run by `CI / tags` (Stage 1) with file_exists legs.

### DK-OS-specific items

#### DKOS-01: No-op tag gate in ci.yml → dkify from the pinned image

- **State:** **missing**
- **Stage:** 1
- **Effort:** M
- **Maps to:** BL-CI-G-21, BL-CI-G-11, BL-HOOK-06, BL-HOOK-08
- **Arrives via:** here
- **Depends on:** O-1

**Evidence**

- ci.yml:53-67 (exit 0 when dkify absent; exit 2 → 0)

**Change.** Delete ci.yml:49-67; add `CI / tags` (BL-CI-G-21) with scripts/ci/install-dkify.sh and .github/dkify-image.txt.

**Negative test [GATENEG].** Planted NOLOG + missing-test + bad-image steps (BL-CI-G-21, -13, BL-HOOK-08).

#### DKOS-02: `make test` passes with 0 suites

- **State:** **missing**
- **Stage:** 2
- **Effort:** S
- **Maps to:** BL-CI-G-12
- **Arrives via:** here + dkify-upgrade (generated suites.mk)
- **Depends on:** D-4

**Evidence**

- ci.yml:46-47; .dk/make/suites.mk:35-58; Makefile:39 (no .dk/make/<slug>.mk registers a suite)

**Change.** Stage 2 interim: ci.yml step → `make lint-make lint-suites`. Stage 9: `.dk/make/dkos.mk` with `DK_TEST_DELEGATE := pnpm test` after D-4.

**Negative test [GATENEG].** Stage 9 step `make test DK_TEST_DELEGATE=` must fail with "0 suites".

#### DKOS-03: `[ ! -f test ] ||` guards → file_exists legs

- **State:** **missing**
- **Stage:** 1
- **Effort:** S
- **Maps to:** BL-CI-G-13
- **Arrives via:** here (seeded)
- **Depends on:** —

**Evidence**

- .dk/tags.yaml 15 tags (see BL-CI-G-13)

**Change.** See BL-CI-G-13.

**Negative test [GATENEG].** Planted test-file removal (BL-CI-G-13).

#### DKOS-04: Two workflows named `ci` and `CI`

- **State:** **partial**
- **Stage:** 7
- **Effort:** S
- **Maps to:** BL-CI-G-02
- **Arrives via:** here (seeded ci.yml deletion)
- **Depends on:** O-3

**Evidence**

- ci.yml:1 `name: ci` and ci.yaml:34 `name: CI`; both have a job `test`; contexts `ci / test` vs `CI / test (api)` (ci-emissions §1, ci-DK-OS-v3-08)

**Change.** Stage 2: add `make-guards` (make lint-make lint-suites + the lint-suites probe from ci.yml:69-86, using the stricter name-check from dkify templates/scaffold/github-ci.yml:71-85) and `secrets` jobs to ci.yaml. Stage 7: move required contexts in the committed ruleset from `ci / test` to `CI / make-guards` + `CI / secrets`, apply, then `git rm .github/workflows/ci.yml` in the same PR (seeded-deleted is respected: dkify src/dkify/scaffold/refresh.py:213-217). Rule WP-NAMES: no two workflow `name:` values equal case-insensitively.

**Negative test [GATENEG].** Planted: fixture pair ci-a.yaml `name: ci` + ci-b.yaml `name: CI` → workflow-policy exit 1.

#### DKOS-05: standards.yaml @main + unknown-is-green

- **State:** **partial**
- **Stage:** 5
- **Effort:** S
- **Maps to:** BL-CI-G-07, BL-CI-G-14
- **Arrives via:** here
- **Depends on:** A-1, A-2, O-2

**Evidence**

- standards.yaml:44,58,66 `@main`; :18-21 unknown by design; dependabot.yml:3

**Change.** See BL-CI-G-07 and BL-CI-G-14.

**Negative test [GATENEG].** check-pins selftest + standards-verdict.sh selftest.

#### DKOS-06: Build change-detection fails open

- **State:** **partial**
- **Stage:** 2
- **Effort:** S
- **Maps to:** BL-CI-G-09, BL-CI-G-16
- **Arrives via:** here (project workflow)
- **Depends on:** —

**Evidence**

- build.yaml:50-52 fetch-depth 2; :61 `git diff --name-only HEAD^ HEAD || true`; :76 `if: needs.detect.outputs.services != '[]'` — a diff error or a multi-commit push whose service change is not in the last commit skips the build green (ci-emissions S7, ci-DK-OS-v3-06)
- No image scan before push (ci-DK-OS-v3-06)

**Change.** Extract detection to scripts/ci/select-services.sh <before> <after> <event>: `set -euo pipefail`; shallow → exit 2; event workflow_dispatch, empty/all-zero BEFORE, or `git cat-file -e $BEFORE^{commit}` failing → print all services; else `git diff --name-only "$BEFORE" "$AFTER"` with no `|| true`. build.yaml detect: checkout fetch-depth 0, call the script with `${{ github.event.before }}` `${{ github.sha }}` `${{ github.event_name }}`, write a step summary listing why each service was (not) selected. Add a Trivy (aquasecurity/trivy-action pinned SHA) scan of the pushed image with `exit-code: 1` on CRITICAL, report-only summary for HIGH (follow-on; not a baseline item).

**Negative test [GATENEG].** Planted: scripts/ci/select-services.test.sh (aux-tests): temp repo c0→c1 (touch apps/api/x)→c2 (touch docs/y); select(c0,c2,push) must include api; select(deadbeef,c2,push) → all; select(c0,c2,workflow_dispatch) → all; run inside a --depth 1 clone → exit 2.

#### DKOS-07: AGENTS.md hand-written drift

- **State:** **partial**
- **Stage:** 4
- **Effort:** S
- **Maps to:** BL-REPO-01
- **Arrives via:** here
- **Depends on:** D-11

**Evidence**

- AGENTS.md:20, :29-30, :36 (TL-020, TL-159, dkos-C-07); CONTRIBUTING.md:3 also stale (dkos-C-07)

**Change.** See BL-REPO-01; also run check-context.mjs over CONTRIBUTING.md and README.md (path references only).

**Negative test [GATENEG].** check-context selftest (BL-REPO-01).

#### DKOS-08: Attribution enforcement (127 harness commits under the founder identity)

- **State:** **partial**
- **Stage:** 3
- **Effort:** M
- **Maps to:** BL-WORK-19
- **Arrives via:** here
- **Depends on:** D-6

**Evidence**

- data/DK-OS-v3.gitlog-full.txt: 127 commits (111 dkify merge, 3 swarm merge, 13 ledger-row) authored "Nick King"

**Change.** See BL-WORK-19. History is not rewritten (published commits); the acceleration data keeps treating those 127 as agent output (acceleration.md caveat 5).

**Negative test [GATENEG].** check-attribution selftest (BL-WORK-19).

#### DKOS-09: CODEOWNERS / PR template / rulesets-as-code

- **State:** **missing**
- **Stage:** 7
- **Effort:** M
- **Maps to:** BL-WORK-06, BL-WORK-08, BL-WORK-09, BL-WORK-10
- **Arrives via:** here
- **Depends on:** O-3

**Evidence**

- .github/ holds dependabot.yml, path-classifier.yaml, workflows/ only (dkos-A-01, TL-130)

**Change.** Stage 7 bundle.

**Negative test [GATENEG].** Selftests under BL-WORK-06/08/09/10.

#### DKOS-10: Step summaries + file= annotations on the core CI workflow

- **State:** **missing**
- **Stage:** 6
- **Effort:** M
- **Maps to:** BL-CI-G-24
- **Arrives via:** here
- **Depends on:** D-7

**Evidence**

- ci.yaml: no GITHUB_STEP_SUMMARY, no `::error`; :160-163 bare git diff (ci-DK-OS-v3-05)

**Change.** See BL-CI-G-24.

**Negative test [GATENEG].** emit.test.sh + planted stale client.

#### DKOS-11: Accept dkify's sync client (W5) on /v1/run-sync

- **State:** **partial**
- **Stage:** 10
- **Effort:** M
- **Maps to:** BL-WORK-20
- **Arrives via:** here (project tests/pins)
- **Depends on:** D-10, D-13, O-1

**Evidence**

- Server ready: run-sync.controller.ts:39-54 (`@Controller('v1/run-sync')`, `@ContractBody('dk.run.sync.v2')`, dkos:runs:write); capabilities.controller.ts:24-38 advertise runSync (v1) false, runSyncFeature true
- dkify 3.0.0rc3 posts to Carbon's /orgs/:orgId/runs/sync, defaults to v1, falls back to v1 (TL-113) — forbidden by .dk/specs/003-enable-dkify-enrollment/spec.md:296
- apps/api/test/mesh/dkify-client.contract.test.ts:17-22 bridges the pinned 2.5.1 client with a path-rewriting adapter (B121); :13-15,52 the suite SKIPS unless DKIFY_CONTRACT_REQUIRED=1, which no workflow sets
- Pins: packages/contracts/dkify/dkify-pin.json:9 and infra/e2b/runner-manifest.json:9-11 at 8b2f369 (2.5.1)
- Work order .dk/plans/work-orders/2026-09-24-dkify-split-and-enrolment.md:114-128 (W5)

**Change.** Stage 10: (1) re-pin: `node scripts/check-dkify-contracts.mjs --write` against the D-10 dkify SHA, update dkify-pin.json ref, runner-manifest.json sha+version (build.mjs refuses a mismatch), re-file brief 004 if its schemas changed (scripts/briefs/verify.mjs), .github/dkify-image.txt to the same SHA. (2) New apps/api/test/runs/dkify-run-sync.contract.test.ts modelled on dkify-client.contract.test.ts: a Python DRIVER invokes dkify's own run-sync sender (the function in dkify run_sync.py / telemetry flush that D-10 exposes — name it from the released code, do not guess) against the booted test app; assert request path `/v1/run-sync`, headers `X-DKOS-Org`, `Idempotency-Key`, `User-Agent: dkify/…`, body schema dk.run.sync.v2, receipt `stored: true`; replay with the same Idempotency-Key returns the original receipt; a hand-built dk.run.sync.v1 envelope gets 400. (3) Delete the B121 adapter from dkify-client.contract.test.ts (the client now speaks /v1/mesh). (4) ci.yaml contract job: install dkify with scripts/ci/install-dkify.sh, export DKIFY_PYTHON=$(python3 -c "import sys;print(sys.executable)") and DKIFY_CONTRACT_REQUIRED=1. (5) Update work order W5 status and 003/004 stage-status.

**Negative test [GATENEG].** Planted: contract job step runs the real-client file with DKIFY_CONTRACT_REQUIRED=1 and DKIFY_PYTHON=/usr/bin/false and requires a non-zero exit (skip is a failure); the v1-envelope case in the new test is itself the negative for the server.

#### DKOS-12: Root `pnpm test` suites that CI never runs

- **State:** **missing**
- **Stage:** 2
- **Effort:** S
- **Maps to:** BL-CI-G-12
- **Arrives via:** here
- **Depends on:** —

**Evidence**

- package.json:14 `test` = vitest unit+integration && node --test scripts/briefs/verify.test.mjs && python3 -m unittest discover -s infra/e2b/shim
- ci.yaml:116-119 runs only `vitest run --project unit --project integration` — verify.test.mjs and infra/e2b/shim/test_ingest_shim.py run on no runner (found in this pass; same defect class as ci.yml:12-18 describes)

**Change.** Stage 2: new ci.yaml job `aux-tests` (timeout 10): `node --test scripts/briefs/verify.test.mjs`, `python3 -m unittest discover -s infra/e2b/shim -p 'test_*.py'`, and every `scripts/ci/*.test.sh`. Add workflow-policy rule WP-TESTS: every `*.test.mjs`, `test_*.py` and `*.test.sh` tracked outside node_modules must be named (file or directory) by some `run:` in a pull_request workflow — a DK-OS-sized version of Alchemy FRESH's test-run signal.

**Negative test [GATENEG].** Planted: WP-TESTS selftest with a fixture tree containing `infra/x/test_orphan.py` and no workflow naming it → exit 1.

#### DKOS-13: A11Y tag guidance claims CI runs Playwright + axe; no e2e suite exists

- **State:** **partial**
- **Stage:** 4
- **Effort:** S
- **Maps to:** BL-CI-G-17
- **Arrives via:** here (seeded tags.yaml)
- **Depends on:** —

**Evidence**

- .dk/tags.yaml:345 "CI adds Playwright + axe in the e2e suite"; no package defines test:e2e and no workflow runs it (found in this pass)

**Change.** Stage 4: restate the comment to "Per-edit and CI: Biome a11y rules only. No browser a11y test exists yet." (or add the e2e suite as its own feature spec — out of scope here).

**Negative test [GATENEG].** check-context path/claim lint cannot prove a sentence; the test is the tag job running the A11Y biome leg with a planted `<img>` without alt in apps/app (temp file) → must fail.

#### DKOS-14: dkify pins disagree (ci.yaml literals vs runner manifest)

- **State:** **partial**
- **Stage:** 5
- **Effort:** S
- **Maps to:** BL-CI-G-25
- **Arrives via:** here
- **Depends on:** —

**Evidence**

- ci.yaml:241-242,255-256 `main-52d5359`, `DKIFY_RUNNER_SHA: 52d5359…`, `2.5.1` vs runner-manifest.json:9-11 `8b2f369…`

**Change.** See BL-CI-G-25.

**Negative test [GATENEG].** check-pins selftest.

#### DKOS-15: CHANGELOG.md documents the deleted probe CLI

- **State:** **partial**
- **Stage:** 5
- **Effort:** S
- **Maps to:** BL-CI-G-25
- **Arrives via:** here
- **Depends on:** —

**Evidence**

- CHANGELOG.md:9-19 "Initial release of `probe`" (probe removed in 002 T016, tags.yaml:92-94)

**Change.** See BL-CI-G-25.

**Negative test [GATENEG].** check-context lint: CHANGELOG.md must start with `## Unreleased` after the title (fixture without → exit 1).

#### DKOS-16: Contract suite for the real dkify client skips silently in CI

- **State:** **missing**
- **Stage:** 10
- **Effort:** S
- **Maps to:** BL-CI-G-12
- **Arrives via:** here
- **Depends on:** D-10

**Evidence**

- dkify-client.contract.test.ts:13-15 "A client at another version, or none, skips the file"; :52 REQUIRED only when DKIFY_CONTRACT_REQUIRED=1; no workflow sets it or DKIFY_PYTHON (grep)

**Change.** Stage 1 interim: set DKIFY_CONTRACT_REQUIRED=1 in the contract job only if the pinned 2.5.1 wheel can be installed there (e2b-templates stages it only on main); otherwise record the skip in the step summary as `SKIPPED (no client)` and make it required in Stage 10 (DKOS-11).

**Negative test [GATENEG].** See DKOS-11 planted step.

#### DKOS-17: Classifier warn mode with prod overlays present

- **State:** **partial**
- **Stage:** 7
- **Effort:** M
- **Maps to:** BL-CI-G-15, BL-CI-G-23
- **Arrives via:** here
- **Depends on:** A-3

**Evidence**

- path-classifier.yaml:26 warn; k8s/overlays/prod and .gitops/prod exist

**Change.** See BL-CI-G-15.

**Negative test [GATENEG].** classifier-selftest.

## Open decisions and caveats

- **Two approvers for prod paths (BL-WORK-06).** With one active human, a hard two-approver rule blocks every prod PR. The default in this plan is one code-owner review. The file then says so, rather than claiming two.
- **Classifier set to block (BL-CI-G-15).** This accepts Alchemy's known cost: a new top-level directory must be classified in the PR that adds it. The DK-OS header argued for waiting until promotion. The prod overlays now exist.
- **Hook output channels (BL-HOOK-02, D-12).** The claim that an exit-0 stderr warning never reaches the model is my inference from Claude Code's hook contract, not a research finding. Verify it before asking dkify for D-12. The same caution applies to the environment variable the commit-msg hook uses to detect an agent session (`CLAUDECODE`).
- **The 127 commits** were counted in this pass from `data/DK-OS-v3.gitlog-full.txt`, using the subject patterns in `pres/analyze.py:31`. History is not rewritten. The check applies only after the `.github/attribution-since` cutoff.
- **Run data (BL-CI-G-26 to G-30).** These need GitHub API access, which this research did not have. The metrics workflow is designed to run with the repo's own token (`actions: read`), except G-29, which needs to read rulesets.
