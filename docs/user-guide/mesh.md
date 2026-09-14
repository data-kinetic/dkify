
### Repairing archived historical decisions

New decision titles must be nonblank. Existing slugs stay immutable. To repair a
malformed historical row, retain the original source archive and export its full
record to JSON with `tag`, `slug`, `title`, `body`, `projects`, `status` (`ACCEPTED`
or `SUPERSEDED`), `decidedOn`, `createdBy` and `createdAt` fields.

Run `dkify mesh decision-repair-preview <Carbon-decision-UUID> --archive <record.json> --source <archive-reference>`.
This stores the original archive bytes and displays the current/archived records
with a mutation ID. It does not change Carbon. Apply the reviewed change with
`dkify mesh decision-repair <mutation-ID>`. Carbon requires org admin or explicit
`carbon:mesh:admin`, checks that the current record is unchanged, and records the
before/after evidence and archive hash. Retry the same mutation ID after a lost
response. A receipt without matching readback is reported as stored but unverified.
Repairs never rename a slug, overwrite source archives or turn a queued import into
a completed migration.

A fresh hosted enrollment requires `dkify mesh init --mode on-http --tag <fleet-tag>`.
If this checkout already has an explicit `mesh.tag`, initialization preserves it.
Local offline initialization retains its existing default; it does not silently select
a hosted fleet membership.

Local delegated workers require Linux subreaper and pidfd support; unsupported
hosts fail readiness before registration. Standalone harness use is unchanged.
The per-checkout worker lock stays with the attempt guard during controller death
and descendant cleanup, so a restarted worker cannot reconcile or claim another
job prematurely. Terminal results are acknowledged only after the guard drains.
An unconfirmed process stop keeps ownership occupied for operator investigation.
