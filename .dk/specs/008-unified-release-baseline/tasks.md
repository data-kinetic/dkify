# dkify implementation tasks

Source delivery merged: [dkify #101](https://github.com/data-kinetic/dkify/pull/101)
at `5b2e7579068e3ff96a4ebb9b005e218774f3a284`, after
[Carbon #123](https://github.com/data-kinetic/data-kinetic-carbon-monorepo/pull/123)
at `3b67482326d4276858e23b4e878d259c54226ec1`.

Checked tasks below mean source implementation/verification merged, not deployed or
live-certified. Canonical [acceptance record](https://github.com/data-kinetic/data-kinetic-carbon-monorepo/blob/main/.dk/specs/011-unified-release-baseline/verification/status.md)
and [release manifest](https://github.com/data-kinetic/data-kinetic-carbon-monorepo/blob/main/release/baseline.candidate.json)
remain in Carbon. The manifest is a candidate until all mandatory live evidence exists.

- [x] T006 [contracts] Export canonical task/run-sync schemas and real serializer fixtures
- [x] T009 [local] Make SQLite writes authoritative and exports/recovery explicit
- [x] T010 [telemetry] Implement per-sink queued delivery, capability negotiation and receipt validation
- [x] T012 [mesh] Implement faithful lifecycle import, idempotent retries and truthful cutover/checkpoints
- [x] T013 [auth] Add legacy credential migration, dk shim, keyring/file provenance and profile binding
- [x] T015 [runtime] Unify implement/swarm transitions, preflight and work preservation
- [x] T016 [runtime] Implement explicitly opted-in reviewer and legacy config migration
- [x] T019 [coordination] Add triage intent nodes, batches and conductor refinement entry
- [x] T021 [fleet] Implement workspace memberships and authenticated session heartbeats
- [x] T023 [telemetry] Adapt branch probes and implement real OTLP receiver tests/live verification semantics
- [x] T024 [release] Add truthful shared compatibility manifest and fleet baseline comparisons
- [x] T025 [verification] Run clean builds/lint/typechecks/full tests and real Postgres migration/RLS matrix
- [ ] T026 [verification] Prove local/E2B/ARC real-task lifecycle; missing infrastructure remains blocked
- [x] T027 [verification] Run cross-repo payload/old-client/frontend smoke and migration acceptance
- [x] T028 [integration] Review, merge source PRs to both mains and reconcile tracking evidence
- [ ] T029 [certification] Pin actual source/image/schema evidence; certify only after all mandatory acceptance


Verification: [dkify CI](https://github.com/data-kinetic/dkify/actions/runs/34657614208)
passed all eight checks at `3bfdfed`: 2,090 tests per Python 3.11/3.13/3.14, 2,089
against the installed wheel, plus schema, scaffold, runtime and NOLOG checks.
Carbon's exact source PR passed build, drift, typecheck, lint, PostgreSQL tests and
33 default frontend smoke tests; the actual cross-language persistence test also
passed locally. The optional authenticated frontend smoke remains separate.

Live AT05/AT06 and broker AT14 remain blocked. Development preflight found an existing
E2B template from August without current runner-pin evidence, an offline local Carbon
origin and no configured ARC endpoint. Source tests do not establish live hosted parity.
No production promotion or external infrastructure change was performed.
