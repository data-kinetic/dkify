# Addendum — dk-api and dk-cli are defunct, and what that does to the OAuth story

Measured **2026-09-10**, after the decision that `dk-api` (platform-api) and `dk-cli` are
retired and their capabilities move into dkify. Everything here is a probe result or a
`file:line`, not a plan.

---

## A-01 — What actually exists

| | Status |
|---|---|
| `data-kinetic/dk-cli` | Repo exists, last pushed **2026-05-28**, not archived. Auth surface is two files: `src/dk-cli/src/commands/login.ts`, `src/dk-cli/src/lib/auth.ts`. |
| `platform-api` / `dk-api` | **No repository exists** under `data-kinetic`, `data-kinetic-projects` or `data-kinetic-research`. It was never separately hosted. |

Neither is checked out under `~/Code`.

## A-02 — The decision, and the three defects it deletes

`dk-api` and `dk-cli` are **defunct** (D5 — now recorded in `memory/context.md`, and the
capabilities with no home yet are catalogued in dkify#90). Three of US-1's four defects were in
those two codebases:

- **R-03a** dk-cli's `chmodSync` imported and never called
- **R-03b** dk-cli's `isTokenExpired()` defined, imported, never called
- **R-04a** platform-api's revoke deleting `dk:token:<hash>` but not `dk:refresh:<hash>`

These are no longer defects to fix. They are **dead code to retire**. US-1 collapses to
its fourth item, R-06a (the tracked `kubeconfig`), which is done — dk-alchemy#1795.

This also promotes A1 from an assumption to a fact. The spec said it "assumes dkify is
the prime CLI without depending on its completion" (`spec.md:296-297`); there is now no
other CLI. And it **supersedes A2**: platform-api's token layer was "deferred until the
CLI merge" (`spec.md:298-300`). There is no merge. It is retired.

## A-03 — The capability that dies with platform-api

dk-cli's `login` is a **device-code flow**, but not against Clerk. It is against
platform-api:

```
POST /dk/v1/auth/device-code        -> device_code, user_code, verification_uri, expires_in, interval
POST /dk/v1/auth/device-code/poll   -> token, user, role, expires_at, refresh_token
POST /dk/v1/auth/revoke             (logout, best-effort)
```

platform-api held the Clerk session and minted its own opaque `dk_clerk_*`. The device
flow was **its** invention, layered over Clerk — which matters, because:

## A-04 — Clerk does not support the device grant. Measured.

`https://clerk.datakinetic.com/.well-known/oauth-authorization-server` → 200:

```
grant_types_supported          : ['authorization_code', 'refresh_token']
code_challenge_methods_supported: ['S256']
authorization_endpoint         : https://clerk.datakinetic.com/oauth/authorize
token_endpoint                 : https://clerk.datakinetic.com/oauth/token
revocation_endpoint            : https://clerk.datakinetic.com/oauth/token/revoke
introspection_endpoint         : https://clerk.datakinetic.com/oauth/token_info
userinfo_endpoint              : https://clerk.datakinetic.com/oauth/userinfo
scopes_supported               : openid, profile, email, public_metadata,
                                 private_metadata, offline_access, user:org:read
```

**There is no `device_authorization_endpoint`, and `urn:ietf:params:oauth:grant-type:device_code`
is not in `grant_types_supported`.**

So the device flow cannot be ported. It was only ever possible because a server stood
between the CLI and Clerk, and that server is gone. Migrating it means **replacing** it,
not moving it.

## A-05 — What replaces it

**Authorization code + PKCE (S256) on a loopback redirect** — RFC 8252, the standard
flow for a native app on a machine with a browser. Clerk supports it, and this session
already drove it by hand against `clerk.datakinetic.com` for gladys, so it is not
theoretical here.

What the discovery document gives us, mapped to the spec:

| Endpoint / scope | What it settles |
|---|---|
| `code_challenge_methods_supported: S256` | A public client with no secret. Correct for a CLI — a secret shipped in a binary is not a secret. |
| `offline_access` | Refresh tokens, so **FR-004/SC-005** (refresh before the call) becomes possible at all. |
| `revocation_endpoint` | **FR-006/SC-004** — logout revokes server-side, against the issuer. platform-api's R-04a orphaned refresh keys precisely because it was doing this itself. |
| `userinfo_endpoint` | Populates `subject` and the verified `email` — the claim gladys's roster joins on. |
| `user:org:read` | Org membership, which replaces platform-api's invented `role`. |

`expires_in` on the token response answers **RQ-1** for this credential class and closes
US-3's `expires_at`-never-populated gap: an OAuth token states its lifetime, so there is
no longer a need to distinguish "no expiry recorded" from "does not expire" for tokens
obtained this way. A raw Clerk **org API key** pasted with `--api-key` is a different
class and RQ-1 remains open for it.

## A-06 — The one thing that needs a human

A **dkify OAuth client must be registered in the Clerk dashboard** to get a `client_id`,
with the loopback redirect allowed. Two things this session already learned about that
dashboard, both the hard way:

- The **`openid` scope is rejected** by the existing application, which carries
  `email profile user:org:read`. Discovery lists what the *server* supports, not what a
  given client is *permitted*. Do not copy the scope list out of the discovery document.
- The dashboard has an **"Unsaved changes / Save"** bar. Adding a redirect URI does not
  persist until it is pressed.

This is the same class of blocker as carbon#65 — work that stops on a human with a
browser — and it should be tracked as such rather than discovered mid-implementation.

## A-07 — What does NOT come across

- The opaque `dk_clerk_*` token format. It existed because platform-api minted it. dkify
  holds the Clerk token itself.
- The `role` field (`admin | developer | readonly`). Roles come from Clerk org
  membership via `user:org:read`, not from a platform's own table.
- The `X-DK-Role` header override, double-gated on `debug AND environment == development`
  (`research.md:92-94`). It was a role-escalation primitive one config flag from being
  live, and it retires with the service that had it. It must not be reimplemented.
- Redis token/refresh hash storage. dkify's store is a 0600 file, and a keyring where one
  exists (FR-008).
