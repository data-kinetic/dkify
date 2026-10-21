# Upgrade diagnostics and data contract controls

T003 defines structural schemas and synthetic controls, not a production producer,
installer, doctor collector or recovery implementation. No supported-installation
claim follows from accepting a document. The [recovery experiment](../verification/recovery.md)
proves only its declared synthetic process boundaries on its measured platform;
actual dkify reconstruction and interruption during replacement remain T011 gates.
The [allocation report](../verification/core-allocation.md) leaves zero core headroom.

## Versioned documents

- `schemas/dk.upgrade.plan.v1.json`: source receipts, machine impact, complete
  assessed/selected/excluded inventory, effective settings, ownership-based actions,
  findings, required consents, input fingerprints and reviewed action digest.
- `schemas/dk.upgrade.install.v1.json`: installation source, environment and share
  identities, retained artifact digests and explicit reconstruction evidence.
  Missing historical provenance is null, never inferred from an application remote.
  `uv-tool` identifies a method; it alone does not establish recovery support.
- `schemas/dk.upgrade.run.v1.json`: preparation proofs, exact-plan consent,
  write-ahead action states/backups, validation, recovery and per-project outcomes.
  A complete run must enumerate all selected roots and retain excluded-root context
  through its immutable referenced plan. `awaiting-trust` cannot become verified
  because installation or file migration succeeded.

All objects are closed; arbitrary commands, executable scripts, environment maps
and unknown action kinds are refused. Validation uses the supported subset in
`dkify.usage.problems`, without a dependency or an expanded core validator. The
schemas are source contracts only; packaging and runtime wiring are later tasks.
Explicit nulls distinguish missing evidence from omitted malformed fields.
An initial planned journal may have null consent and no recovery receipt; activation
must reject those conditions. Null consent is not an implicit affirmative answer.
All fixture paths, digests and commits are synthetic; artifacts do not exist.

## Canonical plan identity

Algorithm label: `sha256-json-sorted-ascii-v1`. Start from the structurally valid
plan; omit only top-level `plan_id`, `created_at`, `planner_version`, `action_digest`
and each current/target receipt's `created_at`. Recursively normalize objects and
sort every array by its element's compact canonical JSON bytes. All arrays in v1
are set-like; action dependencies, not presentation order, determine execution.
Duplicates are invalid and must be rejected before normalization. Setting values
are JSON strings: parse them for display/type validation, but retain their exact
redacted representation for this digest; their list ordering is not normalized.

Encode with sorted object keys, ASCII escapes, separators `(',', ':')`, no NaN,
no trailing newline; SHA-256 the UTF-8 bytes and prefix `sha256:`. The control in
`tests/fixtures/upgrade/canonical.v1.json` pins both payload and expected digest.
Commit/ref/source, mode/presence/path identity, settings, exclusions, consent,
actions, migration IDs, dependencies, evidence and findings are all bound.
Metadata-only timestamp/ID changes and presentation ordering do not change it.

A digest detects changes; it is not authentication, authorization or a signature.
Recomputing one never authorizes added actions. Store private plans/journals with
0600 files under 0700 directories; reject untrusted owners, symlinks and replaced
plan handles. Consent records the exact digest and every required consent class;
`--yes` asserts reviewed consent, never bypasses stale/ownership/activity checks.
Repeated completed-plan application first verifies recorded postimages and target;
it does not blindly reapply old preimages or reject a verified completed run as stale.

## Typed finding catalog

Each finding has a stable `code`, severity (`info`, `warning`, `error`), scope
(`runtime`, `machine`, `project`), optional root/path/key, `what`, `fix`, evidence,
repair class and required validation IDs. Repair classes are `automatic-known`,
`requires-choice`, `manual`, `unsupported`. Automatic eligibility is not consent.
Default severity/class below guide producers; context may raise severity or make a
repair less automatic. The code's meaning must not change with prose wording.

| Code | Meaning | Default severity / repair |
|---|---|---|
| `upgrade.source-unavailable` | Trusted target/ref evidence unavailable | error / manual |
| `upgrade.provenance-unknown` | Installed source or immutable identity unverified | warning / unsupported |
| `upgrade.stale-plan` | Relevant input, target, selection or consent digest differs | error / requires-choice |
| `upgrade.active-work` | Known task, swarm or worktree activity blocks activation | error / manual |
| `upgrade.unreachable-project` | Registration retained; compatibility unverified | warning / requires-choice |
| `upgrade.ownership-conflict` | Changed/foreign/corrupt ownership prevents mutation | warning / requires-choice |
| `upgrade.unsupported-format` | No proven declared migration for this format | warning / unsupported |
| `upgrade.recovery-unproven` | Required reconstruction, artifacts or reverse compatibility missing | error / unsupported |
| `upgrade.recovery-conflict` | Current surface differs from journal postimage | error / manual |
| `upgrade.validation-failed` | Required validation failed or lacks proof | error / manual |
| `doctor.config-invalid` | Effective configuration violates the supported contract | error / requires-choice |
| `doctor.agent-missing` | Configured supported agent binary is unavailable | warning / requires-choice |
| `doctor.hook-trust-required` | Current hook bytes lack observed user trust | warning / manual |
| `doctor.sync-drift` | Managed renders differ or sync refused ownership | warning / requires-choice |
| `doctor.share-mismatch` | Machine share has wrong/missing version or commit identity | warning / automatic-known |
| `doctor.ci-pin-mismatch` | Seeded CI source pin differs from reviewed target | warning / requires-choice |

This is the initial upgrade-consumed catalog, not a claim every existing doctor
finding has already been mapped. T005 must add explicit stable codes and controls
for remaining existing findings, preserving their current human text, event
`level`/`what`/`fix` and exit/count semantics. Add codes deliberately to the contract;
never invent a code by slugifying human prose or silently drop an unmapped finding.
Keep evidence and stdout redacted; private artifact hashes do not justify exposing
credentials, authenticated URLs, configuration secrets or source memory content.

## Mandatory semantic and filesystem checks

The schema subset cannot express these conditions. Future runtime tasks must
implement them with acceptance tests; the test oracle here does not do that work.

1. Validate schema, unique IDs/roots/array entries, complete selected/excluded
   inventory, disjoint selection, registered canonical roots, action-root scope,
   acyclic dependencies and known validation/migration IDs shipped by the pinned
   candidate. No arbitrary command may be derived from `reference`, evidence,
   identity, reason or validation IDs. Strings are data, including next-skill hints.
2. Require a full trusted target commit and verified candidate content before
   apply; null target/old provenance stays preview/manual. Check source allowlist
   beyond URL shape; an HTTPS GitHub URL is not proof of trust. Fetch immutable
   content once; never re-resolve a mutable ref during application.
3. Before any mutation revalidate digest, consent classes, activity across known
   worktrees, locks, relevant dirty paths, ownership/config receipts, content,
   absence, mode and path identity. Unknown files and credentials stay preserved.
   Setting origins/server locks and inheritance remain authoritative; JSON strings
   must parse, sensitive values must be redacted and input fingerprints must still
   bind their actual private configuration. Unknown extension keys stay classified.
4. Relative path patterns are only lexical controls. Reject absolute/drive paths,
   dot segments, symlink escapes and unexpected hard links; resolve actual parents
   under the selected canonical root or private journal. Root/executable fields
   require platform-native absolute-path validation. Do not snapshot or mutate
   DK-OS connection data. Runtime/shared surfaces use a fixed allowlisted surface,
   not arbitrary user-provided file paths. Validate path identity again at write.
5. Move/quarantine/overwrite actions require complete mode-preserving before-images
   and checked backups; install requires verified old reconstruction artifacts and
   a stable external interpreter/helper. Record intent durably before changing
   bytes, outcome after; reconcile observed bytes after interruption. A `verified`
   flag is a claim to check against actual digest/runtime evidence, not proof itself.
6. `prepared` and later activation require every preparation proof, required
   backups, artifact closure and observed runtime compatibility. Validate phase
   transitions and action references; do not jump from planned to complete. Failed
   required validation or unresolved trust prohibits complete/verified status.
   Every selected project must have exactly one outcome, and results must retain
   unresolved warnings and next steps, including the optional memory audit.
7. Rollback uses compare-and-swap against recorded postimages, not current guesses;
   preserve subsequent edits and report conflict. Restore dependency-compatible
   formats/runtime in reverse action order. Missing/corrupt material or unsupported
   compatibility yields recovery-required, never a false restored status.

The fixtures deliberately accept some structurally valid but unauthorized examples
(e.g. an unknown migration with a freshly recomputed digest). Controls demonstrate
why allowlist and exact consent checks are separately mandatory. They do not claim
live filesystem safety, install recovery, doctor collection or user-memory edits.
