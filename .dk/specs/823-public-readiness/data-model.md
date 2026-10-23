# Data model: Readiness evidence

These are repo-maintenance records, not new dkify runtime/export contracts. Start at format version 1; reject unknown major versions and preserve additive fields. Concrete examples/tests use synthetic data.

## Records

| Record | Private contents | Public-safe projection |
|---|---|---|
| Inventory | snapshot ID/time, repository/common-dir identity, tracked paths/hashes/modes/types, staged/unstaged/ignored dispositions, all worktree/ref/HEAD/stash/reflog/consumer-object identities, hosted IDs and permissions/coverage | baseline SHA, scope digest, counts by category, opaque item IDs, unavailable-category counts |
| Disposition | source item ID, current/proposed location, retain/move/private-archive/remove, reason, dependencies, required proof and owner restriction | summary counts, approved scope digest, held categories; no restricted names/paths |
| Backup | snapshot/scope identity, owned external location, necessary object/file closure, immutable archive hashes, index/patch/link/mode records and excluded external-state boundaries | backup digest, proof status, restored category/count totals, never archive bytes or host paths |
| Approval | authentic owner instruction/reference, decision type, exact snapshot/ref/content/settings digest, approved deltas, restrictions and invalidation conditions | decision category, owner-approved public attribution, approved digest, time/status; no private contact unless publication approved |
| Finding | scanner/manual source, source-object/hosted ID, rule/category, position, private diagnostic, disposition/reviewer | opaque finding ID, category/status/count; no raw match, excerpt, secret-derived fingerprint or restricted name |
| Verification | inputs/source/scope identities, commands/tool/rule digests, checks, failures, coverage and evidence | exact public source SHA, approved check names/links, totals, limitations and timestamps |
| Cutover | final frozen ref/artifact/settings snapshot, current clearance/backups, actual owner go-ahead, allowed fork-smoke account/content, action/smoke/containment/acceptance | reviewed source/scope identities, authorization category/time, public URLs/results and separate package state |

## State transitions

Inventory: `observed -> complete -> frozen`; any identity/content drift yields `stale` and requires a new snapshot.

Disposition: `proposed -> owner-approved -> applied -> verified`. Missing ownership/approval/backup or changed identities yields `blocked`; no automatic promotion.

Backup: `captured -> restored-and-compared -> valid-for-snapshot`; missing objects, unsafe destinations, changed inputs, byte/mode/index/link disagreement yield `invalid`.

Approval: `proposed -> actually-approved -> consumed` or `stale/revoked`. An agent does not create actually-approved authority by setting a Boolean. Reviewers match the record to the actual instruction. Different decisions (cleanup, history, retirement, security settings, repository exposure, package exposure) never authorize one another.

Finding: `open -> investigated -> disposition-recorded -> reviewed`. Accepted synthetic fixtures have narrow documented controls; inaccessible or undisposed exposed content remains a blocker. Public totals include unresolved categories.

Readiness: `preparing -> preservation-proven -> scope-approved -> source-prepared -> history-reviewed -> isolation-proven -> final-packet-frozen -> owner-authorized -> converted -> anonymous-and-fork-proven -> accepted`. A failure retains its evidence and either blocks the next transition or invokes the already approved containment procedure. No record treats restored visibility as erasure of disclosure.

## Binding and concurrency

- Freeze/digest actual observed item identities and approval scopes, not mutable branch names alone. Validate current settings/ref/worktree identities immediately before an approved action.
- Recheck source/hosted deltas after preparation merges and before the final packet; an earlier W6 scan does not cover later workflow logs/commits implicitly.
- Do not commit a receipt or tick a task between final exposure authorization and conversion. Record that transaction's public-safe evidence afterward; the frozen candidate remains the approval target.
- Private mirror/archive expansion uses explicit owned destinations and refuses traversal/link escapes. Ignored external connection/runtime state is not copied by directory traversal.
- A cryptographic digest proves identity, not legal rights, secret absence or actual owner authority.
