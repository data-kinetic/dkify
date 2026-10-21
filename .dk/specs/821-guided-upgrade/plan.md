# Implementation plan: Guided upgrade and repository alignment

**Feature**: `821-guided-upgrade` · **Spec**: [spec.md](spec.md) · **Date**: 2026-10-21
**Status**: Design/build, local stage closure and an 18,350-line core cap approved by Nick on 2026-10-21. No real-machine upgrade is authorized.

## Summary

Create `dkify upgrade` as a reviewable workflow over the existing installer, registry, configuration, sync and doctor capabilities. Resolve a trusted upstream target to an immutable commit, preview shared-machine and selected-project changes, then apply only approved, ownership-proven migrations with durable recovery evidence. An optional terminal UI uses the same plan engine as automation. Two agent skills handle judgment: `$dk-upgrade` for alignment decisions and `$dk-memory-audit` for recommendations about policy and memory.

**Execution boundary**: Stage 1 measured the fully occupied 15,350 baseline. Nick subsequently authorized 17,350 (+2,000 maximum), recorded at T004. T022 subsequently records the approved additional 1,000, raising the cap to 18,350. Use that exact headroom; preserve startup/dependency limits and keep installation experiments isolated from Nick's installed CLI and registry.

## Technical context

| Area | Proposed choice |
|---|---|
| Language / version | Existing Python ≥3.12 code; installer runtime remains the supported 3.14 path |
| Dependencies | Stdlib only for new functionality; lazy curses with line-prompt fallback; existing uv and Git installation tools |
| Storage | Private machine plan/journal/backups; existing project ownership records; additive build/share receipts |
| Testing | Unit and isolated black-box pytest fixtures, fake upstream/installer; dedicated real temporary uv-install/recovery spike |
| Target platform | Existing supported installation platforms; enhanced terminal UI on capable POSIX terminals, line/NDJSON fallback elsewhere |
| Performance | Preserve version <60ms, hooks <80ms and AGENTS block budgets; no network on startup/hooks |
| Constraints | No nested agent loop; ownership and config layering; no published wheels/releases; no new dependency or raised core cap without approval |
| Current configuration | No active tags; `check.require_tags=false`. Local integration gate is extra pytest with six configured workers |

Research and experiment acceptance gates are in [research.md](research.md). No unresearched dependency is assumed necessary; runtime recovery and size remain explicit go/no-go experiments, not implementation guarantees.

## Principles check

1. **Plan before code**: Stop at approval; later task/stage artifacts cover only authorized scope. Review each implementation milestone before expanding mutation scope.
2. **Verify before done**: Preserve structured findings and per-project proof through partial completion; map requirements to preservation/recovery fixtures and integration gates.
3. **Portable and agent-native**: Stdlib UI, lazy imports and skills in existing adapters; no provider execution framework or hosted prerequisite.
4. **Predictable scaffolding**: Preview writes only requested artifacts; use existing path precedence and ownership records, add durable recovery, preserve overrides and user content.
5. **Protect contracts**: Additive doctor fields and receipts; explicit CLI/exit/schema contracts; old setup/sync automation acquires no surprise prompts.
6. **Optional integrations**: DK-OS connection data stays read-only; agent choices and audits remain user-controlled. No wholesale copying of machine policy into repositories.

No new tag is proposed. Preview nonmutation, content preservation, stale-plan rejection and honest recovery status belong in concrete contract tests. Additional tags need demonstrated coverage and owner approval through the constitution workflow. Existing user drafts are unrelated, pre-existing inputs; preserve them and never include them in task commits or scratch-worktree inputs.

## Project structure

Proposed production/test paths for subsequent task planning; milestone 1 must confirm size and responsibility boundaries before implementation tasks are frozen:

```
src/dkify/upgrade.py                    command, inventory, assessment, plan/journal coordination
src/dkify/upgrade_bootstrap.py          stable external install/recovery helper; counts in core budget
src/dkify/upgrade_ui.py                 optional terminal presentation; no migration logic
src/dkify/cli.py                        registration only
src/dkify/doctor.py                     reusable typed collection and compatible emit adapter
src/dkify/scaffold.py                   pure preview, safe share publication, ownership-aware apply
src/dkify/paths.py                      cheap build-aware central-share identity
src/dkify/config.py                     origin-aware targeted migration edits
src/dkify/__init__.py                   additive receipt reader; preserve fast path
src/dkify/share/commands/dk-upgrade.md   canonical alignment skill
src/dkify/share/commands/dk-memory-audit.md  canonical audit skill
schemas/dk.upgrade.plan.v1.json         plan/action/result contract
schemas/dk.upgrade.run.v1.json          recovery journal contract
schemas/dk.upgrade.install.v1.json      installation/share provenance contract
src/dkify/share/data/dk.upgrade.*.v1.json  later packaged schema copies for runtime validation
install.sh                             additive provenance and upgrade-path guidance
UPGRADING.md                           supported formats, bridges, recovery limits
docs/development.md                    component boundaries and maintainer checks
tests/unit/test_upgrade.py             discovery/planning/migration/journal units
tests/unit/test_doctor_hygiene.py      codes and compatible output
tests/unit/test_sync_check.py          preview/ownership regressions
tests/acceptance/test_upgrade_cli.py       isolated machine/fleet/CLI failure scenarios
tests/acceptance/test_upgrade_tui.py   PTY navigation, resize, cancellation/fallbacks
tests/acceptance/test_budgets.py        exact owner-approved 18,350 cap; startup limits unchanged
scripts/upgrade_footprint.py           maintainer-only baseline/allocation measurement
scripts/upgrade_recovery_spike.py      isolated actual-uv recovery experiment; not a runtime updater
tests/unit/test_upgrade_spikes.py      isolation and failure controls for maintainer experiments
tests/unit/test_upgrade_footprint.py   measurement consistency and source nonmutation
tests/unit/test_upgrade_contracts.py   proposed contract shapes and compatibility controls
tests/fixtures/upgrade/                synthetic contract/failure fixtures
```

Generated agent folders are not product source. Extend existing rendering/help/schema suites rather than create a second harness. [tasks.md](tasks.md) declares the exhaustive per-task test paths, including doctor, inventory, receipts, journal, bootstrap, recovery, migrations, settings, fleet, skill and end-to-end fixtures. Maintainer experiment scripts are not installed or called by the runtime.

## Design

### Components

- **Discovery** validates installation/source, resolves the trusted tool remote once, fetches/verifies the commit and stages immutable target metadata. Unsupported installations receive preview/manual guidance.
- **Assessment** inventories registered roots, worktrees and active work; collects typed doctor findings, layered settings and ownership-aware diffs using pure-preview helpers. No arbitrary configured gates run during discovery.
- **Planning** produces deterministic action IDs, migrations, before/after fingerprints, shared-impact acknowledgements, exclusions and review items. Every setting gets an outcome; selection never implies universal overwrite.
- **Preparation/activation** acquires locks, rechecks activity/inputs, verifies the candidate and offline reconstruction of the prior install, captures before-images, then hands off to a stable helper outside the replaced environment. The helper invokes uv through `proc.run`, verifies the exact fresh runtime and safely publishes share/shim. It does not invoke setup's unconditional purge or rename staged virtual environments.
- **Migration/verification** applies ordered declared migrations sequentially to selected roots with config/path APIs, Transaction/temp+replace and compare-before-write. Recollect doctor and run only reviewed verification commands in trusted selected roots. No automatic stash, branch switch, pull or commit.
- **Recovery** records action intent before mutation; resume reconciles fingerprints; rollback follows validated reverse dependencies and preserves subsequent user edits. Old-runtime restoration cannot leave incompatible new-format projects behind. The recovery helper survives replacement of the tool environment.
- **Presentation/handoff** uses one engine for TUI and NDJSON. The CLI reports scoped outcomes and skill invocations; the current agent handles ambiguous alignment and recommendation-only memory review.

### Data model

See [data-model.md](data-model.md): private versioned plans/journals, runtime identity, inventory, settings origins, ownership, fingerprints, recovery material and recommendation authority. Plans contain data-only allowlisted actions, never arbitrary shell/Python to execute.

### Interfaces

See [CLI/TUI](contracts/cli.md) and [migration/skills](contracts/migrations-and-skills.md). Check/plan is useful before activation support ships. Automation requires an explicitly reviewed plan and `--yes`; JSON/non-interactive execution never prompts. Doctor retains existing output while adding stable codes.

### Error handling

- Missing network/authentication, unknown provenance or unsupported schema → precise precondition/manual result, never “current” by default.
- Stale input, corrupt ownership, path escape, relevant dirty conflict or active work → stop affected mutation and require reassessment.
- Excluded/unreachable roots → retained inventory and shared-runtime uncertainty; never claim they remain on the previous CLI.
- Install/process/disk failure → durable recovery-required status with retained inputs and a manual route if restoration cannot be proven.
- Doctor warnings or hook trust → explicit unresolved/awaiting-trust status; no disabling rules to get green.
- Failure after some roots migrate → per-root partial report and recovery dependencies; no claim of fleet atomicity.

## Testing strategy

| Requirements / criteria | Meaningful proof |
|---|---|
| FR-001/003; SC-005 | Same-version/new-SHA, annotated tag, moving ref, wrong app origin, auth/offline, unknown receipt, downgrade; exact reviewed target and stale-input rejection |
| FR-002/007; SC-002/003 | Before/after byte snapshots; target defaults/all config layers, locks, extension keys, comments, multiline/manual cases; only requested plan/cache artifacts change |
| FR-004; SC-004 | Fail/terminate at journal/install boundaries; offline after staging, disk shortage, helper restart, failed reinstall; verified reconstruction, postimage conflicts and format-compatible reverse ordering |
| FR-005; SC-001 | Duplicates/aliases, main+worktrees, scratch/swarm roots, active task/swarm indicators, offline locked mounts; retained entries and activation block |
| FR-006/014; SC-003/005 | Edited generated/AGENTS content, foreign hooks, malformed records, symlink escape, stale owned files, similarly named user folders, true legacy vs app manifest, idempotency |
| FR-008/009/013 | Supported/unsupported agents, absent CLI, changed hook hash, same-version share identity, preserved caches, CI pin patch, retained warnings and missing proof |
| FR-010; SC-006 | PTY/redirected-input: selection/all/review/back/cancel, resize, curses failure, no color, NDJSON no prompts, no UI bypass of consent/stale checks |
| FR-011/012; SC-007 | Skill render/lint for supported adapters; stale fact, owner-policy conflict, historical decision and inherited constitution; evidence-linked report, zero source edits, no provider launch |

Use isolated `DKIFY_HOME`, temporary registries and synthetic repos. Real installation experiments use separate temporary uv tool/bin directories and never replace the user's CLI. Mock upstream/installer boundaries in normal tests; the spike measures actual supported uv behavior and records platform/version limits.

Implementation gates: configured `uv run pytest -n auto -m "not timing" -x --verbosity=-1` with the configured six-worker limit, serial timing checks, existing help/schema/skill contracts and preservation fixtures. Keep budget tests unchanged. Research baseline: **147 passed, 6 deselected** focused existing tests; this is not implementation proof.

## Rollout

| Milestone | Deliverable | Exit gate / approval |
|---|---|---|
| **1. Setup and feasibility** | Core footprint/reclaim evidence, actual isolated interrupted/offline recovery spike, data contracts and typed-doctor design | Experiment/contract tests and check green; no runtime additions or real-machine changes |
| **2. Owner allocation** | Exact measured budget/reclaim decision and supported installation boundary | Operator sign-off; no assumed numeric increase or unrelated refactor |
| **3. Read-only preview** | Typed doctor collection, immutable discovery, fleet/settings/ownership assessment and check/plan command | Preview nonmutation, source identity, complete accounting, budget/startup green |
| **4. Recoverable activation** | Staging, share identity/provenance, helper, journal/backups, apply/resume/rollback | Actual isolated recovery and failure injection, activity/consent guards, fresh-runtime proof |
| **5. Repository alignment** | Modern-format migrations, settings/agent review, preservation and verification | Fleet/partial/conflict fixtures; unsupported legacy stays explicit/manual |
| **6. Terminal and skills** | TUI/fallbacks, both canonical skills, docs and end-to-end fleet completion | PTY/NDJSON/full integration; audit source-nonmutation proof |

Stages split the original four milestones at the explicit allocation gate, keeping setup/foundation first. The build request authorizes code and local verification, not a new core cap, credentials, provider spending, pushing/merging or real fleet upgrades. Future tasks may be replanned after measured allocation evidence; preserve completed stages. Stage closure follows configured build settings unless Nick explicitly authorizes local closure.

The existing installer retains its documented non-interactive behavior. Do not add interactive prompts there or advertise it as having new recovery guarantees. Guide existing users toward the reviewed upgrade entry point once shipped. Version and release policy remain unchanged.

## Decisions

All entries are proposals, not owner rulings. Significant proposals are recorded with that explicit status in the shared decision log.

| ID | Proposed decision | Why | Alternatives rejected |
|---|---|---|---|
| D-20261021-upgrade-source | main default, pinned commit, explicit source identity | Current distribution; catches same-version changes | Release API, semver-only, app-origin source |
| D-20261021-upgrade-boundary | CLI migrations plus two current-session skills | Deterministic ownership, optional judgment | Force scrub, nested agent updater |
| D-20261021-upgrade-approval-gates | Proven recovery and measured size before activation | No headroom; install is not fleet-atomic | Silent cap increase, assumed atomicity |
| Local A | Curses enhancement plus line/JSON fallback | Dependency/platform constraints | Mandatory UI dependency, TUI-only |
| Local B | Modern TOML first, explicit historical bridge | Bounded compatibility proof | Restore retired adoption engine wholesale |

## Risks

- **Core size**: Exactly +3,000 approved over baseline; keep the implementation small and measure net source growth after every task. #740 remains separate future reduction work.
- **Self-replacement**: Measure termination/recovery; unknown install methods stay preview/manual instead of receiving false guarantees.
- **Shared runtime**: Excluded/offline/unregistered consumers cannot be isolated by file selection. Explain machine-wide scope and block known active work. Per-repo runtime pinning is a separate future feature.
- **External races**: Upgrade locks do not stop editors; recheck fingerprints and refuse ambiguous recovery.
- **Compatibility**: Validate reverse format/runtime dependencies. Unknown legacy formats remain manual until proven.
- **Trust/policy**: Hook trust and owner policy need user judgment; keep missing proof and optional recommendations visible.
- **Scope**: Avoid becoming an app dependency updater, Git manager, provider installer, arbitrary filesystem scrubber or hosted agent service.
