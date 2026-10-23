# Implementation plan: Public readiness

**Feature**: `823-public-readiness` · **Spec**: `spec.md` · **Date**: 2026-10-22
**Source**: intent 017 v1.2.0, preserved intact. T006 records actual continuation authority for scoped preparation; separate operator and missing-fact gates remain held. T007 locks the source scope below without mutating it.

## Summary

Preserve and inventory first, obtain concrete owner scope decisions, then prepare the tree, bounded distributions and public onboarding in reviewable changes. Review every proposed exposed history/hosted surface before selective retirement and CI/security preparation. Public conversion is a separately approved operator transaction after final-head and post-merge proofs. Reuse the licensed policy, existing installer stamps, Hatch, emit/proc conventions and tests; no product command, runtime dependency or budget change is needed.

## Technical context

| Area | Choice / constraint |
|---|---|
| Baseline | main `aa39fae4c051017505a9b9125507b39ca721a2bb`; source facts in `.dk/ground/public-readiness.md` |
| Language | Existing Python >=3.12, stdlib maintainer code; existing lazy PyYAML only for supported YAML |
| Build | Existing Hatchling >=1.27.0, current hash-checked image constraints, Git/uv installer |
| Storage | Private external audit/backup directory; public-safe JSON/Markdown summaries in feature verification |
| Testing | Existing pytest unit/acceptance gates, serial timing, container reproducibility/smoke checks |
| Dedicated audit | Proposed pinned Gitleaks v8.30.1 plus manual content/rights review; acquire only after owner approval |
| Targets | Public source on GitHub; supported macOS/Linux source installs; existing optional two-platform image |
| Limits | Existing startup/hook/core/dependency limits and no-wheel/no-GitHub-Release publication policy |
| Current PR | #806 remains held/conflicting; do not merge, retire or waive its held proof obligation; current Stage6 authority permits private within-repo audit, while external private-example references remain outside scope |

## Principles check

1. **Plan before code**: exact task ownership, scope-lock before cleanup and proposed PR-sized stages below.
2. **Verify before done**: controls/violations for backup, redaction, scope drift and payloads; full final-head and post-merge proofs. Unknown coverage stays visible.
3. **Portable/agent-native core**: maintainer-only audit tooling; no nested agents, new runtime CLI or private prerequisite.
4. **Predictable writes**: private destination validation, atomic writes, identity checks and preservation of user-owned files. Tests never touch real ~/.dk.
5. **Consumer contracts**: preserve CLI/NDJSON/schema behavior, old image refs, published tags/pins and valid licenses; reproduce install/build identity.
6. **Optional integrations**: container/Context Mode/hosted services remain scoped and optional; no consumer constitution/policy rewrite.

No principle tags are active. Existing configured gates and attribution remain; no gate/tag is loosened. Owner-controlled security/legal settings are decisions, not inferred configuration defaults.

## Project structure and ownership

Implementation paths (not created by dk-auto):

```text
scripts/public_readiness.py                     maintainer inventory/backup/report verifier; no destructive API
tests/unit/test_public_readiness.py              private evidence, restoration, drift/redaction controls
tests/acceptance/test_distribution_payload.py    bounded direct/sdist-rebuilt install proofs
tests/acceptance/test_public_install.py          no-gh/credential source onboarding + user-file controls
tests/unit/test_public_workflows.py             workflow routing/privilege controls; not a live isolation claim
tests/unit/test_community_files.py               approved contacts/ownership/templates, no placeholders
pyproject.toml                                  explicit sdist/wheel payloads + existing stamp inclusion
.gitignore                                     narrow legacy database recurrence rule
.dk/dkify.sqlite                                privately preserved before approved tracked removal
docs/agent-onboarding.md, docs/development.md    concise public maintainer guidance
docs/planning-drafts.md                         accurate retained/private draft dispositions
README.md, GETTING_STARTED.md, UPGRADING.md      truthful restricted/public source onboarding
CONTRIBUTING.md, SECURITY.md, AGENTS.md           approved human contribution and security policy
.dk/memory/attribution.md                       only owner-approved human/automation clarification
.github/CODEOWNERS, ISSUE_TEMPLATE/, PULL_REQUEST_TEMPLATE.md
image/ -> containers/dkify/                     owner-gated coherent optional-container move
scripts/release_image.py, scripts/bump_version.py
.github/workflows/{image,release-image,ci,tag-version}.yml
.github/workflows/runner-heartbeat.yml, .github/runners/  individually approved private ops disposition
tests/unit/test_{image_definition,release_image_script,release_image_publish,licensing}.py
.gitleaks.toml                                  approved pinned scanner/rules + narrow synthetic exceptions
LICENSING.md, THIRD_PARTY_NOTICES.md, REUSE.toml, docs/licensing-review.md
.dk/specs/823-public-readiness/verification/     public-safe digests/counts/decisions/proofs
```

T007 has replaced the provisional source directory declarations with exact file ownership in tasks.md and verification/scope-lock.json. All `.dk/intents/`, `.dk/specs/` and `.dk/memory/` remain retained, including active feature823 and held806; T014 owns only its already-declared attribution file, conditional on actual policy authority. New consumers require a scoped replan. Historical pinned paths in numbered intents and decisions remain historical evidence.

## Design

### Maintainer helper and evidence boundaries

The helper accepts explicit project/private-directory inputs and supports inventory, backup, restore-proof, structural verification and approved scanner-report normalization. It never deletes branches/files, changes settings/visibility, rotates credentials, installs tools or publishes artifacts. Use `proc.run` for child lifecycle and hook-capable Git calls; use `emit.configure/event/result` with public-safe fields only. Reports/backups use temp-then-replace; failures return explicit nonzero status and preserve private diagnostics without echoing raw stderr/content.

Private directories must be caller-owned and restrictive, outside all publication worktrees, not symlink redirections or paths already tracked by any involved repo. Freeze local/remote refs, detached heads, stashes/reflogs, published/consumer objects and staged/unstaged/dirty work. Inventory ignored candidates before deciding which necessary work to preserve; do not archive external symlink targets, DK-OS connection state, unrelated projects or machine-wide dkify state by traversal. Git bundles alone do not prove all reflog/detached/dirty work survives. Capture necessary object closure and worktree state, verify before/after identities, then restore a representative sample in isolated repositories. Drift/missing objects/mode differences/unsafe links keep preservation incomplete.

See `data-model.md` and `contracts/readiness-evidence.md`. Public reports carry scope digests/counts and opaque IDs; full paths, source bytes, raw matches, restricted names and operator details stay private. A tool verifies structural scope binding, not the authenticity of an owner instruction or legal clearance. Reviewers confirm actual authority separately.

### Scope decisions and cleanup

T005 prepares a concrete packet: complete private manifest and public summary; rights matrix; exact supported distribution payload; contact/maintainer/attribution options; retained-container move; internal runner/heartbeat/archive disposition; pinned scanner acquisition proposal. Already approved Apache/MIT-0/holder/dkav3 answers are reused. T006 now records the actual continuation instruction against the packet, with explicit missing-fact and operator exclusions. No guessed email/team, automatic rights waiver or inferred monitoring commitment.

T007 binds the exact paths and identities below and stops affected work on source/approval drift. Database removal follows restore/integrity proof and caller review. Prose cleanup archives originals privately, extracts durable guidance and updates live links. Preserve current contracts/tests, required shared templates, active/held plans and all published pins. Internal runner definitions/heartbeat retire only under their approved monitoring disposition; no host/other-repo edits are performed here.


### T007 exact scope and preservation lock — 2026-10-22

The execution lock is [verification/scope-lock.json](verification/scope-lock.json), bound to T006's packet SHA-256 `e879aff4c61ed81948391a573484a9b4b13cf4991d3040a8d046181241df345b`. Typed packet inventory validation and per-item disposition equality pass. All46 existing affected files match the original packet's bytes, kind, size and modes; the14 planned new source/test outputs are absent. All20 removal/relocation candidates match. The current main checkout and task lane agree on these affected identities. This is candidate-specific reconciliation, not a new global snapshot or clearance.

Fresh private preservation captures all46 existing affected files, verifies byte readback and records original modes under an owned external0700 parent with atomic0600 files and no symlink ancestors. The public lock binds its private receipt digest without exposing its route. Task-specific restoration, SQLite integrity and operational proof remain mandatory. The two unexplained packet entry changes do not intersect affected paths; retain them and all unrelated work without asserting their contents, current state or rights are cleared. Foundation/evidence commits, squash, continuation and lane changes do not automatically renew inventory or hosted/content coverage. T021/T029 still refresh their wider scopes.

| Task | Exact source scope and required evidence |
|---|---|
| T008 | Only `.dk/dkify.sqlite` is a database removal candidate. `.gitignore`, `tests/unit/test_public_readiness.py` and `verification/cleanup.json` are its consumers/proof outputs. Restore the saved database and prove SQLite integrity/current caller absence before removal. The only known historical caller is the archive migration script; keep current `.dk/manifest.json` behavior and optional Context Mode SQLite dependency. |
| T009 | Four original root drafts: `constitution.md`, `dkos-intent-sync.md`, `intent.md`, `strategic-proposition.md`; maintained consumers: `docs/agent-onboarding.md`, `docs/development.md`, `docs/planning-drafts.md`, `README.md`, `GETTING_STARTED.md`, `tests/acceptance/test_memory_hygiene.py`. Preserve exact originals privately, take durable guidance from maintained principles/docs/tests, and correct current claims that archived drafts are still preserved in-tree. No memory/intents/specs purge or held private-example reading. |
| T010 | Five exact pairs from `image/` to `containers/dkify/`: `Dockerfile`, `Dockerfile.dockerignore`, `README.md`, `build-constraints.txt`, `builder.toml`. The row declares every old/new path plus release/version helpers, both image workflows, README/UPGRADING/AGENTS/development docs, capabilities and image/release/licensing tests. `capabilities.toml` and `tests/unit/test_image_workflows.py` are live consumers. Resolve every input from the target commit's old/new layout; refuse missing/malformed inputs; prove supported older refs and current two-platform builds without push. Never execute the version bump or rewrite old refs. |
| T011 | Exact runner files: `.github/runners/Dockerfile`, `.github/runners/README.md`, `.github/runners/dk-runner-net.sh`, `.github/runners/dk-runner-update.service`, `.github/runners/dk-runner-update.sh`, `.github/runners/dk-runner-update.timer`, `.github/runners/dk-runner.sh`, `.github/runners/dk-runner@.service`, `.github/runners/install.sh`; plus `.github/workflows/runner-heartbeat.yml`. Four shell scripts are tracked100755; other candidates100644. CI/tag-version consume the shared CI_RUNNER variable, not the heartbeat name. Scheduled/manual systemd maintenance and monitoring require actual operational dependency/disposition evidence. T011-B001 blocks archival: keep source/heartbeat until resolved. No host/service/credential/other-repository/settings changes. |
| T012–013 | Existing exact distribution/install scopes retained, now ordered after T010 and shared T009 documentation. Both valid canonical stamp shapes remain supported, licenses/runtime fixtures stay complete, and real source onboarding remains truthful about restricted access. No artifact publication. |
| T014 | Existing exact community scope retained, after T010's shared AGENTS edit. T014-B001 remains blocked: authenticated repository-admin access does not establish ownership availability, and the company's general contact page does not promise monitored private security reporting. No invented mailbox, owner scope, human-contribution authority or availability. |

All mutations recheck the exact path/type/bytes/size/filesystem mode and Git index identity. New paths must still be absent. Drift stops the affected mutation for reconciliation, preservation and replan; changed decision scope needs actual authority. Shared consumer changes from an earlier declared task must be rebound to that task's verified commit before a later edit; the initial lock is not blanket approval for different content. Retain every runtime asset, useful test, neutral consumer seed, active/held plan, ref/worktree and published pin outside these exact actions.

T009 precedes T010; T010 precedes T012/T013 and held T011/T014; T008 precedes T011's shared cleanup receipt. Graph conflicts additionally serialize shared docs/tests, including T011/T012 development docs. T011/T014 and dependent T015 move to Phase4 beside clearance work so their real blockers do not prevent independent T012/T013/T016–019. T015 retains every T008–T014 dependency and cannot claim integrated source/community completion until all are satisfied. Lead-owned stage metadata must reschedule T011/T014/T015 to Stage7 with T020 after merge: Stage3 remains T007–010, Stage4 T012, Stage5 T013, Stage6 T016–019. This task does not alter undeclared stage or analysis artifacts.

T007 reran graph check/waves/path: zero diagnostics; independent work reaches T018 while genuine holds block T015 and later phases. Jev is not configured, so the manual analysis covers every FR-001–021, SC-001–012 and US1–9 against the traceability table, original scenarios and task rows. No requirement or proof is removed. Missing contacts, monitoring, rights/hosted clearance and separate operator decisions remain explicit blockers, not completed checks. The scope lock records the coverage mapping, findings and command results; the lead updates analysis/build/stage artifacts after merge. Full task verification still uses the unchanged integration gate, budget14, pytestworkers6 and600s timeout; resource alignment does not relax assertions.

### Container path proposal

T006 authorizes preparing the coherent container move; move the five exact image inputs to `containers/dkify/` together after T007 identity and preservation checks. Resolve Dockerfile/ignore/builder/constraints from the target commit's layout; choose legacy `image/` for older supported refs, fail on malformed/missing required input, and do not rewrite old refs. Update both workflows, release helper, version-helper reference, docs and declared tests. Prove current two-platform builds and supported old-ref reproduction without registry push. Owner choice to retain in place or retire triggers T007 replan before execution, not a silent skip.

### Distribution selection and build identity

Use existing Hatch target selection. Proposed source payload: `src/dkify/`, pyproject.toml, uv.lock, README.md and all seven declared licensing payloads. Keep the wheel package selection and license closure; explicitly retain `_build.json` as an artifact in both targets when canonical input supplies it. Exclude internal state, `.dk/`, runner definitions, local agent outputs, Context Mode packages and private maintainer material. Retain runtime contracts and all tag self-test assets, including intentional fixture dotfiles. Synthetic poison files prove exclusion without copying real restricted data into tests.

The canonical installer/image builder already stamps immutable source. Preserve its full validated stamp through source rebuild rather than adding a build hook or startup Git lookup. Both existing valid canonical stamp shapes (sha/ref and sha/ref/repository) must survive with the source version and full SHA unchanged; repository remains optional when the producer omits it. Unstamped input stays honest. Packaging tests install in isolated homes/tool/bin/cache paths and prove init/setup/sync and user memory/override preservation. No artifact is published by these checks.

### Public guidance and incoming rights

Document source installation with Git/uv and optional agents; gh/auth is conditional while access is restricted, not a public prerequisite. Keep beta/support and legacy-upgrade limits truthful; do not promise public images or expanded activation support. Community files use actual owner-approved contacts/handles and a monitored private security route. Outside human authorship/provenance is not replaced by the automation identity silently; owner-approved wording reconciles existing attribution with CONTRIBUTING. Existing licensing texts and grants remain intact.

### History/hosted clearance and retirement

After approved scanner acquisition, pin binary/checksum/config identity and scan an isolated mirror of all proposed exposed refs/PR objects. Normalize only allowlisted metadata; stdout and committed reports never receive raw findings. Review all history/private prose/rights plus downloaded hosted logs/artifacts/attachments, with explicit archive/decoding/size and unavailable-surface records. Seeded credential/ref/hosted fixtures prove coverage and redaction. Narrow synthetic allowlists never suppress real unexplained matches. T020 requires actual owner disposition/clearance; unknown exposed content blocks conversion.

If history cannot be made suitable, stop with the private-original/curated-public-export versus explicit consumer-pin migration options. No history rewrite, new repo or pin replacement is executed under this plan. After the history decision, refresh retirement candidates and require T022's exact approval. T023 performs only selected approved operations through existing Git tools, rechecking refs/worktrees and remote expected tips, preserving dirty/active work. No blanket prune, forced dirty-worktree removal, `git clean -fd`, `push --mirror` or release/tag retirement.

### CI/security and final exposure

Prepare a concrete settings/workflow diff in T024, obtain T025 authority, then route public preparation CI to GitHub-hosted runners, minimize token/checkout privileges and preserve trusted publication event restrictions. Keep existing runner groups' public denial unless a separately justified owner policy says otherwise; also inspect repository/enterprise access. Workflow static tests cannot prove live isolation. T027 records effective settings and branch-blocking proof; any public-only proof not yet available requires an approved restricted-Actions cutover procedure. Do not expose source to test an unverified boundary.

T028 proves the final preparation head. After preparation PRs merge, T029 verifies post-merge CI/full integration and refreshes ref/hosted inventory, backups and delta clearance for every later change. T030 freezes the exact final exposure packet. **T031 combines final owner authorization and operator cutover/smokes**: keep all in-scope refs frozen between the actual go-ahead and visibility action; no task tick/evidence commit in that interval. Record public-safe task evidence only afterward. The approval must cover any controlled fork/PR smoke and its harmless test content. Failure follows an approved containment procedure; making source private again is not claimed to undo earlier exposure. T032 records acceptance and package visibility staying separate; no GHCR change/release is necessary for public source.

### Error handling

Missing identity, inaccessible required surface, invalid backup, unapproved scope, stale proof or failed check yields an explicit blocker. Preserve originals/diagnostics; never downgrade the gate or mark a held task complete to advance. Ordinary temporary failures may retry only within the same unchanged scope. A changed owner choice updates plan/tasks and reruns graph/analyze first. Existing exit-code conventions apply; no new core output contract.

## Testing strategy and traceability

| Requirements / criteria | Planned proof | Tasks |
|---|---|---|
| FR-001–003, FR-005; SC-001–003 | Inventory completeness; private-path refusal; staged/dirty/ref/mode/symlink restoration; drift controls | T001–004, T007 |
| FR-004, FR-012, FR-021; SC-003, SC-012 | Concrete rights/contacts/container/tool packet; real approval; preserved grants and human policy | T005–006, T014, T019–020 |
| FR-006–007; SC-004 | Exact approved tree delta, no legacy DB, live references, neutral retained source and old/new image layouts | T007–011, T015 |
| FR-008–010; SC-004–005 | Poison-content exclusion, complete runtime/license payload, stamped direct/source-rebuilt installs, user-file preservation | T012–013, T015 |
| FR-011–012; SC-006 | No-gh/credential fixture, actual approved community contacts/templates, later real anonymous smoke | T013–015, T031 |
| FR-013–014; SC-007 | Dedicated pinned scan plus manual history/hosted/rights review; unavailable/seeded leak controls | T016–020, T029–030 |
| FR-003, FR-015; SC-003, SC-008 | Exact retirement review, held/published-ref protection, dirty/tip-change refusal, private recovery evidence | T021–023 |
| FR-016–018; SC-009–010 | Static controls plus actual effective access/required-check proof; final-head and post-merge full tests/image/timing/platforms | T024–029, T031 |
| FR-019–021; SC-011–012 | Final frozen-scope authorization, no commit before action, real anonymous/fork proof, separate package/release decision | T030–032 |

Implementation uses the configured full non-timing gate (`uv run pytest -n auto -m "not timing" -x --verbosity=-1`, 600s), serial timing checks, targeted unit/acceptance controls and required image CI. No tests now claim live clearance/settings proof. Planning validation is graph/coverage/grounding/analysis plus own-tree memory hygiene and whitespace checks; no production behavior changes in the initial planning commit.

Build review added T033 before real inventory/recovery proof: validate required fields/types/invariants in both inventory inputs, strict selected item arrays, the whole selected-link graph and independently recomputed typed backup coverage counts. Its malformed, rehashed-count and chained-link controls extend FR-002/003/005 and SC-002/003/007. T003 then T004 run serially because T003 observes every registered worktree/shared ref; another evidence worker's writes or commits would change that snapshot. T005 reconciles later evidence deltas into the actual decision packet.

## Rollout and proposed stages

| Stage | Tasks | Entry / exit |
|---|---|---|
| 1 Preservation | T001–004 | No destructive authority needed; exit with complete private inventory + restored backup proof |
| 2 Publication scope | T005–006 | Concrete packet and recorded T006 preparation authority; exclusions remain |
| 3 Source/distribution/onboarding | T007–015 | Approved exact scope; exit with clean tree, bounded builds, accurate guidance and local smokes |
| 4 History and hosted review | T016–020 | Approved scanner/input scope; exit with actual reviewed clearance or remain blocked |
| 5 Selective retirement | T021–023 | Backup/history decisions; exact owner-approved clean candidates only |
| 6 Isolation and integration | T024–028 | Owner settings authority; exit with verified boundaries and final-head checks |
| 7 Post-merge and cutover | T029–032 | Post-merge/delta clearance, frozen final packet and separate operator go-ahead; real smokes/acceptance |

The table retains the original seven workstream proposals; authoritative execution is now the15-stage grouping in stage-status.md and build-plan.md. The initial planning run did not implement, push, open a PR, change settings, delete/archive source or publish; current build progress is recorded separately. Reversible preparation PRs and irreversible operator actions have distinct authority. Keep previous private backups; reversal of a file move is not reversal of disclosure.

## Decisions

| Decision | Why / alternative rejected |
|---|---|
| Main baseline, #806 preserved | Current conflicts and explicit held proof rule out a conditional merge; no cherry-picking its guidance |
| Maintainer-only stdlib helper | Existing reaper is Docker-specific; no new runtime surface or dependency |
| External private evidence + public summaries | A public archive/backup would preserve the exposure |
| Existing stamps + target artifact selection | Direct/source-rebuilt identity can be fixed without a new build hook |
| Owner-gated coherent image move with legacy layout | Retains support without changing old refs; no assumption to retire it |
| Held owner tasks, final action combined | Prevents inferred permission and avoids an approval-invalidating task commit before conversion |

Record the proposal in D-20261022-public-readiness-plan; it is not an owner ruling or publication permission.

## Risks

- Historical/hosted material may prevent current-repo conversion; a different publication/history strategy requires a separate owner decision.
- Dirty worktrees and held #806 remain active; inventory and recheck rather than retire by age/ancestry alone.
- Repo/organization/enterprise permissions and public-only controls can be unavailable; unknown is not protection or clearance.
- Owner contacts, outside-human policy, scanner acquisition and container/heartbeat scope are future gates; no placeholder ships.
- Exact T007 candidate/consumer identities must be rechecked before action; new consumers or changed candidates stop affected work. Unrelated or unexplained changes remain protected and need separate reconciliation, never inferred clearance.
- Build/package changes affect actual upgrade fixtures and licensing payloads; include those consumers in proof.
- A final approval can stale immediately on ref/hosted drift; freeze/recheck and do not commit between authorization and action.

### Build payload replan — T034 before T012 (2026-10-22)

Real Hatchling1.32.4 sdists force-include independently located root/ancestor .gitignore and .hgignore after selection. Global/target ignore-vcs, explicit exclusions and a Git boundary did not prevent synthetic root Git and ancestor Hg poison inclusion. The prior selection-only/no-hook design cannot meet FR-008; no payload exception, poison assertion or gate is waived. T012 work is preserved, not committed or completed.

T034 owns new hatch_build.py, pyproject.toml and the distribution acceptance test. Use the existing Hatch supported custom hook only for sdist to remove forced root Git/Hg ignore destinations, preserving other build data and intentional nested runtime dotfiles. Include the hook source as one additional required build-metadata payload beside the previously proposed source payload; exclude it from wheel. It must survive no-.git/no-.hg source rebuilds. No new build/runtime dependency, startup import, product CLI/schema, version or rights change. Observe AGENTS lazy third-party import convention through a supported hook factory if available. No source content is cleared or published by this technical replan.

Prove actual backend builds with synthetic root and ancestor Git/Hg poisons, with/without VCS boundaries and extracted-source rebuild under a poisoned parent; verify absence by names/bytes and preserve nested runtime fixture dotfiles. Demonstrate baseline rejection controls and exact retained hook behavior; no mocked claim of backend proof. T012 then completes exact supported payload, both canonical stamp shapes, missing/malformed honesty, licensing/runtime closure and real isolated installed-CLI preservation controls. T012 depends on T034; T013 and every downstream source/clearance/exposure gate remain unchanged. Required source payload now additionally includes hatch_build.py as build metadata, not runtime code.

### T035 fixture host-metadata repair — 2026-10-23

The first Stage4 exit failed because source_copy enumerated ignored host metadata as expected runtime members while the backend excluded it. Define the maintained package fixture independently of environmental host files; retain changed working bytes, generated stamp and required nested .dk/.gitignore controls. A synthetic metadata poison must prove exclusion without broadly excluding runtime dotfiles or mirroring wheel output to generate expectations. T035 changes tests only; exact product/runtime/license/identity and unchanged full integration gates still decide done.

### Independent proposal and rights-evidence scheduling — 2026-10-23

T036 records technical rights/notice/use evidence and precise missing-fact blockers; it cannot satisfy T019 actual permission or final-component/source proof. T019 moves to the blocked Stage7 and retains all original obligations and T020 dependency. T024 only writes a workflow/effective-settings proposal, with no needs on retirement or rights; move it to Phase4/Stage6 so independent read-only preparation proceeds. T025 still requires authentic authority against current exact policy identities; future drift needs an explicit refresh task. T021 still follows actual history/rights strategy, and no remote policy, retirement, exposure or publication occurs. All21FR/12SC/9story requirements and closed1–3 blocks remain.

## Stage6 informed continuation authority (2026-10-23)

The explicit user continuation recorded in verification/stage6-authority.json supersedes the earlier plan-only within-repo body-read exclusion for Stage6 audit. Historical T009 restrictions and prior before-read receipts retain their original attribution. Freeze explicit repository ref/object and hosted-input manifests, then perform actual private pattern/entropy and context/provenance review using existing bounded controls. Preserve held work and never follow external private-example references. Record unavailable/unsupported inputs and unresolved findings as downstream exposure/rights blockers; these are not a requirement that Stage6 falsely declare everything clean. Stage7 and all later factual, policy, retirement, merge and public-exposure boundaries remain unchanged.
