# Backlog hygiene proposal — 2026-09-27

[NOLOG] Proposal only. No GitHub mutation, publication or product implementation is authorized by this artifact.

## Scope and preparation

Preparation plan completed: (1) compare refreshed issue/PR evidence with the binding amendments; (2) inspect final local source and preserve independent requirements; (3) cross-check all dispositions, exact mutations and unique operation counts. Controller independent review and full Group 6 acceptance remain pending.

The source baseline is `feat/hygiene-batch` at `aec9d76`. Issue metadata is **as of the controller's 2026-09-27 read-only refresh**, not a promise of current state when this proposal is applied. All 31 selected issues were OPEN. The [refresh report](../../.superpowers/sdd/2026-09-26-hygiene-batch/task20-refresh-report.md) records no delta from the prior snapshot; [selected records](../../.superpowers/sdd/2026-09-26-hygiene-batch/task20-issue-snapshot-refreshed.json) contain the exact old title/body/labels/updatedAt. [PR #339](https://github.com/data-kinetic/dkify/pull/339) was merged, but explicitly left #245's config default and forwarding open ([saved metadata](../../.superpowers/sdd/2026-09-26-hygiene-batch/task20-pr339.json)).

[Global amendments 7–8](../../.superpowers/sdd/2026-09-26-hygiene-batch/global-constraints.md) govern this proposal. The old module-import-failure/duplicate-name/count gates are superseded: retaining `harnesses` and thin compatibility adapters is permitted; names alone do not establish behavior. No request is discarded to reach a numerical target.

## Local source evidence

Source links below are repo-relative, with explicit current line numbers. They are observations from this baseline, not proof of all historical issue acceptance. GitHub issue links in the disposition table supply the separate requirement evidence.

- **E1:** [create-new-feature.sh](../../templates/scripts/create-new-feature.sh), lines 23, 33 and 77–93, implements `--no-branch` and checkout-before-write refusal; [dk-specify.md](../../templates/commands/dk-specify.md), lines 29–33, describes the flag. [upgrading-to-3.0.md](../../docs/user-guide/upgrading-to-3.0.md), line 700, explicitly records the missing project default and auto behavior. A source search found no `feature_branch` config key; `common.sh`'s `check_feature_branch` function is not that key.
- **E2:** [tags/check.py](../../src/dkify/tags/check.py), lines 108–119, runs configured commands and reports generic exit output. This path does not establish a pnpm-specific hint. No behavioral diagnostic test was executed in this documentation task; #386 remains open.
- **E3:** [graph/build.py](../../src/dkify/graph/build.py), line 33, names the shared `.dk/graph/graph.json`; [graph_cli.py](../../src/dkify/graph_cli.py), lines 227–228, declares `cmd_critical()` without a feature argument. These observations support retaining #263; its remaining asks are preserved without claiming their final implementation status.
- **E4:** [deprecations.py](../../src/dkify/deprecations.py), lines 1–6 and 37–40, distinguishes formal notice from introduction and schedules sibling-layout and pack-add removal at 4.0.0. [packs/__init__.py](../../src/dkify/packs/__init__.py), lines 658–680, still resolves installed nested/legacy layouts and rejects ambiguous installations. A schedule is not a delivered user-data migration.
- **E5:** [harnesses.py](../../src/dkify/harnesses.py), lines 1–5 and 21–23, retains the remote target catalog and `Harness` class. Its future vocabulary rename in #443 is not completed by the hygiene batch.
- **E6:** [graph_cli.py](../../src/dkify/graph_cli.py), lines 369–381, now makes adopt's feature optional and calls `_feature`. #464 remains a context-only no-op here pending separate acceptance review.

## Contextual local implementation (not merged or released)

The four context-only issues have local branch implementation and tests; retaining them here is a scope decision, not a claim that no work occurred. This documentation task inspected these source/test locations but did not rerun their product tests. The controller owns full Group 6 gates and publication decisions.

- **#437:** [retirement.py](../../src/dkify/scaffold/retirement.py), lines 157–174, classifies unknown bytes for backup before retirement; [test_retire_distributor_tree.py](../../tests/test_retire_distributor_tree.py), lines 22, 50, 75 and 144, covers unknown data, historical upgrade, check purity/convergence and backup failure. This local retirement approach addresses the preservation problem; it is not evidence of downstream installed-release adoption.
- **#460:** [ledger/store.py](../../src/dkify/ledger/store.py), lines 93–106, imports then projects canonical SQLite records; [pipeline/implement.py](../../src/dkify/pipeline/implement.py), line 1659, uses it. [test_task19_worktree_projection.py](../../tests/test_task19_worktree_projection.py), lines 18–61, checks physical index rows, repeat/conflict updates and failed projection recovery. The [Task 19 report](../../.superpowers/sdd/2026-09-26-hygiene-batch/task-19-report.md), line 25, records 20 focused passes, 92 deselections; this is prior local evidence, not a test run performed by Task 20.
- **#464:** E6 implements the behavior by importing the existing `implement_cli._feature`; the suggested extraction to a new shared module is **not** implemented. [test_task19_worktree_projection.py](../../tests/test_task19_worktree_projection.py), lines 83–124, covers branch/single/explicit selection and ambiguity/absence refusal. The same Task 19 local test report applies.
- **#465:** [config/sparse_migrate.py](../../src/dkify/config/sparse_migrate.py), lines 45–60, implements migration and explicit inheritance handling; [config/refresh.py](../../src/dkify/config/refresh.py), lines 76–87, implements bounded cache fetch publication. [test_sparse_migration.py](../../tests/test_sparse_migration.py), lines 13–48, covers inheritance/comment/tombstone behavior; [test_openrouter_refresh.py](../../tests/test_openrouter_refresh.py), lines 93–112, covers recorded catalogue refresh and project override precedence. These are local implementations/tests, not proof of a merged release or all #465 acceptance in downstream environments.

## Dispositions for every selected issue

For every **NO-OP** row: keep OPEN; title, body and all labels unchanged; add no comment; perform no closure. For every **EDIT** row: only the exact field replacements in the next section are proposed; keep OPEN, preserve all labels, add no comment and perform no closure. No new issues or duplicate merges are proposed.

| Issue | Proposed action | Requirement/evidence and reason |
|---|---|---|
| [#67](https://github.com/data-kinetic/dkify/issues/67) | NO-OP | Retain org listing, switching without another login/profile, key-shape decision and explicit per-project tenant binding. #370 org context is not this complete workflow; #372 mesh enrollment is a different contract. |
| [#183](https://github.com/data-kinetic/dkify/issues/183) | NO-OP | Retain help/status token-type diagnosis without rejecting unknown prefixes, and the separate Carbon policy decision. #370/#372 do not absorb these asks. Preserve the actor-prefix/data-migration caution. |
| [#224](https://github.com/data-kinetic/dkify/issues/224) | NO-OP | Retain --kinds, honest SKIP reasons, unknown-kind exit 2, and stack-neutral CI separation. #225 gitignore-aware enumeration does not satisfy them. |
| [#225](https://github.com/data-kinetic/dkify/issues/225) | NO-OP | Retain gitignore-aware whole-tree enumeration including untracked source, outside-git fallback and ignored/source-file controls. No expansion from #224. |
| [#231](https://github.com/data-kinetic/dkify/issues/231) | NO-OP | Retain stale-versus-absent diagnosis and safe recertification choices; preserve the separate upgrade --adopt investigation. Do not claim #361 commit-time attribution is covered. |
| [#245](https://github.com/data-kinetic/dkify/issues/245) | EDIT | Retain OPEN; exact title/body replacement below records PR #339 partial completion and preserves the remaining project-default workflow. |
| [#246](https://github.com/data-kinetic/dkify/issues/246) | EDIT | Retain OPEN; title-only change below. Existing body remains byte-for-byte unchanged, including all five flow steps and #243/#244 blockers. |
| [#263](https://github.com/data-kinetic/dkify/issues/263) | NO-OP | Retain all five independent asks: graph rewrite churn/per-feature preservation; unambiguous waves and declared [needs:] reasons; critical-path --feature; leftover failed worktrees and merged/failed branches; duplicate blockers and resolved state. No narrowing or transfer. |
| [#272](https://github.com/data-kinetic/dkify/issues/272) | NO-OP | Retain explicit empty_response classification (no content, no tools, stop) and same-model retry. Environment classification in #406 is distinct. |
| [#274](https://github.com/data-kinetic/dkify/issues/274) | NO-OP | Retain all dkd load_warnings as operator-facing check/doctor warnings and the named estimate/direct consumers. #279 fixes one remediation message, not propagation. |
| [#279](https://github.com/data-kinetic/dkify/issues/279) | NO-OP | Retain per-alias ctx/field remediation preserving custom model configuration. No warning-propagation expansion from #274. |
| [#280](https://github.com/data-kinetic/dkify/issues/280) | NO-OP | Retain reviewer supported-parameter filtering AND reviewer usage/cost telemetry. #282 concerns the direct provider token-limit field. |
| [#281](https://github.com/data-kinetic/dkify/issues/281) | NO-OP | Retain aggregate retry sleep tied to task deadline and refusing early retry when Retry-After exceeds remaining time or MAX_DELAY_S. #406 does not absorb this. |
| [#282](https://github.com/data-kinetic/dkify/issues/282) | NO-OP | Retain reasoning-model max_completion_tokens and budget-wrapper handling of either token limit. No reviewer/telemetry expansion from #280. |
| [#283](https://github.com/data-kinetic/dkify/issues/283) | NO-OP | Retain dedicated context_overflow and larger-context-only escalation or clear stop. Also retain both dotenv edge cases (one-character quote and empty key); do not silently discard them into #406. |
| [#296](https://github.com/data-kinetic/dkify/issues/296) | NO-OP | Retain rejected worktrees AND dkd/wt branches, prune-rejected, status/doctor warning and recover help. #333 attempt refs use a different storage and command contract. |
| [#311](https://github.com/data-kinetic/dkify/issues/311) | NO-OP | Retain rebase/fast-forward landing, ledger commit_sha rewrite and conflict output with swarm tick care. #390 tasks.md preservation is independent. |
| [#319](https://github.com/data-kinetic/dkify/issues/319) | NO-OP | Retain docs-model tuning/measurement options and turns/cost comparison. Retiring the Gemini agent CLI does not retire Gemini as a provider or establish completion of this model experiment. |
| [#333](https://github.com/data-kinetic/dkify/issues/333) | NO-OP | Retain attempt-ref count/size/oldest warnings and implement prune --attempts with older-than/landed verification. Keep #296 paired, not merged. |
| [#361](https://github.com/data-kinetic/dkify/issues/361) | NO-OP | Retain commit-time certificate validity and attribution to the task that changed certified artifacts. #231 safe recertification remains separate. |
| [#370](https://github.com/data-kinetic/dkify/issues/370) | NO-OP | Retain browser PKCE, DK-OS scoped machine keys, scope errors, org context and credential-store acceptance. No new token diagnosis or full multi-org promises transferred here. |
| [#372](https://github.com/data-kinetic/dkify/issues/372) | NO-OP | Retain DK-OS /v1 enrollment, header org context, run-sync/content_hash/idempotency, mesh routes, queue/cache and open interface blockers. No auth UX transfer. |
| [#386](https://github.com/data-kinetic/dkify/issues/386) | NO-OP | Retain guidance corrections AND tag-check recognition/hint for broken pnpm syntax. Negative searches cannot demonstrate the diagnostic; require broken-command and valid exec/run behavioral controls before any future closure. |
| [#390](https://github.com/data-kinetic/dkify/issues/390) | NO-OP | Retain on_event warning for non-checkbox tasks.md edits and rename conflict handling. Linear history in #311 does not establish preservation. |
| [#406](https://github.com/data-kinetic/dkify/issues/406) | NO-OP | Retain shared environment-failure classifier adoption in dkd, conservative sources, blocker/stop behavior and existing provider 429 retry. No empty-response/deadline/context scope added. |
| [#421](https://github.com/data-kinetic/dkify/issues/421) | NO-OP | Already type/bug in the refreshed snapshot (also priority/p3 and status/planned). No relabel; retain persistent idempotency-key bug. |
| [#437](https://github.com/data-kinetic/dkify/issues/437) | NO-OP | Context for this batch, outside the original Task 20 operation list. Retain pending separate full acceptance/release evidence review; no closure inferred from local work. |
| [#443](https://github.com/data-kinetic/dkify/issues/443) | EDIT | Retain OPEN; exact expanded body below preserves existing migration/eject/vocabulary scope and adds safe legacy-layout migration with the reviewed 4.0.0 removal boundary. |
| [#460](https://github.com/data-kinetic/dkify/issues/460) | NO-OP | Context for this batch, outside the original operation list. Retain pending separate acceptance review of imported-worktree projection; no completion claim here. |
| [#464](https://github.com/data-kinetic/dkify/issues/464) | NO-OP | Context for this batch, outside the original operation list. Local adopt now calls the feature resolver (E6), but this proposal does not turn source inspection into end-to-end closure acceptance. |
| [#465](https://github.com/data-kinetic/dkify/issues/465) | NO-OP | Context for this batch, outside the original operation list. Retain pending separate full acceptance/release review of sparse defaults and refresh; no closure inferred from local work. |

## Exact proposed mutations

### #245 — title and body replacement

Reason: distinguish delivered branch-safety behavior from the missing project default (E1 and PR #339). All labels unchanged; no comment; no closure.

Exact new title:

```text
specify: honor a project feature_branch default in auto and specify
```

Exact complete replacement body:

```markdown
## Remaining work

PR #339 (https://github.com/data-kinetic/dkify/pull/339, merged 2026-09-24) delivered `create-new-feature.sh --no-branch` and refusal before writing when a requested branch cannot be reached. It explicitly left the project default and auto-pipeline forwarding for this issue.

## Acceptance

- [ ] Add and document a validated project `feature_branch: new | current` setting in `config.yaml`; define the existing new-branch behavior as the default when absent, and diagnose invalid values.
- [ ] `dkify auto run` forwards the resolved setting to feature creation so `current` keeps the checked-out branch without a per-run flag.
- [ ] `/dk-specify` honors the same project default; an explicit branch choice overrides that default, including `--no-branch` to keep the current branch.
- [ ] Test both defaults, absent/invalid configuration, explicit override precedence and auto forwarding. Preserve PR #339's no-write-on-unreachable-branch behavior, current-branch JSON output and non-git behavior.
- [ ] Deliver the template/help changes through the normal scaffold/upgrade path and document the setting and precedence.

This is the remaining scope of #245, not a claim that PR #339 delivered the config default. The original request was to create a spec on an existing working branch without silently writing on the wrong branch.
```

### #246 — title replacement only

Reason: name the existing front-end flow without committing to a second pipeline or a flag spelling. All labels unchanged; no comment; no closure. **No body edit**: retain its exact saved body, including rough-plan path/typed intake; dated saved brief; one-at-a-time user clarification and #243; phase/output/resume/user-decision handoff; phase-aware plan/tasks/graph/analyze loop with artifact commits, at most two HIGH-finding reruns, completion stop and #244 resume/adopt blocker. Preserve the watchdog distinction, loop-target decision and reference evidence. Neither `--interactive` nor `/dk-start` is decided by this retitle.

Exact new title:

```text
interactive auto intake: rough plan to an analyzed task graph
```

### #443 — body replacement only

Reason: add explicit legacy-layout migration/preservation and align timing with E4 while leaving existing scope visible. Title and all labels unchanged; no comment; no closure. The external proposal linked in the existing body was not independently fetched; its existing approval statement is preserved as issue content, not newly verified here.

Exact complete replacement body:

```markdown
From: dk-data

**dkify:** `dkify v2.5.1` (dk-data manifest `2.5.1`); target dkify 3.x after the 3.0.0 tag.
**Spec:** the proposal "Plugins for integrations, App Harnesses for apps" v3 (https://claude.ai/artifact/LD769uS834Kkxq6UZzWumE); the full markdown is attached to the epic. **Approved by Nick, 2026-09-25**: all seven decisions in §7.

**Phase 3.5+ (proposal §5).**

**Acceptance:**
- [ ] `dkify pack eject <slug>` copies a pack into `harness/<slug>/` as a starting point
- [ ] Domain packs (cf, cap, gtm, pitch, ops, kw, ci) move to app harnesses in the repos they serve
- [ ] Rename `src/dkify/harnesses.py` → `agent_clis.py` (and `Harness` class); the vocabulary contract states which other "harness" uses are retired (pack copy, 013 "domain harness"; Carbon's `/harness/runs` wire path stays)
- [ ] `pack add` removed in 4.0

**Priority:** P3. **Blocks dk-data:** no.

## Legacy layout migration and removal schedule

- [ ] Detect existing `.dk-<slug>/` sibling installations as well as `.dk/packs/<slug>/`. Provide a documented migration/eject path to the selected destination before removing legacy-layout support.
- [ ] Preserve user-owned pack data and local edits during migration/eject. Report each move or backup; detect destination collisions and stop or preserve both copies rather than silently overwrite. Remove only known pristine generated bytes, with edited retired files backed up and reported.
- [ ] Exercise both layouts and edited/user-owned data in upgrade tests, including the 3.0.0rc1, 2.6.0 and 2.5.1 scaffold fixtures. `upgrade --check` must name pending changes without writes; real upgrade followed by check must be clean; YAML comments/layout must survive.
- [ ] Keep compatibility during the 3.x migration window. Remove sibling `.dk-<slug>/` compatibility and `pack add` at 4.0.0, matching `src/dkify/deprecations.py`. The register's `since: 3.0.0rc1` dates the formal deprecation notice, not the original introduction of either behavior. The existing 3.5+ phase remains migration work, not an earlier removal deadline.

The vocabulary-rename checkbox above remains future work. The hygiene batch retains `src/dkify/harnesses.py` to preserve remote `auth mcp` target, credential and print contracts; shared rendering does not establish equivalent module replacement. Any later rename must preserve those contracts. Carbon's `/harness/runs` wire path remains unchanged.
```

## Application order and approval boundary

1. Obtain separate authorization for these exact three issue edits after controller review. This document itself performs none.
2. Read each issue again and compare state/title/body/labels/updatedAt with the saved snapshot. If it changed, reconcile the concrete proposal before applying; never overwrite intervening work from this snapshot.
3. Apply #245 title/body together, #246 title only, then #443 body only. Read back each changed field and verify all untouched fields/labels and OPEN state.
4. Report actual applied edits separately from this proposal. No comments, labels, closures, merges or new issues are part of the approved candidate operation set.

There are **no duplicate closures**, hence no survivor-body transfer operations. All eleven originally proposed merge sources (272, 281, 283, 280, 274, 296, 361, 390, 224, 183, 67) retain their own requirements. If a later proposal merges them, it must first specify and apply an expanded survivor body carrying every acceptance item, verify that transfer, and only then propose a source closure with exact rationale/comment. That future sequence is not authorized here.

## Counts and limits

- Selected issue IDs: **31 unique**. Proposed edited issues: **3 unique** (#245, #246, #443). Explicit unchanged issues: **28**.
- Field replacements: **2 titles + 2 bodies = 4** across those three issue edits. Label changes: **0**. Comments: **0**. New issues: **0**. Closures: **0 unique IDs** (empty set).
- Pending-approval backlog reduction from this proposal: **0**. No reduction has been achieved by this documentation task. The original theoretical list was **11 merge-source IDs + 3 direct closures = 14**, not 12 + 3 or 15. Keeping #245/#319/#386 open and #421 unchanged does not count toward closure.
- The metadata snapshot is not a full live backlog audit or a completion audit of all 31 issues. Local source observations do not establish deployed releases, downstream consumer success, Carbon policy decisions or complete behavior for retained issues. This proposal deliberately retains separate asks where consolidation would obscure acceptance.
