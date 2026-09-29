# DK Issue Label System — `behavior-labs-ai` & `dk-alchemy`

> How GitHub issue/PR labels are defined, applied, governed, and (attempted to be)
> coordinated across `data-kinetic/behavior-labs-ai`, `data-kinetic/dk-alchemy`,
> and the `data-kinetic/dk-planning` coordination repo.
>
> A path written `<repo>:<path>` lives in that `data-kinetic` repository, not in this
> project.
>
> Status as of 2026-05-15. Based on direct inspection of `issue-labels.json`,
> `path-classifier.yaml`, all `.github/workflows/`, issue templates, the
> platform-api `labels.py`, and live `gh label list` / issue data.

---

## TL;DR

- Both repos share a **prefixed taxonomy**: `type/`, `priority/`, `status/`, `risk/`,
  `program/` (+ repo-specific families). The shared vocabulary is **convention, not
  enforced** — there are two independent, divergent canonical sources.
- **`behavior-labs-ai`** = file-driven. `behavior-labs-ai:.github/issue-labels.json` is the source of
  truth; `labels-sync.yaml` upserts it (never prunes). A large suite of
  `issue-*.yaml` governance workflows enforces lifecycle rules — but **all scheduled
  runs are dry-run**; only the on-close regression enforcer mutates state in real time.
- **`dk-alchemy`** = API-driven. No committed label file and no labels-sync workflow.
  Canonical labels live in **code** (`platform-api` `labels.py`) and are pushed via
  `POST /labels/sync/{repo}`. Its key automation is a **path→label PR classifier**.
- **Cross-repo coordination is mostly manual/aspirational.** `dk-planning` has **no
  CI, no workflows, no canonical label file**. The `dk-managed` *label* is essentially
  orphaned; the real platform-membership signal is the `dk-managed` GitHub **topic**.

---

## 1. The Shared Prefix Taxonomy

Both repos converge (loosely) on the same `prefix/value` scheme. The semantics are
identical where the families overlap:

| Prefix | Meaning | Members | In both repos? |
|---|---|---|---|
| `type/` | Nature of work | `bug`, `enhancement`, `security`, `chore`, `refactor`, `dependency`, `docs` | Partial — BLA has all 7; dk-alchemy has `bug/enhancement/security/chore` |
| `priority/` | Urgency | `p0` (critical), `p1` (high), `p2` (medium), `p3` (low/backlog) | Yes |
| `status/` | Lifecycle state | `triage`, `spec-needed`, `planned`, `in-progress`, `blocked`, `review`, `done`, `archived` | Yes (same set) |
| `risk/` | Risk tier | `critical`, `high`, `medium`, `low` | Yes |
| `program/` | Program membership / closure obligation | `sanofi`, `regression-test-required`, `dk-phantom`, `bugbash` | Partial — BLA has all; dk-alchemy has `bugbash`, `regression-test-required` |
| `workstream/` | Roadmap scope | `data-collection`, `data-management`, `analytics-decision`, `product-experience`, `platform-foundation` | **BLA only** |
| `surface/` | Codebase area | `client-app`, `admin-app`, `api`, `design-system`, `infra` | **BLA only** |
| `ci/` | Bot-filed CI incidents | `build-failure`, `registry-drift` | **BLA only** |

Repo-specific (non-prefixed or local) labels are detailed in §2.5 and §3.4.

**Reading a label set:** an issue is fully classified when it carries one each of
`type/*`, `priority/*`, `status/*`, plus optionally `risk/*`, `surface/*`,
`workstream/*`, and any `program/*` obligations. Example:
`[type/bug, surface/api, priority/p0, status/blocked, program/regression-test-required]`.

---

## 2. `behavior-labs-ai` — File-Driven Governance

### 2.1 Canonical source — `behavior-labs-ai:.github/issue-labels.json`

- A flat JSON array of `{ name, color, description }`. **42 labels** across 8 prefix
  families. This is the declared source of truth.
- Descriptions are operationally meaningful and encode obligations, e.g.:
  - `program/regression-test-required` → "Issue must map to an automated regression
    test before closure."
  - `program/dk-phantom` → "Issue must be represented in dk-phantom scenario coverage."
  - `ci/build-failure` → "Auto-filed by `build-deploy.yaml` when CI pipeline fails."

### 2.2 Sync mechanism — `behavior-labs-ai:.github/workflows/labels-sync.yaml`

- **Trigger:** `workflow_dispatch` + push to `main`/`staging` touching
  `issue-labels.json` or `behavior-labs-ai:scripts/issues/sync-labels.sh`.
- **Behaviour:** runs `gh label create --force` per JSON entry — an **idempotent
  upsert** (creates or updates color/description).
- **Additive only — never prunes.** It does not list or delete labels absent from the
  JSON. Consequence: the live repo has **~57 labels vs 42 declared** (≈15 of drift):
  GitHub defaults (`duplicate`, `wontfix`), Dependabot (`dependencies`, `javascript`),
  process labels (`epic`, `needs-decision`, `dk-managed`, `triage-summary`, `P1`,
  `source/user-feedback`), governance-only labels (`program/bug-bash-triage`,
  `program/bug-bash-stub`) **that the enforcement scripts depend on but that are not
  declared in the canonical JSON**.

### 2.3 Governance workflows (the lifecycle enforcement engine)

All `issue-*.yaml` enforcers share a shape: cron schedule + `workflow_dispatch` with
`dry_run` default `"true"`, running a `scripts/issues/*.mjs` policy script.
**Critical operational fact: every scheduled cron run is dry-run (report-only). Labels
are written only on manual dispatch with `dry_run=false`, or by the one event-driven
enforcer below.**

| Workflow | Trigger | Reads | Writes / Action | Rule |
|---|---|---|---|---|
| `issue-regression-enforcement.yaml` | `issues: [closed]` (real-time) | `priority/p0\|p1`, issue body | **Reopens issue**, adds `status/blocked` + `program/regression-test-required` | A closed P0/P1 **must** contain both `vitest` AND `dk-phantom` in the body, else it is force-reopened. **The only production-mutating label automation.** |
| `issue-regression-closure-gates-enforcement.yaml` | hourly cron + dispatch | P0/P1 issues, linked PRs | Comment (only on `--apply`) | P0/P1 can close only with ≥1 valid vitest ref AND ≥1 valid dk-phantom ref (or active exception). Linked PRs get a blocking merge-gate. |
| `issue-status-traceability-enforcement.yaml` | hourly cron + dispatch | `program/bug-bash-*` issues, `status/*` | Blocking violation comment | Enforces the **status state machine** (see §2.6). Illegal transitions are blocking. PRs need tracker + evidence links. |
| `issue-stub-governance.yaml` | daily 03:00 UTC + dispatch | `program/bug-bash-stub` | Adds `status/planned` (escalate) or closes issue | 7-day SLA on stubs: escalate if `p0/p1/customer-impact`, else auto-close. |
| `issue-triage-evidence-enforcement.yaml` | hourly cron + dispatch | `program/bug-bash-triage`, body | Adds `status/planned` or closes | Body must have repro / expected-vs-actual / environment / impact within 24h; non-compliant after 72h → escalate or close. |
| `issue-risk-prioritization-sync.yaml` | every 15 min + dispatch | `program/bug-bash-triage`, body | Writes **dynamic** `risk/customer-impact/*`, `risk/data-correctness/*`, `risk/priority/tier-N`, `risk/sanofi-critical`; **prunes stale `risk/*`** | Computes `weightedScore = customerImpact*2 + dataCorrectness` → tier. The **only** routine that deletes labels (only on `--apply`). |
| `issue-risk-prioritization-report.yaml` | Mon 00:20 UTC | issues (read) | Commits weekly compliance MD | Reporting only. |
| `issue-gamification-scoreboard.yaml` | Mon 08:00 UTC | closed issues (read) | `$GITHUB_STEP_SUMMARY` only | Scores closed issues (p0=8…p3=1, +2 for vitest+dk-phantom). No label writes. |
| `issue-weekly-top10-p1-report.yaml` | Mon 00:10 UTC | unresolved P1 (read) | Commits weekly top-10 MD | Reporting only. |
| `dk-phantom-validate.yaml` | PR/push to `tests/dk-phantom/**` | — | CI gate | Validates dk-phantom scenario JSON (`PHANTOM-SANOFI-###`, linked issue, steps/assertions). Backstops the `program/dk-phantom` obligation. |
| `enrollment-check.yaml` | PR to main/staging | — | CI gate | Calls dk-alchemy's reusable `consumer-enrollment-check.yaml`. Infra governance, not labels. |

> ⚠️ **Two key gaps worth noting in any process discussion:** (a) the canonical
> `risk/critical|high|medium|low` set is **never written by automation** — the
> risk-sync writes a *different* dynamic `risk/customer-impact/*` + `risk/priority/tier-N`
> namespace that isn't in `issue-labels.json`; (b) the governance scripts key off
> `program/bug-bash-triage` / `-stub` which are also **not** in the canonical JSON.
> The declared taxonomy and the operative taxonomy have diverged.

### 2.4 Issue templates → auto-applied labels

`behavior-labs-ai:.github/ISSUE_TEMPLATE/config.yml` disables blank issues. Four templates, each
seeding labels via `labels:` frontmatter:

| Template | Auto-applied labels |
|---|---|
| Bug Bash Triage (`bug-bash-triage.yml`) | `program/bug-bash-triage` |
| Bug: Staging Regression (`bug-staging.yml`) | `type/bug`, `status/triage`, `program/sanofi`, `program/regression-test-required` |
| Functional Gap (`functional-gap.yml`) | `type/enhancement`, `status/triage`, `program/sanofi` |
| Test Debt (`test-debt.yml`) | `type/chore`, `status/triage`, `program/sanofi`, `program/regression-test-required`, `program/dk-phantom` |

`surface/*`, `workstream/*`, `priority/*`, `risk/*` appear as **dropdown options**
inside templates but are captured as form *text*, not auto-applied — they must be
added manually. Every non-triage template seeds `status/triage` (lifecycle entry) and
`program/sanofi` (Sanofi-first program).

Supporting configs: `behavior-labs-ai:.github/sanofi-issue-matrix.json` (5 project types × 6 function
groups backing `program/sanofi`) and `behavior-labs-ai:.github/staging-sweep-endpoints.json`
(health-endpoint inventory feeding staging-sweep issue generation). Neither mutates
labels.

### 2.5 Bot-applied vs human-applied

- **Template/human at creation:** `type/*`, `status/triage`, `program/*` (frontmatter);
  `surface/*`, `workstream/*`, `priority/*`, `risk/*` (manual).
- **Bot-applied:**
  - `ci/build-failure` (by `build-deploy.yaml`), `ci/registry-drift` (by
    `registry-drift-sentinel.yaml`) — auto-filed CI incident issues.
  - `status/blocked` + `program/regression-test-required` — added (and issue reopened)
    by `issue-regression-enforcement.yaml` on a non-compliant P0/P1 close.
  - `status/planned` — added by stub/triage enforcers on escalate (`--apply` only).
  - Dynamic `risk/*` namespace — by the risk-prioritization sync (`--apply` only).

### 2.6 The `status/*` state machine

Enforced (for `program/bug-bash-*` issues) by `status-transition-policy.ts`. Canonical
sequence and the **strict allowed-transition whitelist**:

```
status/planned ─▶ status/in-progress ─▶ status/review ─▶ status/done
                          ▲                    │
                          └──── rework ◀────────┘   (review → in-progress)
status/done ─▶ status/in-progress                   (reopen)
```

- Illegal jumps (e.g. `planned → done`, skipping `review`) = **blocking violation**.
- Previous status persisted via an HTML body marker
  `<!-- status-transition-prev:status/x -->`.
- `triage`, `spec-needed`, `blocked`, `archived` are entry/exception states **outside**
  the validated sequence.
- Independently, the real-time `issue-regression-enforcement.yaml` enforces a **closure
  gate**: closing a P0/P1 without vitest+dk-phantom force-reopens and stamps
  `status/blocked`.

---

## 3. `dk-alchemy` — API-Driven Sync + Path Classifier

### 3.1 Canonical source — the platform-api (NOT a file)

- **There is no `issue-labels.json`, no `labels.yml`, and no labels-sync workflow** in
  dk-alchemy. `.github/` contains only `ISSUE_TEMPLATE/`, `path-classifier.yaml`, and
  `workflows/`.
- Canonical labels live **in code**: `dk-alchemy:src/platform-api/src/platform_api/routers/labels.py`
  → `LABEL_TAXONOMY` (categories `type`, `priority`, `status`, `risk`). Endpoints:
  - `GET /labels/taxonomy` — the canonical taxonomy.
  - `POST /labels/sync/{repo}` — create-if-missing / PATCH-if-drifted / skip per label.
  - `GET /labels/audit` — org-wide compliance: `missing`, `extra`, `mismatched`,
    `compliant` per repo.
- Governance is therefore an **API push model**: an operator/automation calls
  `POST /labels/sync/{repo}` against platform-api. The committed taxonomy is narrower
  than the live repo (code defines `type/feature`; repo carries `type/enhancement` +
  extra `status/*`). The audit **tolerates** repo-local extras and bare `P0/P1/P2`.

### 3.2 Path classifier — `dk-alchemy:.github/path-classifier.yaml` + workflow

The repo's signature automation. `schema_version: 1`, runner
`dk-alchemy:scripts/dk-alchemy-3/classify_pr.py`. Rules evaluated narrowest-first:

| Rule | Path globs | Class | Target branch | Label applied |
|---|---|---|---|---|
| `manual-promotion-only` | `src/postgres-cnpg/**` | manual-promotion-only | `main` | **`manual-promote-only`** |
| `gitops-two-approver` | `.gitops/**` | gitops-two-approver | `main` | — |
| `npm-publish` | `packages/**` | npm-publish | `main` | — |
| `infra-direct-to-main` | `k8s/infrastructure/**`, `k8s/edge/**`, `infra/scripts/**` | infra-direct-to-main | `main` | — |
| `staging-first` | `src/platform-api/**`, `src/grafana-github-webhook/**`, `src/probe-service/**`, `src/ddns-service/**`, `k8s/apps/**` | staging-first | `staging` | — |

- **Only `manual-promotion-only` writes a label.** `path-classifier.yaml` workflow
  (`pull_request` on main/staging) reads `labels_applied[]` and runs
  `gh pr edit --add-label manual-promote-only`, then **enforces target-branch**
  (PR base must equal classified `target_branch`, else fail).
- 0 rules match → `unclassified` (error). 2+ classes → `mixed-requires-split` (fail).
  `ignore_paths` (docs, `.github/**`, `scripts/**`, etc.) → `unclassified-ignore`
  (CI short-circuits).
- **`classifier-override/bootstrap`** = operator-applied bypass for multi-class
  *foundation* PRs (e.g. the PR that wires the classifier itself). When present, a
  `mixed-requires-split` failure is downgraded to a `::warning::` and the
  target-branch gate is skipped. Audit trail = the label's GitHub timeline. Does **not**
  cover `unclassified` (rc=2). 0 current usages.

### 3.3 Other governance workflows

| Workflow | Trigger | Labels | Rule |
|---|---|---|---|
| `consumer-coupling-check.yaml` | reusable (`workflow_call`) | none | Scans **added lines only**; FAIL on hardcoded `*.infra.svc.cluster.local` DNS or new `dk-alchemy/k8s/**` files; WARN on new `PreSync` hooks. |
| `consumer-enrollment-check.yaml` | reusable | none | Asserts service in `staging-enrollment-registry.yaml`, `staging` branch exists, a `build-*.yaml` triggers on both main+staging, valid `OPTOUT.md`. |
| `enrollment-audit.yaml` | monthly cron | none | Audits enrollment registry; comments report on a tracking issue. |
| `self-enrollment-check.yaml` | PR (platform-api paths) | none | Dogfoods the enrollment check against dk-alchemy itself. |
| `gh-projects-sync.yaml` | `issues`/`pull_request` labeled/closed/reopened | **reads `status/*`** | The only workflow that reads labels for action: maps `status/review`→Review, `status/done`→Done, closed→Done, reopened→In Progress on a Projects v2 board. Writes **no** labels. |
| `promotion-lint.yaml` | PR to main (SLO paths) | none | 5 lints over `staging-slos.yaml` + Grafana rules + enrollment registry. |
| `webhook-app-drift.yaml` | PR + weekly cron | none | Asserts the `dk-auto-promoter` GitHub App permissions are exactly the allowed scope. |

Issue templates: exactly one (`consumer-coupling-tracking.md`) auto-applying
`platform-contract` + `tracking` (both not-yet-created; 0 usages).

### 3.4 dk-alchemy-specific labels

- `dk-managed` (`#0E8A16`) — "Cross-repo coordination — tracked via dk-planning".
  **No in-repo automation reads or writes it.** Manual coordination metadata. 2 issues.
- `rocksteady-ignore` (`#5319e7`) — "Do not auto-pick this issue in droid sweeps."
  An **opt-out signal for an external bot** (`rocksteady-droid`,
  `rockstead@datakinetic.com`). Context: a dk-alchemy handoff note
  (2026-04-19) — the droid opened ~50 closed-unmerged PRs in 3 weeks (issue #581 alone
  got 11 attempts). Fix: operators label such issues `rocksteady-ignore` and the droid
  skips them. **Honored entirely by the external droid, not by any dk-alchemy code.**
  Highest-usage local label (5 issues).
- `classifier-override/bootstrap` (`#fbca04`) — see §3.2.
- `migration/minio-to-seaweedfs` (`#D93F0B`) — scoped migration tracker (2 issues).
- `P0` / `P1` / `P2` (bare, grey) — legacy non-canonical duplicates of `priority/p*`.
  Still in active use (P1=5, P2=3, P0=2) → ambiguity vs the prefixed family.

---

## 4. How the Repos Are Used *Together* (Cross-Repo Reality)

This is the part most prone to misunderstanding. The honest picture:

### 4.1 `dk-managed` has a **dual identity**

| Form | Where | Purpose | Automated? |
|---|---|---|---|
| GitHub **topic** `dk-managed` | repo-level (set via `gh repo edit --add-topic dk-managed`) | The **real** platform-membership signal. `behavior-labs-ai`, `dk-alchemy`, `dk-planning` all carry it. | No — applied manually; no script discovers repos by it. |
| GitHub issue **label** `dk-managed` | issue-level, identical name/color in all repos | *Intended* to mean "tracked via dk-planning" | **No — orphaned.** 0 issues in behavior-labs-ai, 2 in dk-alchemy, 2 in dk-planning. No workflow consumes it. |

If documentation elsewhere describes the `dk-managed` *label* as the coordination
primitive, that is **aspirational** — the operative signal is the topic plus
hardcoded scripts.

### 4.2 `dk-planning` is a planning/doc repo with **no CI**

- `gh api repos/data-kinetic/dk-planning/actions/workflows` → `total_count: 0`. No
  `.github/`, no workflows, no runs.
- **No canonical machine-readable label set.** No `issue-labels.json`, no `labels.yaml`,
  no `labels/` dir. The only taxonomy definition is a **prose checklist** in
  `dk-planning:docs/onboarding.md` §8 (status / priority / team labels), described as something new
  repos should *manually* configure "matching governance scripts."
- Cross-repo "aggregation" is **on-demand and label-agnostic**:
  - `dk-planning:scripts/cross-repo-status.sh` — iterates a **hardcoded** repo list
    (`dk-alchemy dk-clusters dk-template` — **note: excludes behavior-labs-ai**) and
    filters by `priority/p0`, `status/blocked`, `status/in-progress` (not `dk-managed`).
  - `dk-planning:.claude/commands/dk-execute.md` / `dk-status.md` — Claude-orchestrated agents
    reading issues per-repo by milestone/phase, reporting to Slack via `dk-notify.sh`.
- `dk-planning:docs/issue-governance.md` explicitly flags the gaps: governance scripts are
  "behavior-labs-ai only — no other repos have governance," "no cross-repo
  visibility," "tightly coupled to behavior-labs-ai's label taxonomy." It
  **recommends** (does not implement) extracting these into org-level reusable
  workflows in `data-kinetic/.github` (which currently has no label automation either).

### 4.3 Two divergent sources of truth for the *same* taxonomy

```
behavior-labs-ai                          dk-alchemy
────────────────                          ──────────
.github/issue-labels.json   (file)        platform-api labels.py  (code)
        │                                         │
        ▼                                         ▼
labels-sync.yaml (upsert,                 POST /labels/sync/{repo}
  never prune)                              (create/patch/skip)
        │                                         │
        ▼                                         ▼
   live labels ◀───── shared prefix convention ──▶ live labels
   (~57, ~15 drift)    (NOT enforced between        (41, incl. legacy
                        repos; converge by hand)      P0/P1/P2 dupes)
```

There is **no mechanism that reconciles BLA's `issue-labels.json` against
dk-alchemy's `LABEL_TAXONOMY`**. They agree on `type/ priority/ status/ risk/`
because humans kept them aligned, and `dk-planning:docs/onboarding.md` documents the intended
shared shape — but nothing fails if they drift, and they already have
(`type/feature` vs `type/enhancement`; differing `status/*` membership; the
gh-projects-sync matrix references `status/approved`/`status/rejected` that don't
exist as labels).

---

## 5. Side-by-Side Summary

| Dimension | `behavior-labs-ai` | `dk-alchemy` |
|---|---|---|
| Canonical source | `behavior-labs-ai:.github/issue-labels.json` (file) | `platform-api` `labels.py` `LABEL_TAXONOMY` (code) |
| Sync trigger | `labels-sync.yaml` on push/dispatch | `POST /labels/sync/{repo}` (API call) |
| Prune drift? | No (additive upsert only) | Audit reports `extra`, but sync only adds/patches |
| Drift level | High (~57 live vs 42 declared) | Moderate (legacy `P0/P1/P2`, extra `status/*`) |
| Signature automation | Issue lifecycle governance suite (`issue-*.yaml`) | PR path→label classifier (`path-classifier.yaml`) |
| Real-time label writes | Only `issue-regression-enforcement.yaml` (on close) | Only `manual-promote-only` (by classifier) |
| Scheduled enforcers | Many, but **all dry-run** unless `--apply` | None write labels |
| Reads labels for action | Governance scripts (status state machine) | `gh-projects-sync.yaml` (`status/*` → board) |
| Issue templates | 4, seed `type/`+`status/triage`+`program/*` | 1, seeds `platform-contract`+`tracking` |
| External-bot label | — | `rocksteady-ignore` (honored by rocksteady-droid) |
| Cross-repo label | `dk-managed` (orphaned) | `dk-managed` (orphaned) |

---

## 6. Practical Guidance / Known Gaps

**When triaging or building tooling around these labels, keep in mind:**

1. **Don't trust `issue-labels.json` as the live set.** behavior-labs-ai never prunes;
   ~15 labels exist that aren't declared, and the governance scripts *depend* on some
   of them (`program/bug-bash-triage/-stub`). Query live labels via `gh label list`.
2. **behavior-labs-ai scheduled governance is observational.** Hourly/daily enforcers
   run dry-run. The only automation that will reopen an issue or stamp `status/blocked`
   is the **on-close** regression enforcer. Don't assume status hygiene is auto-corrected.
3. **The canonical `risk/critical|high|medium|low` labels are dead** in behavior-labs-ai
   — automation writes a separate dynamic `risk/customer-impact/*` + `risk/priority/tier-N`
   namespace instead. 0 issues carry the canonical risk labels.
4. **dk-alchemy has no committed label file** — to change its taxonomy you change
   `platform-api` code and call `POST /labels/sync/{repo}`, not a PR to `.github/`.
5. **`P0/P1/P2` (bare) vs `priority/p0…` ambiguity** in dk-alchemy: both are in active
   use. Normalize on `priority/*` and treat bare ones as legacy.
6. **Cross-repo coordination is manual.** `dk-managed` (label) does nothing. The topic
   `dk-managed` + hardcoded `gh` loops in `dk-planning/scripts/` are the actual
   mechanism, and those loops **exclude behavior-labs-ai**. There is no automated
   roll-up of `dk-managed` issues anywhere.
7. **`rocksteady-ignore` only works if the external droid honors it** — it is a request
   to `rocksteady-droid`, enforced nowhere in dk-alchemy. Pair it with a manual
   "leave this alone" comment + closing stray PRs.
8. **Intended future state** (org-level reusable governance workflows, cross-repo
   doc-gap scanner, a true canonical label source) is documented as a *recommendation*
   in `dk-planning/docs/issue-governance.md`, not implemented.

---

*Sources (`<repo>:<path>` names another `data-kinetic` repository, not this project):
`behavior-labs-ai:.github/issue-labels.json`, its `.github/workflows/*` and
`.github/ISSUE_TEMPLATE/*`, `behavior-labs-ai:.github/sanofi-issue-matrix.json`;
`dk-alchemy:.github/path-classifier.yaml`, its `.github/workflows/*`,
`dk-alchemy:src/platform-api/src/platform_api/routers/labels.py`, and a handoff note no
longer in the tree; `dk-planning:README.md`, `dk-planning:CLAUDE.md`,
`dk-planning:docs/issue-governance.md`, `dk-planning:docs/onboarding.md`,
`dk-planning:scripts/cross-repo-status.sh`; live `gh label list` / `gh issue list` data as of
2026-05-15.*
