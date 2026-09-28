
### The hosted mesh is DK-OS

`mesh.mode: on-http` talks to DK-OS, which replaced Carbon as the control plane (#372).
Every call goes to `{api_base}/v1/mesh/*` (default `https://api.datakinetic.com`) with
`Authorization: Bearer <token>` and `X-DKOS-Org: <org slug>`. The org is never in the
path. DK-OS selects the org by its slug, not by the Clerk org id (`org_…`) that your
credential carries.

`dkify mesh init --mode on-http --tag <fleet-tag>` finds the slug and stores it as
`mesh.org_slug` in `.dk/config.yaml`, next to the Clerk org id it belongs to
(`mesh.org_id`). It reads `GET /v1/session` and takes the membership whose
`clerk_org_id` is your credential's org. If none matches, or more than one does, it
stops and asks for the slug. It never picks one. To name the slug yourself, pass
`--org-slug <slug>` or set `DK_ORG_SLUG`, which also overrides the stored value for
any command. An override that is not the stored pair is confirmed against
`GET /v1/session` before it is used, and refused when DK-OS cannot confirm it. A slug
is only ever stored or sent once DK-OS has confirmed it for the credential's org: if
DK-OS is unreachable, times out or answers with something other than a session,
`mesh init` writes nothing and asks you to retry when DK-OS is reachable.

A `DK_ORG_SLUG` exported globally applies to every project. In a project whose stored
slug differs, it has to be confirmed first, so while DK-OS is unreachable that
project's mesh commands refuse to run. Before #372 they queued the write. To fix it,
unset `DK_ORG_SLUG` for that project, or run `dkify mesh init --mode on-http` while
DK-OS is reachable so the project stores the slug you mean. A confirmation is reused
within one process for 15 minutes. An org API key must name its slug this way,
because DK-OS verifies a key only inside its own org. Without the header it answers
401, and dkify tells you to set the slug rather than reporting the key as rejected.
`dkify auth login --token … --org-slug <slug>` verifies a key the same way.

The slug is used only while the credential still belongs to the org it was stored
for. After `dkify auth login --org <another org>`, mesh commands refuse to run rather
than send the new org's token with the old org's slug. A project configured for
Carbon has `mesh.org_id` and no slug. In both cases `dkify mesh check` and
`dkify doctor` (DK040) tell you to run `dkify mesh init --mode on-http --tag <tag>`.
That command rebinds to the credential's current org. It keeps `mesh.read_only` as
it is unless you pass `--read-only` or `--no-read-only`.

A checkout enrolled with Carbon has no DK-OS org slug in its enrollment. Each run
prints that it is not registered with DK-OS and continues locally, and `dkify doctor`
reports it as DK056. Its finished runs stay queued: `dkify runs sync` sends nothing and
names the fix. Run `dkify mesh enroll` again to register it, and the queue drains.

Finished runs of an enrolled checkout go to DK-OS `POST /v1/run-sync` as
`dk.run.sync.v2`, under the enrollment's org slug, which DK-OS confirms before the first
send. Each run's `Idempotency-Key` is its `mutation_id`, so a re-send after an outage or
a lost answer is replayed (`replayed: true`), not stored twice. Runs queued before this
release, including v1 envelopes queued for Carbon, drain the same way under the key they
were first queued with. The key covers the run and its feature snapshot, so a run
saved again after its tasks.md changed is a new write, not a conflict.

`dkify runs sync` exits 1 while anything is pending or held, and says what clears it:

| held as | why | clear it |
|---|---|---|
| `conflicted` | DK-OS holds other bytes under the run's key (409) | `dkify runs sync --discard conflicted` |
| `rejected` | DK-OS refused the bytes (400) | `dkify runs sync --retry rejected` once dkify or DK-OS is fixed, or `--discard rejected` |
| `unconfirmed` | DK-OS answered 200, but dkify could not match its receipt | `dkify runs sync --retry unconfirmed` (the same bytes; DK-OS replays them), or `--discard unconfirmed` |
| `stranded` | queued for a different org or endpoint than this checkout's completed enrollment | enroll with that org again, or `dkify runs sync --discard stranded` |

With no completed enrollment — never enrolled here, moved since, or an enrollment that
did not finish — nothing is stranded: queued runs wait, the remedy is `dkify mesh
enroll`, and `--discard stranded` refuses. `--retry` keeps the bytes; the next
`dkify runs sync` sends them.

A 401 or 403 leaves runs pending and names the fix: run sync needs the
`dkos:runs:write` scope, so `dkify auth login`, or use an org API key that carries it.
`fixtures/contracts/dkos-run-sync/v1.json` pins this wire.

`dkify mesh enroll` registers the checkout with DK-OS. It finds your repository
through `GET /v1/projects` and `GET /v1/projects/:id/repositories`, then publishes the
mesh project and registers the fleet workspace. Pass `--repository <uuid>` when the
Git remote matches more than one repository, and `--project <uuid>` when the
repository is linked to more than one project.

Reads and writes behave as before. Writes carry `If-Match` revisions and
`Idempotency-Key`s. Writes made while DK-OS is unreachable are queued and drained by
`dkify mesh sync`, and reads fall back to the cache and say so. Writes queued before
this change still drain. An `import` queued by `mesh migrate` for Carbon cannot drain,
because DK-OS has no import route. The next `dkify mesh sync` moves each one to an
`unsupported/` directory inside the queue and says so once. They no longer count as
pending, and that directory can be deleted to discard them.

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
