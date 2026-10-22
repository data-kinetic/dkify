# Contract: Maintainer readiness helper and evidence

This is a proposed repo-only interface for `scripts/public_readiness.py`; it is not a new installed `dkify` command. Use the existing interpreter/runtime, `emit` and `proc`, with no additional Python dependency.

## Operations

| Operation | Inputs | Outputs / behavior |
|---|---|---|
| `inventory` | explicit project, external private directory, requested local/hosted scope | complete private inventory and public-safe counts/scope digest; unavailable scope is explicit |
| `backup` | frozen inventory, exact necessary-work selection, external owned destination | private object/file/state preservation; source before/after drift invalidates capture |
| `restore-proof` | retained backup + snapshot, isolated scratch destination | compare refs/bytes/modes/staged state/link metadata and selected dirty/untracked work; never overwrite a real checkout |
| `verify` | typed manifests, source/ref/settings observations, actual approval reference | structural binding/completeness result; cannot establish legal approval or execute a mutation |
| `scan-report` | already-approved pinned scanner identity, private mirror/download scope, private reports | invoke only the reviewed binary; normalize allowlisted metadata/counts, preserve coverage and redaction limits |

No operation installs tools, deletes project/ref/worktree content, changes GitHub settings/visibility, rotates secrets, sends messages or publishes. Irreversible Git/GitHub/operator actions remain separate held tasks using the reviewed exact commands and actual authority.

## Outputs and exits

- Stdout/normal NDJSON contains only static reason codes, opaque IDs, digests and safe totals. State changes emit events; a final result carries operation, snapshot/scope ID, completeness, proof outcome and unavailable-category counts.
- Return 0 only for the operation's defined complete result, 1 for a finding/incomplete proof, 2 for usage/precondition/authority/destination failure. Signals retain the existing 128+n convention. No empty or inaccessible scan is reported as clean.
- Raw Git/scanner/API content and stderr are captured privately, not printed or included in committed event payloads. Never form finding IDs by hashing secret values.
- Writes use owned restrictive parent directories and temp-then-replace. Private outputs must remain outside every publication worktree and all committed artifacts. Caller-controlled symlinks/traversal/overwrite are refused.

## Manifest invariants

Required fields: format/version, observation/snapshot identity, source baseline, scope digest, item/category counts, completeness, unavailable scope, private evidence reference and proof/approval restrictions. Private records carry full item/ref/state lists; committed records use the projections in data-model.md. No private archive path, source excerpt, hostname, credentials or raw attachment content is required in a public projection.

Each tracked item has exactly one disposition; untracked/ignored subtrees have explicit reviewed boundaries, and necessary dirty work is preserved before any retirement. Every action binds expected current identities. Omitted required evidence, extra/changed exposure, missing restore proof or an approval for another purpose fails closed. Validate actual owner authority manually against its instruction; a syntactically valid forged receipt is not permission.

## Negative controls

Tests cover duplicate/omitted dispositions, changed ref/worktree/index/mode, missing detached/reflog objects, unsafe external links/archive traversal, backup inside a publication tree, missing/forged/stale authority, raw scanner stdout/stderr, unavailable hosted scope, a seeded historical/ref/hosted finding and a missing runtime/license/stamp payload. Controls prove failures are detected rather than only checking successful files.

## Final operator transaction

The final packet includes exact refs, source/artifact/hosted scope, settings, current evidence, allowed controlled fork/PR content and a failure procedure. T031 stays held until actual owner go-ahead for that packet. Recheck all identities; stop on any change. Keep refs frozen from that go-ahead through repository conversion and the approved smokes; make no intervening task/evidence commit. Capture sanitized evidence afterward. Repository exposure, package exposure, release creation, pin/history migration and credential/host operations have distinct authority.
