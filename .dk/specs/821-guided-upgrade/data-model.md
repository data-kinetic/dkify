# Upgrade data model

**Status**: Closed schemas, runtime producers/validation, private journal, bounded activation/recovery and modern generated-image migrations are implemented. [diagnostics.md](contracts/diagnostics.md) defines the canonical digest and mandatory semantic checks; schema acceptance is not authorization or recovery proof.

## Installation receipt — `dk.upgrade.install.v1`

Fields: distribution method, trusted repository identity, requested ref, resolved full commit, version, Python/uv versions, executable/environment paths, installed artifact digest, dependency reconstruction inputs, machine-share identity and creation time. Unknown fields in an older installation are explicitly unknown, not inferred from the current application's origin. No credentials or authenticated URLs are serialized.

The existing `_build.json` remains readable. It is extended additively for source identity; maintain a separate installation receipt for environment/recovery details. The machine share carries a small build receipt next to VERSION, including commit/content identity. Receipt validation is cheap enough for existing fast paths; no network or whole-share hashing there.

## Project assessment

Fields: canonical path, registry spelling, Git common directory and worktree identity, reachability, registration status, format/schema, active task/swarm indicators, dirty relevant paths, ownership-record validity, configured/available agents, layered configuration origins, old/target effective defaults, and typed doctor findings.

Deduplicate equivalent canonical paths; group worktrees without collapsing their distinct local configurations. Read DK-OS connections through `config.ops_dir`, never snapshot/migrate/copy their contents. Scratch/swarm execution checkouts are excluded from migration; known active worktrees still participate in activation safety checks. Preserve unavailable registrations.

## Upgrade plan — `dk.upgrade.plan.v1`

Fields: schema, plan ID, created time, planner version, current/target receipts, project inventory, selected roots, excluded roots and reasons, shared-impact acknowledgement, actions, unresolved findings, required consents, input fingerprints and canonical action digest.

An **action** includes stable action ID, scope (`runtime`, `machine`, `project`), canonical root, safe relative path or fixed tool-install surface, kind (`install`, `write`, `move`, `quarantine`, `manual`), ownership basis, before fingerprint, proposed after fingerprint, migration ID, reason, required backup and validation. Settings review records also show dotted key, layer, old/new effective values and whether an explicit setting changes. Sensitive values are redacted from display/events; their fingerprints remain in the private plan.

The canonical action digest covers target identity, relevant input fingerprints, selection, consent scope and normalized ordered actions. Exclude creation times, display ordering and random plan/run IDs. An already-completed journal with matching postimages is recognized before rejecting its old preimages, so replay can report no further changes; a different target or changed postimage needs a new assessment.

Classify each setting: `unchanged`, `inherited-change`, `migrate`, `locked`, `deprecated-review`, `unknown-review`. Classify each managed path: `unchanged`, `create`, `update`, `move`, `quarantine`, `preserve-conflict`, `manual`. Unknown extension keys are not errors merely because they are extensible.

Fingerprint content, absence/presence, mode and relevant path identity, including ownership/config inputs and runtime/share receipts. Do not serialize whole repository contents. Reject symlink escapes, unexpected hard-link ownership and arbitrary commands embedded in a plan. Apply validates its known action/migration IDs against the pinned candidate implementation; a plan is data, not executable code. A locally modified plan needs a new digest and review. File permissions protect the plan; a digest alone is not authentication.

## Finding — additive doctor contract

Fields: stable code, severity, scope, path/key when relevant, human explanation, evidence references, recommendation, repair class (`automatic-known`, `requires-choice`, `manual`, `unsupported`) and validation required. Preserve existing doctor human output, level/what/fix event fields and summary counts while adding codes and structured fields. An `automatic-known` finding is eligible only inside the reviewed plan, not automatically approved by discovery.

## Recovery journal — `dk.upgrade.run.v1`

Machine-private root: `$DKIFY_HOME/upgrades/<run-id>/`. Directory mode 0700; sensitive manifests/backups 0600. Contains reviewed plan, state, write-ahead action records, before-images with modes, candidate/recovery artifacts, validation results and redacted event references. Retain for recovery; no automatic cleanup is promised. The run-root `recovery-command.txt` retains a quoted `DKIFY_HOME` and external base-Python rollback controller command. Never put private backups in tracked project directories.

State progression:

```
planned → prepared → activating → runtime-verified → migrating → validating → complete
                   ↘ failed/recovery-required             ↘ partial
any started action → recovery-required → rolling-back → restored | conflict
```

Automatic activation is restricted to the exact measured combinations in [UPGRADING.md](../../../UPGRADING.md#support-matrix); offline reconstruction alone does not broaden support. `prepared` requires checked disk space, available locks, verified candidate, proven old-runtime reconstruction, all required before-images and a revalidated plan. Each action records intent before mutation and outcome after it. Atomic file replacement does not make a whole fleet atomic. A restarted helper checks both journal and on-disk fingerprints to reconcile interrupted actions.

Runtime installation/recovery is recorded as a separately validated external step; retain its exact executable/source receipt rather than pretending it is one ordinary file write. Machine activation and project migrations form a dependency-ordered sequence with a reverse recovery order. Restoration to an old runtime must be compatible with the restored project formats. If that cannot be proven, stop with a recovery-required outcome and instructions rather than activating an incompatible old runtime.

Acquire one machine upgrade lock and per-project locks; recheck relevant activity/fingerprints immediately before each phase. Do not hold a registry prune operation as a substitute for an upgrade lock. Our lock cannot prevent unrelated user edits, so apply uses compare-before-write checks and rollback restores only when current bytes match the recorded postimage. Conflicts preserve user edits and backups for manual resolution, including unrecognized zero-byte/partial installer files. Completed replays verify postimages before no-op; restored runs refuse forward retries and require a fresh plan.

## Run result and audit recommendation

Result: plan/run IDs, current/target identities, runtime status, per-project status (`verified`, `deferred`, `blocked`, `awaiting-trust`, `failed`), completed actions, preserved conflicts, validation evidence, recovery availability and next skill invocations. A diagnostic warning is never erased to achieve a green result. A verified technical migration can coexist with separately reported policy recommendations.

Audit recommendation: stable recommendation ID, audited scope, source/evidence references, authority, severity/confidence, proposed edit or patch, rationale, expected effect and verification. Audits distinguish historical records, current facts, owner decisions and aspirational policy. Source files stay unchanged; reports are separately created in the explicitly selected output location.
