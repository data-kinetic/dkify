# Implementation plan: Public readiness

**Feature**: `823-public-readiness` · **Spec**: `spec.md` · **Date**: 2026-10-22
**Source**: intent 017 v1.2.0, preserved intact by this planning run. Proposed implementation only; no owner execution gate is approved here.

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
| Current PR | #806 remains held/conflicting; do not merge, retire, waive T017 or read its private example |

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

Current `.dk/intents/`, `.dk/specs/` and `.dk/memory/` may contain both useful and restricted prose. Directory declarations are conservative planning bounds only: **T007 replaces them with the exact approved file list before any cleanup task begins**, reruns graph/analyze, and preserves active feature 823 and held work. New discovered consumers are added through that replan, not silently edited. Old documents with pinned historical paths are distinct from live links.

## Design

### Maintainer helper and evidence boundaries

The helper accepts explicit project/private-directory inputs and supports inventory, backup, restore-proof, structural verification and approved scanner-report normalization. It never deletes branches/files, changes settings/visibility, rotates credentials, installs tools or publishes artifacts. Use `proc.run` for child lifecycle and hook-capable Git calls; use `emit.configure/event/result` with public-safe fields only. Reports/backups use temp-then-replace; failures return explicit nonzero status and preserve private diagnostics without echoing raw stderr/content.

Private directories must be caller-owned and restrictive, outside all publication worktrees, not symlink redirections or paths already tracked by any involved repo. Freeze local/remote refs, detached heads, stashes/reflogs, published/consumer objects and staged/unstaged/dirty work. Inventory ignored candidates before deciding which necessary work to preserve; do not archive external symlink targets, DK-OS connection state, unrelated projects or machine-wide dkify state by traversal. Git bundles alone do not prove all reflog/detached/dirty work survives. Capture necessary object closure and worktree state, verify before/after identities, then restore a representative sample in isolated repositories. Drift/missing objects/mode differences/unsafe links keep preservation incomplete.

See `data-model.md` and `contracts/readiness-evidence.md`. Public reports carry scope digests/counts and opaque IDs; full paths, source bytes, raw matches, restricted names and operator details stay private. A tool verifies structural scope binding, not the authenticity of an owner instruction or legal clearance. Reviewers confirm actual authority separately.

### Scope decisions and cleanup

T005 prepares a concrete packet: complete private manifest and public summary; rights matrix; exact supported distribution payload; contact/maintainer/attribution options; retained-container move; internal runner/heartbeat/archive disposition; pinned scanner acquisition proposal. Already approved Apache/MIT-0/holder/dkav3 answers are reused. T006 is held for the owner's actual scoped decision. No guessed email/team, automatic rights waiver or scanner install.

After T006, T007 expands exact task paths/deltas and stops on source/approval drift. Database removal follows restore/integrity proof and caller review. Prose cleanup archives originals privately, extracts durable guidance and updates live links. Preserve current contracts/tests, required shared templates, active/held plans and all published pins. Internal runner definitions/heartbeat retire only under their approved monitoring disposition; no host/other-repo edits are performed here.

### Container path proposal

On owner approval, move all image inputs to `containers/dkify/` together. Resolve Dockerfile/ignore/builder/constraints from the target commit's layout; choose legacy `image/` for older supported refs, fail on malformed/missing required input, and do not rewrite old refs. Update both workflows, release helper, version-helper reference, docs and declared tests. Prove current two-platform builds and supported old-ref reproduction without registry push. Owner choice to retain in place or retire triggers T007 replan before execution, not a silent skip.

### Distribution selection and build identity

Use existing Hatch target selection. Proposed source payload: `src/dkify/`, pyproject.toml, uv.lock, README.md and all seven declared licensing payloads. Keep the wheel package selection and license closure; explicitly retain `_build.json` as an artifact in both targets when canonical input supplies it. Exclude internal state, `.dk/`, runner definitions, local agent outputs, Context Mode packages and private maintainer material. Retain runtime contracts and all tag self-test assets, including intentional fixture dotfiles. Synthetic poison files prove exclusion without copying real restricted data into tests.

The canonical installer/image builder already stamps immutable source. Preserve its full validated stamp through source rebuild rather than adding a build hook or startup Git lookup. Valid stamped controls must preserve version/SHA/ref/repository; unstamped input stays honest. Packaging tests install in isolated homes/tool/bin/cache paths and prove init/setup/sync and user memory/override preservation. No artifact is published by these checks.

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
| 2 Publication scope | T005–006 | Concrete packet then actual owner decision; T006 is held |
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
- Broad provisional cleanup bounds must become exact at T007; stop/replan if the manifest or #806 changes.
- Build/package changes affect actual upgrade fixtures and licensing payloads; include those consumers in proof.
- A final approval can stale immediately on ref/hosted drift; freeze/recheck and do not commit between authorization and action.
