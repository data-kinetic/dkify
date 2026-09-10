# Context — 003-credential-consolidation

**Created**: 2026-09-09 · **Branch**: `spec/003-credential-consolidation`

## Decisions taken at specify time

| # | Decision | By |
|---|---|---|
| D1 | **dkify is the prime CLI.** dk-cli's client surface folds into it (dkify#74). | owner, 2026-09-09 |
| D2 | ~~platform-api's `dk_clerk_*` layer stays as-is until the CLI merge.~~ **Superseded by D5** — there is no merge; the service is retired. | owner, 2026-09-09 · superseded 2026-09-10 |
| D3 | **Verity's separate Clerk tenant is deliberate** and out of consolidation scope. | owner, 2026-09-09 |
| D4 | dkify keeps a **local** credential store; carbon is a **broker**, not a vault. | recommended and accepted |
| D5 | **`dk-api` (platform-api) and `dk-cli` are defunct.** Their capabilities move to dkify and carbon. This promotes D1 from an assumption to a fact and **supersedes D2**: three of US-1's four defects (R-03a, R-03b, R-04a) become dead code to retire rather than bugs to fix, leaving only R-06a — done as dk-alchemy#1795. The capabilities with no home yet (provisioning, preview environments, promotion, adopt/onboard, label sync) are catalogued in **dkify#90** so they are recoverable after the repositories are archived. | owner, 2026-09-10 |
| D6 | **Right credential per surface, behind one CLI** — not one token everywhere. Measured: a Clerk org API key returns `active: false` from OAuth introspection, so gladys (which verifies *by* introspection) can never accept one; and carbon's guard accept-list omits `oauth_token`, so it rejects a human's token. The two surfaces take genuinely disjoint credential classes. Clerk's **M2M machines** feature is adopted for subsystems (CI, the telemetry flush), which is also what carbon#65 has been waiting for. | owner, 2026-09-10 |
| D7 | **One CLI. Every command surface lands in dkify.** dk-api and dk-cli's capabilities move here, not into a second tool; where one needs server-side work the command lives in dkify and calls carbon. D1 and D4 applied consistently. Note this is smaller than it looks for provisioning: `dkify services provision` already creates a database and role idempotently — only the *target* is missing, since it provisions into local docker-compose Postgres rather than the shared CNPG cluster. Genuinely absent: `preview`, `promote`, `adopt`, `onboard`, `labels` (dkify#90). | owner, 2026-09-10 |

## Related

- **dkify#74** — fold dk-cli into dkify. This spec assumes that direction (A1) without
  depending on its completion.
- **dk-mcp#15** — the Clerk introspection fix that prompted this work (R-00).
- **dkify#72** — `dk.secrets.v1`, the declaration mechanism FR-012 generalises.
- **dkify#90** — what `dk-api`/`dk-cli` did that nothing else does yet (D5).
- **`research-addendum-oauth.md`** — the 2026-09-10 measurements behind D5 and D6.

## A note on this table

D5 was cited in prose at `research-addendum-oauth.md:20` for a full day before being
recorded here, and D2 was superseded in that same prose while still reading as current in
this table. A decision that lives only in a research document is one a future session will
not find: **this table is what gets read.**

## Where the evidence lives

`research.md`, measured 2026-09-09. It carries `file:line` for every load-bearing claim so
the audit does not need repeating. Four defects (R-03a, R-03b, R-04a, R-06a) need no design
decision and are US-1.
