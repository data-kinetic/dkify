# Contract: Plugin registration (shared / private / community)

Additional surface on top of [plugin-export.md](plugin-export.md).
Export still **derives** an Agent Plugins `1.0.0` package from a pack.
**Registration** is how that package (or an equivalent upload) is
named, scoped, stored, and trusted.

This does not replace `dk.pack.v1`. A registration points at a pack
and a package digest. It is not a second manifest.

---

## Why this exists

The catalog as first written assumed first-party templates on disk
(`templates/packs`, `.dk/packs`). That is necessary and not enough:

- An org wants **shared** harnesses (`ci`, `cap`) on every project
  and in the hosted app, without copying git trees.
- A customer engagement wants a **private** variant (extra skills,
  a narrower allowlist) that must not appear in another org.
- A later ecosystem wants **community** plugins that can be
  discovered without becoming unsandboxed `python -m` on a laptop.

Those are **visibility** classes. Independently, the blob and
metadata must live in **dkify** (filesystem) and/or the **app API**
(Carbon/org store). Same record schema. Two stores. Sync is
explicit.

---

## Vocabulary addendum

| Term | Meaning |
|---|---|
| **Package** | The Agent Plugins zip/tree from export (or a conforming upload). |
| **Registration** | Metadata that binds a package to visibility, store, publisher, trust, and runtime policy. |
| **Visibility** | Who may list/install: `shared` \| `private` \| `community`. |
| **Store** | Where the record+blob live: `dkify` \| `api`. |
| **Runtime policy** | What a host may do with the package: `execute` \| `skills_only` \| `deny`. |
| **Catalog merge** | Union of registrations visible to this principal, plus local packs. |

A pack **exports** a plugin. A publisher **registers** that plugin.
The catalog **lists** registrations the caller is allowed to see.

---

## Visibility

| Visibility | Who sees it | Default trust | Default runtime policy | Typical origin |
|---|---|---|---|---|
| `shared` | Every project in the machine/org that the publisher granted | `first_party` (dkify templates) or `org` (org-published) | `execute` if first-party or org-approved | `templates/packs/*`, org registry |
| `private` | One org, and optionally one project | `org` | `execute` if the org installed a runtime; else `skills_only` | `.dk/packs/*` not in templates; API upload |
| `community` | Anyone who opted into the community index | `community` | **`skills_only`** until an org promotes it | URL / signed upload |

Rules:

1. Visibility is set at register time. Changing it is a new
   registration (or an explicit `promote` that writes an audit row).
2. `community` cannot use a slug that a `shared` first-party pack
   already owns (`ci`, `cap`, …). Collision → `plugin_slug_reserved`.
3. `private` may reuse a shared slug **only** as an overlay
   (`origin: overlay`) that *narrows* requires / adds skills — never
   as a replacement runtime. Overlay identity is
   `dk.plugin.private.<org>.<slug>` in the API store;
   locally `.dk/packs/<slug>` remains the project overlay on the
   shared pack of the same slug (today’s `dkify pack add` copy).
4. A `community` plugin must use a **publisher-qualified** slug:
   `^[a-z][a-z0-9-]{1,16}\.[a-z][a-z0-9-]{1,31}$`
   (e.g. `acme.loe-watch`). Bare slugs (`ci`) are reserved for
   `shared` / first-party `private` overlays.
5. Catalog merge precedence when names collide inside one
   visibility: higher `version` (semver) wins; two publishers on
   the same community slug is `plugin_conflict`.
6. Cross-visibility listing: the catalog returns
   `visibility` on every entry. Clients that ignore it are wrong.

`shared` does **not** mean “shares another pack’s database.”
Data isolation (D006) is unchanged.

---

## Store

One registration schema, two homes. A record names its store.
A record may be **mirrored** (same id + digest in both).

### `store: dkify`

Filesystem, process-owner trust (loopback).

| Visibility | Location |
|---|---|
| shared | dkify-shipped `templates/packs/<slug>/` and/or `~/.dk/registry/shared/<slug>/<version>/` |
| private | project `.dk/packs/<slug>/` and/or `~/.dk/registry/private/<slug>/<version>/` |
| community | **only** `~/.dk/registry/community/<publisher>/<slug>/<version>/` — never auto-copied into `templates/packs` |

Index file (machine): `~/.dk/registry/index.json`  
Index file (project): `.dk/registry.json` (committed: ids, visibility,
digests, **not** blobs).

Blobs: `<dir>/plugin.zip` + `registration.json`.  
Runtime source (if `execute`): the pack tree beside the zip, or a
wheel recorded by digest — never an unsigned community tree in
`templates/`.

### `store: api`

Carbon (or the product API), org-scoped. **New routes.** These are
not `POST /orgs/:orgId/harness/runs` (telemetry).

```
GET    /orgs/:orgId/plugins
POST   /orgs/:orgId/plugins
GET    /orgs/:orgId/plugins/:pluginId
PATCH  /orgs/:orgId/plugins/:pluginId          # enable, visibility promote
DELETE /orgs/:orgId/plugins/:pluginId          # unregister; blobs retained per retention
GET    /orgs/:orgId/plugins/:pluginId/package  # zip by digest
POST   /orgs/:orgId/plugins/:pluginId/promote  # community|private → shared (org)
```

Auth: Clerk bearer + `orgId` (same as mesh). RLS on the table.
Visibility `private` rows are org-scoped. Visibility `shared` rows
are org-visible to every project in that org (not world-readable).
Visibility `community` rows the org has **installed** are org-scoped
pointers to a global community index if one exists; the global index
itself is a later product (see open questions).

v1 API store: **org registry only** (shared + private for that org).
Community install is “org saved a pointer + digest.” A public
marketplace is not required to register the classes.

### Dual-home

```
dkify plugin publish --store api --visibility shared
dkify plugin pull    --store api --id …
```

- Publish uploads package + registration; API stores digest.
- Pull writes `~/.dk/registry/…` and a project pin in
  `.dk/registry.json`.
- Same `plugin_id` and `package_sha256` on both sides.
- Local execute uses the pulled pack tree / venv install, not an
  HTTP call per verb (the run API is still local `/v1/runs` in v1).
- Hosted execute (Carbon worker) is a later phase; it consumes the
  **same** registration and digest.

Do not give dkify and the API different visibility enums or
different `plugin.json` shapes.

---

## Registration record

**Schema:** `dk.plugin.registration.v1`

```json
{
  "schema": "dk.plugin.registration.v1",
  "plugin_id": "plg_01J…",
  "slug": "ci",
  "qualified_slug": "ci",
  "visibility": "shared",
  "store": "dkify",
  "mirrors": ["api"],
  "origin": "template",
  "publisher": {
    "kind": "first_party",
    "id": "datakinetic",
    "display": "Data Kinetic"
  },
  "trust": "first_party",
  "runtime_policy": "execute",
  "enabled": true,
  "pack": {
    "schema": "dk.pack.v1",
    "slug": "ci",
    "version": "1.0.0"
  },
  "package": {
    "format": "agent.plugin.1.0.0",
    "sha256": "…",
    "byte_length": 184220,
    "missing_secrets": ["SEC_USER_AGENT", "CI_DB_PASSWORD"]
  },
  "created_at": "2026-09-14T07:26:00-05:00",
  "created_by": "user_…",
  "promoted_from": null
}
```

| Field | Rules |
|---|---|
| `plugin_id` | Stable. Survives visibility promote. |
| `slug` | Bare for shared/first-party; qualified for community |
| `qualified_slug` | Always the catalog key; equals `slug` when bare |
| `origin` | `template` `project` `overlay` `upload` `url` `pull` |
| `trust` | `first_party` `org` `community` — **derived**, not client-set |
| `runtime_policy` | see below |
| `mirrors` | other stores that hold the same digest |
| `promoted_from` | previous `plugin_id` or same id + prior visibility |

`trust` derivation:

| visibility + origin | trust |
|---|---|
| shared + template (dkify shipped) | `first_party` |
| shared + org promote | `org` |
| private + project/upload | `org` |
| community + anything | `community` |

A client cannot POST `trust: first_party`. The server sets it.

---

## Runtime policy

| Policy | Skills/MCP | `POST /v1/runs` / `python -m` |
|---|---|---|
| `execute` | yes | yes, if `runtime.package` present |
| `skills_only` | yes | **412 `runtime_policy_denied`** |
| `deny` | listed but not installed | denied |

Defaults: table under Visibility. An org may **raise** policy on a
community plugin to `execute` only via `POST …/promote` with an
attestation (reviewer id, digest, time). It may **lower** policy at
any time.

`skills_only` is the honest community mode: the host gets portable
skills; work still runs on a **shared** first-party harness
(`metadata` / arguments), not on the community runtime. That matches
UHP “plugin installed *into* a harness” more than “plugin *is* a
harness.”

Community + `execute` is an org decision, not a catalog default.
Process isolation remains the project/org user (security.md). Do not
pretend a zip is a sandbox.

---

## Register / list API (local + remote)

Local (`dkify serve`):

```
GET  /v1/plugins?visibility=&store=
POST /v1/plugins
GET  /v1/plugins/{plugin_id}
POST /v1/plugins/{plugin_id}/promote
GET  /v1/packs/{slug}/plugin          # export remains; does not register
```

`POST /v1/plugins` body:

```json
{
  "schema": "dk.plugin.registration.v1",
  "slug": "ci",
  "visibility": "shared",
  "store": ["dkify", "api"],
  "origin": "template",
  "package": { "sha256": "… optional if origin=template" }
}
```

If `store` includes `api` and the user is logged in, dkify publishes
after the local write. If the API is unreachable, local succeeds and
`mirrors` omits `api` (`plugin_mirror_pending`).

`GET /v1/catalog` **merges** registrations:

- each pack/plugin entry includes `visibility`, `store`, `trust`,
  `runtime_policy`, `plugin_id`
- query `?visibility=shared` filters
- `runnable` is false when `runtime_policy != execute`

---

## Carbon / app API (normative sketch)

New module, not `apps/api/src/harness/` (that stays ingest).

Suggested: `apps/api/src/plugins/`

| Concern | Rule |
|---|---|
| Tenancy | `orgId` on every row; RLS + FORCE |
| Blob | digest-addressed; no secret files (reuse export scan on upload) |
| Idempotency | `Idempotency-Key` or natural key `(orgId, qualified_slug, version)` |
| Promote | audit row; `trust` recast; never silent |
| Delete | unregister metadata; blob GC later; in-flight runs not cancelled unless asked |
| Scorecards | still ingest; a run may carry `plugin_id` in a **future** additive ledger field — not required in telemetry v1 |

Hosted UI lists shared org plugins and the operator’s private ones.
Community tab is opt-in.

---

## What may be registered

| Origin | Allowed visibility | Notes |
|---|---|---|
| dkify shipped template | shared | Auto-registered on `dkify catalog` / init |
| Project `.dk/packs/<slug>` not in templates | private | `dkify plugin register` |
| Export zip of a first-party pack | shared or private | Same digest as `GET …/plugin` |
| Operator upload (zip) | private or community | Scan required; community needs qualified slug |
| URL fetch | community (default) | Pin digest; no execute until promote |

Importing a foreign zip and **materializing a pack runtime** is
allowed only for `private`/`shared` with `origin: upload` and
`runtime_policy: execute` after the secret scan **and** a
`pack.yaml` that validates. Community uploads default
`skills_only` even if the zip contains a `runtime/` — that tree is
not installed into `.dk/.venv`.

This **amends** plugin-export.md “import is out of scope”: export
stays one-way for v1 *first-party* flow; register/import is the
new, gated path.

---

## Security (additive)

- Community packages are third-party code. Treat as UHP treats
  plugins: do not run stdio MCP as an unsandboxed host process
  merely because it was in the zip.
- Secret scan on every register, every store.
- `missing_secrets` still names only.
- Community must not declare `requires.consumes` of a `private`
  plugin (`plugin_consume_visibility`).
- Community must not gain `requires.services` execution against
  the shared Postgres without org promote + `execute`.
- Overlay (`private` on a shared slug) may **narrow** `requires`
  and add skills; it may not add MCP/env the shared pack did not
  declare (D010 / P7).
- `first_party` trust is only for slugs shipped in the dkify
  version pin. A local folder named `ci` that is not the template
  digest is `org`, not `first_party`.

---

## Errors

| Code | When |
|---|---|
| `plugin_slug_reserved` | community tried a first-party bare slug |
| `plugin_conflict` | two registrations, same visibility + qualified slug + version |
| `plugin_mirror_pending` | local ok, API not written |
| `runtime_policy_denied` | run requested under `skills_only` / `deny` |
| `plugin_consume_visibility` | community consumes private |
| `plugin_export_refused` | secret scan (existing) |
| `plugin_untrusted_execute` | execute requested without promote |
| `plugin_not_found` | unknown id |

---

## Open questions (defaults)

| ID | Question | Default if unanswered |
|---|---|---|
| Q6 | Global community index vs org-only pointers? | Org-only pointers in v1; no public marketplace |
| Q7 | Signature format (sigstore, GPG)? | Digest pin only in v1 |
| Q8 | Hosted Carbon worker executes `shared` plugins? | Not in catalog v1; pull-to-dkify and run local |
| Q9 | May a project disable a `shared` first-party pack? | Yes, `enabled: false` on the project pin; slug remains reserved |
