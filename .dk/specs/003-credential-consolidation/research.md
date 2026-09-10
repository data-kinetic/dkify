# Research — credential consolidation

Everything here was measured on **2026-09-09** by reading the four repositories and probing
live endpoints. No secret value is reproduced; prefixes were matched only to classify a
credential's kind. Where a claim is load-bearing it carries a `file:line`.

---

## R-00 — What prompted this

Gladys's remote surface, published at `gladys.datakinetic.com`, **authenticated nobody for a
day** while passing every check anyone ran.

`surfaces/identity.py:103` (dk-mcp) built `ClerkTokenVerifier(domain=…)` and nothing else.
The verifier's own docstring says `client_id` and `client_secret` are *"used for introspection
endpoint authentication"* — Clerk's introspection endpoint is client-authenticated (RFC 7662
§2.1). Unauthenticated, it answers with no `active` field; the verifier reads that as
not-active; every token is refused.

Measured with a genuine Clerk token for `nick@datakinetic.com`:

| probe | result |
|---|---|
| `POST /oauth/token_info`, no client auth | `active: None` |
| `POST /oauth/token_info`, with client auth | `active: True`, `sub: user_36sab…` |
| `GET /oauth/userinfo` | `email: nick@datakinetic.com`, `verified: True` |
| `POST https://gladys.datakinetic.com/mcp` with that token | **401 `invalid_token`** |

**The lesson that generalises, and the reason for FR-013:** the only external check anybody
runs is *"an unauthenticated request gets 401"*, and a verifier that rejects everything passes
it perfectly. **Fail-closed and broken are the same shape from outside.** Fixed in dk-mcp
PR #15.

---

## R-01 — Three Clerk instances

| # | Instance | Where | Kind |
|---|---|---|---|
| 1 | `clerk.datakinetic.com` | carbon `packages/security/middleware.ts:42,49`; `platform-api/config.py:39-41`; dk-mcp `CLERK_DOMAIN` | Production. Serves **three different integration styles**. |
| 2 | `*.clerk.accounts.dev` | carbon `packages/security/middleware.ts:41,48,58` | Dev instance(s), **allowed in the shipped production CSP**. |
| 3 | `clerk.verity.preview.behaviorlabs.ai` (instance `dxbedvqmpnn8`) | dk-alchemy `docs/audits/network-flatten-rebuild-2026-07-24.md:74-76` | Separate application. **Deliberate — not consolidation scope (A3).** |

No client or application id is checked into any repository.

## R-02 — Three incompatible integration styles on instance #1

| Plane | Who → who | Mechanism |
|---|---|---|
| A | dkify → `api.datakinetic.com` | Raw **Clerk org-scoped API key** as bearer |
| B | dk-cli → `dk.datakinetic.com` | **Clerk OAuth device code** → platform-minted opaque `dk_clerk_*` |
| C | carbon app + API | `@clerk/nextjs` + `@clerk/backend`, session tokens and API keys |
| D | MCP clients → gladys | **Clerk token introspection** + roster join on the verified `email` claim |

These do not share a token format. A credential that works for one plane is meaningless to
another. That is the consolidation problem in one line.

---

## R-03 — Two CLIs, one directory, two formats

| | dkify | dk-cli |
|---|---|---|
| Path | `~/.dk/credentials.json` | `~/.dk/config.yaml` |
| Mode | **0600**, `chmod` after write — `auth.py:183-185` | `writeFileSync(…, {mode: 0o600})` — **create-only** |
| Holds | Clerk API key, org, api_base, OTLP basic pair | `dk_clerk_*`, `dk_*` api key, refresh token, role, **`doppler_token`** |
| Expiry | field exists, `login` never populates it | stored, and **never proactively checked** |

**Defect R-03a.** dk-cli's `config.ts` imports `chmodSync` and never calls it. `mode` in
`writeFileSync` applies only when the file is *created*, so a pre-existing file keeps its
original permissions across every write. One line fixes it.

**Defect R-03b.** dk-cli's `isTokenExpired()` is defined in `lib/auth.ts`, imported in
`lib/api-client.ts`, and called nowhere. Every expiry costs a wasted 401 round-trip.

**Honest note on dkify's own store:** it writes then chmods, leaving a sub-millisecond
umask-mode window. Gladys's file vault does it correctly — chmod the temp file, then rename.
That is the reference pattern for NFR-002.

---

## R-04 — platform-api's token layer (out of scope, A2 — recorded, not redesigned)

- Token and refresh storage is **SHA-256 hash-only** in Redis with a 24 h TTL. Correct.
- **Defect R-04a.** Revoke deletes `dk:token:<hash>` but **not** the reverse
  `dk:refresh:<hash>` key, so a logged-out session's refresh token stays live for up to 24 h.
- **Defect R-04b.** The in-memory fallback used when Redis is down enforces **no TTL** — a
  token issued during an outage survives until process restart. The service-account store is
  in-memory too, so those tokens do not survive a restart and are not shared across replicas.
- The Clerk access token is written **cleartext** into the device-code Redis hash (600 s TTL)
  — the one unhashed value in an otherwise hash-only module.
- An `X-DK-Role` header override exists, double-gated on `debug AND environment ==
  development`. Correctly gated, but it is a role-escalation primitive one config flag away.

---

## R-05 — Carbon: strong tenancy, no cryptography, and a stated principle

**For brokering:**
- Clerk org-scoped API keys verified server-side and mapped to a tenant, accepting
  `session_token | api_key | oauth_token | m2m_token`.
- RLS is enforced **in the database**: every tenant table carries `ENABLE + FORCE +
  org_isolation` in the same migration, with a CI test that reflects over
  `information_schema` and fails the build otherwise.
- An **append-only audit ledger** already exists at the DB level, with hardened attribution —
  a client-supplied `X-Tenant-Id` is ignored as a spoof vector, and writes are never
  attributed to `system`.
- dkify **already points at carbon**: `DEFAULT_API_BASE = "https://api.datakinetic.com"`, and
  the mesh and harness clients already send a Clerk bearer to org-scoped routes.

**Against storing:**
- **Zero cryptographic primitives.** No `createCipheriv`, KMS, sodium or `jose` anywhere in
  `apps/` or `packages/`.
- Carbon has **twice deliberately removed at-rest secret storage**, with the reasoning in the
  schema: *"installation tokens are minted per-run… Persisting them created an at-rest secret
  with no benefit and no revocation path. The previous comment on this field claimed
  'Encrypted' even though nothing in the codebase ever encrypted it."*
- **The one secret-shaped column still lies.** `Repository.webhookSecret` is annotated
  `// Encrypted` and is written as plaintext hex. (US-6 gate 3.)
- **RLS is unverified in production.** CNPG runs `enableSuperuserAccess: true`, RLS is inert
  for a BYPASSRLS role, the pod's actual role is held in Doppler and invisible from the repo,
  and `/health/rls` is **log-only** — recorded returning `unknown` in production. (US-6 gate 1.)
- A **deliberate RLS bypass connection** exists in-process for the GitHub webhook path, and
  falls back to the main `DATABASE_URL` with only a warning when unset. (US-6 gate 2.)
- Carbon is a **product**, not a platform service. Making it a hard dependency of the
  toolchain inverts the layering.
- **It does not dogfood the surface in question** — carbon hosts the mesh and runs its own
  config in git mode.

**Existing broker behaviour to extend (FR-009):** carbon already mints scope-narrowed,
short-lived GitHub credentials held in memory only, keyed by installation and scope, with
`contents:read` for clone/pull and `contents:write` for push. Its own credential audit
trail, however, is currently a `console.log` with a comment saying a real one would go here.

---

## R-06 — Store census

| Store | Locator | Mode |
|---|---|---|
| dkify credentials | `~/.dk/credentials.json` | 0600 ✅ verified |
| dk-cli config | `~/.dk/config.yaml` | 0600 **on create only** ⚠️ |
| gladys vault | `<repo>/.dk/integrations/gladys/vault.json` | 0600 ✅ chmod-before-rename |
| Repo dotenv | `<repo>/.env.local` | 0600 ✅ |
| Doppler | multiple projects, **two workspaces** | — |
| k8s Secrets | via `DopplerSecret`; bootstrap `doppler-token-secret` per namespace | base64, not encryption |
| Redis | `dk:token:` / `dk:refresh:` / `dk:device_code:` | hashes ✅ + one cleartext value ⚠️ |
| Process memory | platform-api token + service-account stores | **no TTL** ⚠️ |
| GitHub Actions | `secrets.*` | — |
| **OS keyring** | — | **not used anywhere** |

**Defect R-06a.** dk-alchemy's `kubeconfig` is **git-tracked at mode 0644** and contains
`client-key-data` — a client private key. Mitigating: it is a local k3d dev cluster, not
production k3s. It still must leave the index.

**Defect R-06b.** The cluster's root of trust, `doppler-token-secret`, is propagated between
~19 namespaces by `kubectl get secret | sed | kubectl apply`, with no rotation automation in
the repository.

**Blast radius.** dk-mcp's `.env.local` holds a production `CLERK_SECRET_KEY` and publishable
key, though gladys reads only `CLERK_DOMAIN` and declares neither.

---

## R-07 — Other identity providers

GitHub App (private key + per-run installation tokens), GitHub OAuth (user), GitHub webhooks
(HMAC-SHA256), Plane (workspace PAT + an unwired OAuth app + webhook HMAC), Liveblocks
(server-minted, room ACL scoped to `${orgId}:*`), Supabase, HubSpot, Plaid, QuickBooks,
Google (remote MCP OAuth), Coolify, GHCR, plus assorted API keys. **No mTLS anywhere.**

Three of these already do the right thing and are worth copying rather than re-deriving:
per-run scope-narrowed GitHub tokens; Plane's `WorkspacePat.invalidate()`, which re-reads the
environment on 401 so a rotated PAT does not need a restart; and carbon's redaction layer,
which scrubs `sk-`, `gh[opsu]_`, `github_pat_`, `AKIA/ASIA`, Bearer/Basic and
`//user:pass@host` out of foreign process output before it reaches a log.

---

## R-08 — Prior art already in dkify

`dk.secrets.v1` (dkify #72, merged 2026-09-09) already provides declaration with provenance:
`status` / `check` / `init` / `sync`, a `provider:` field, `targets: [local|deploy]`, and
names-only reporting. FR-012 generalises its `provider:`; it does not invent the mechanism.

Its `targets` field exists because building it nearly caused the failure it was built to
prevent: syncing a deployed `DATABASE_URL` naming a compose service onto a laptop would have
pointed the local surface at a database that was not there.

---

## Open questions

- **RQ-1** Does Clerk issue org API keys with expiries? FR-003 must distinguish "no expiry
  recorded" from "does not expire", and only the issuer can settle which this is.
- **RQ-2** Which OS keyring backends must be supported for FR-008 — macOS Keychain is
  necessary; is libsecret, or Windows Credential Manager?
- **RQ-3** Is a Clerk webhook configured in the dashboard? `CLERK_WEBHOOK_SECRET` is validated
  in carbon's key schema and **no handler exists** — either a webhook is silently 404ing or
  the secret is vestigial.
- **RQ-4** `CLERK_AUTHORIZED_PARTIES` is a hard startup dependency of carbon's API guard and
  appears in no `.env.example` and no `turbo.json` env list. Where is it actually set?
