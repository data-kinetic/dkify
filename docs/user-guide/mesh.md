
### The hosted mesh is DK-OS

`mesh.mode: on-http` talks to DK-OS, which replaced Carbon as the control plane (#372).
Every call goes to `{api_base}/v1/mesh/*` (default `https://api.datakinetic.com`) with
`Authorization: Bearer <token>` and `X-DKOS-Org: <org slug>`. The org is never in the
path. DK-OS selects the org by its slug, not by the Clerk org id (`org_…`) that your
credential carries.

`dkify mesh init --mode on-http --tag <fleet-tag>` finds the slug and stores it as
`mesh.org_slug` in `.dk/config.yaml`. It reads `GET /v1/session` and takes the
membership whose `clerk_org_id` is your credential's org. If none matches, or more
than one does, it stops and asks for the slug. It never picks one. To name the slug
yourself, pass `--org-slug <slug>` or set `DK_ORG_SLUG`, which also overrides the
stored value for any command. An org API key must name its slug this way, because
DK-OS verifies a key only inside its own org. Without the header it answers 401, and
dkify tells you to set the slug rather than reporting the key as rejected. A project
configured for Carbon has `mesh.org_id` and
no slug. `dkify mesh check` and `dkify doctor` (DK040) tell you to run
`dkify mesh init --mode on-http --tag <tag>` once.

`dkify mesh enroll` registers the checkout with DK-OS. It finds your repository
through `GET /v1/projects` and `GET /v1/projects/:id/repositories`, then publishes the
mesh project and registers the fleet workspace. Pass `--repository <uuid>` when the
Git remote matches more than one repository, and `--project <uuid>` when the
repository is linked to more than one project.

Reads and writes behave as before. Writes carry `If-Match` revisions and
`Idempotency-Key`s. Writes made while DK-OS is unreachable are queued and drained by
`dkify mesh sync`, and reads fall back to the cache and say so. Writes queued before
this change still drain.

DK-OS does not yet expose some operations, and dkify refuses them before sending with
"not available on this control plane":

- `dkify mesh migrate` (`POST import` and its readback)
- `dkify mesh decision-repair-preview` and `decision-repair`
- removing a mesh project

`fixtures/contracts/dkos-mesh-client/v1.json` pins the exact requests the client
sends, for DK-OS's contract test.

### Repairing archived historical decisions

Not available on DK-OS yet (see above). This section describes the Carbon behavior.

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

A fresh hosted enrollment requires `dkify mesh init --mode on-http --tag <fleet-tag>`,
which also stores the DK-OS org slug.
If this checkout already has an explicit `mesh.tag`, initialization preserves it.
Local offline initialization retains its existing default; it does not silently select
a hosted fleet membership.

Local delegated workers require Linux subreaper and pidfd support; unsupported
hosts fail readiness before registration. Standalone harness use is unchanged.
The per-checkout worker lock stays with the attempt guard during controller death
and descendant cleanup, so a restarted worker cannot reconcile or claim another
job prematurely. Terminal results are acknowledged only after the guard drains.
An unconfirmed process stop keeps ownership occupied for operator investigation.
