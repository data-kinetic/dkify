# Feature: credential-consolidation

## Summary

Authentication and secret handling across Data Kinetic is spread over **three Clerk
instances, three incompatible Clerk integration styles, two CLIs writing different formats
into the same directory, and ten-plus credential stores** — with no single answer to "am I
logged in", "where did this value come from", or "how do I revoke it".

This feature makes **dkify the one client credential surface**. It keeps credentials local
by default, because a harness that cannot authenticate while the platform is down is worse
than one that owns a file; and it makes **carbon the broker of short-lived, org-scoped
credentials** rather than a store of long-lived ones — extending what carbon already does
for GitHub tokens instead of reversing the principle it has twice deleted code to uphold.

It also fixes four concrete defects that need no architecture decision at all, and which
should land before anything else in this spec.

**Source:** the 2026-09-09 audit recorded in this directory's `research.md`, prompted by
finding that Gladys's remote surface authenticated **nobody** for a day while passing every
external check.

---

## User Scenarios & Testing

### US-1: A leaked private key and three silent auth defects are closed (P1)

**As a** platform owner,
**I want** the four defects that need no design decision fixed first,
**so that** the architecture work is not sitting on top of live problems.

**Acceptance Scenarios:**

```gherkin
Given dk-alchemy's git index
When I list tracked files
Then `kubeconfig` is absent, and any replacement is a template carrying no client-key-data

Given a dk-cli config file that already exists with permissive permissions
When any command writes to it
Then the file ends at mode 0600
  because writeFileSync's `mode` applies only on create, and chmodSync must follow the write

Given a user who has logged out of platform-api
When their refresh token is presented
Then it is rejected
  because revoke deletes the reverse `dk:refresh:<hash>` key as well as `dk:token:<hash>`

Given a stored credential whose `expires_at` has passed
When a command runs
Then the client refreshes before the call rather than spending a 401 to discover it
```

**Edge Cases:**
- The k3d kubeconfig is a *local dev* cluster, not production k3s. It is still a client
  private key committed at mode 0644 and must be removed from the index; whether history is
  rewritten is a separate call.
- `isTokenExpired()` already exists in dk-cli and is imported but never called. The fix is
  wiring, not new logic.

### US-2: One credential file, one answer to "who am I" (P1)

**As a** developer with both CLIs installed,
**I want** `dkify auth status` and `dk whoami` to agree,
**so that** "am I logged in" has one answer.

**Acceptance Scenarios:**

```gherkin
Given a machine with a stored credential
When I ask either CLI who I am
Then both read the same file and report the same subject, org and source

Given no credential anywhere
When I ask either CLI who I am
Then both report not-logged-in and name the same command to fix it
```

**Edge Cases:**
- `~/.dk/credentials.json` (dkify, 0600, chmod-after-write) and `~/.dk/config.yaml`
  (dk-cli, create-only mode, plus a `doppler_token` field) exist today with different
  schemas. dkify's is the survivor — **dkify is the prime CLI**.
- dk-cli's file also holds a Doppler service token. Migration must not drop it.

### US-3: A credential says where it came from and when it dies (P1)

**As a** developer debugging an auth failure,
**I want** the tool to tell me the source and the expiry,
**so that** I am not guessing between "revoked", "expired" and "wrong org".

**Acceptance Scenarios:**

```gherkin
Given a credential from the process environment and one in the file
When I run `dkify auth status`
Then it names which one won

Given a credential with no recorded expiry
When I run `dkify auth status`
Then it says so plainly rather than letting a null read as "not expired"

Given a rejected credential
When the rejection is a 401
Then the message says the credential was rejected and names `auth login`
  and a 403 says the credential is valid but not scoped to the org
```

**Edge Cases:**
- `dkify auth login` has never populated `expires_at`, so the existing expiry check has
  never fired for any credential it created. Populating it is part of this story.
- Clerk org API keys may genuinely have no expiry. "No expiry recorded" and "does not
  expire" are different statements and must not be collapsed.

### US-4: Standalone works with no platform (P1)

**As a** developer offline, or on a machine that will never reach carbon,
**I want** dkify to authenticate and hold credentials locally,
**so that** the harness is usable without the platform.

**Acceptance Scenarios:**

```gherkin
Given no network
When I run any dkify command that needs a stored credential
Then it uses the local store and does not attempt a platform call

Given an OS keyring is available
When a credential is stored
Then it goes to the keyring, and the file store is the documented fallback

Given no keyring
When a credential is stored
Then it goes to a 0600 file and the tool says which store it used
```

**Edge Cases:**
- No OS keyring integration exists in any repo today. Headless Linux and CI have no keyring;
  the file path must stay first-class, not a degraded mode.
- The store in use must be visible in `status` — a silent fallback is how "it works on my
  machine" starts.

### US-5: Carbon brokers short-lived credentials; it does not become a vault (P2)

**As a** platform owner,
**I want** carbon to mint scoped, expiring credentials for an org,
**so that** we get central policy and audit without creating a new at-rest secret store.

**Acceptance Scenarios:**

```gherkin
Given an org-scoped Clerk credential
When a tool asks carbon for access to a third-party system
Then it receives a short-lived, scope-narrowed credential
And the grant is written to the append-only audit ledger with the requesting principal

Given a long-lived third-party secret
When anyone proposes storing it in carbon's database
Then the proposal is refused until the three gates in US-6 are met
```

**Edge Cases:**
- Carbon has **twice deliberately removed** at-rest secret storage, with the reasoning in the
  schema. This story extends its existing broker behaviour and does not reverse that.
- Carbon has no cryptographic primitives at all. Brokering needs none; storing would.

### US-6: Carbon's tenant boundary is proven before it holds anything sensitive (P1)

**As a** platform owner,
**I want** the isolation carbon claims to be demonstrated in production,
**so that** we are not putting credentials behind an untested boundary.

**Acceptance Scenarios:**

```gherkin
Given the production carbon-api
When I read /health/rls
Then it reports `enforced`, not `unknown`
And the check refuses to start the service on a non-enforcing role, rather than logging

Given the GitHub webhook path
When it connects to the database
Then it uses a dedicated system role, not a warned-about fallback to the tenant-agnostic URL

Given the Repository model
When a column is labelled as encrypted
Then it is encrypted, or the label is removed
```

**Edge Cases:**
- CNPG runs with `enableSuperuserAccess: true` and RLS is inert for a BYPASSRLS role; which
  role the pod uses is held in Doppler and not visible from the repo.
- These three gates block US-5's *storage* ambitions, not its *brokering*.

### US-7: One place declares every credential a project uses (P2)

**As a** developer joining a repo,
**I want** one file that says which credentials exist, who consumes them and where they live,
**so that** nothing is bound-but-undeclared.

**Acceptance Scenarios:**

```gherkin
Given a project with a credential bound but not declared
When I run `dkify secrets check`
Then it is reported

Given a credential declared for `deploy` only
When I sync to a local machine
Then it is skipped, and the tool says which target it skipped it for
```

**Edge Cases:**
- `dk.secrets.v1` already exists and does this (`status`/`check`/`init`/`sync`, provenance,
  `targets`). This story generalises its `provider:` field, it does not invent the mechanism.

---

## Requirements

### Functional Requirements

- **FR-001** dkify MUST be the single client credential surface. dk-cli MUST read the same
  store rather than maintaining its own (see dkify#74 for the wider CLI merge).
- **FR-002** Exactly one credential file format MUST exist for CLI credentials, at
  `~/.dk/credentials.json`, mode 0600, with the mode applied so no permissive window exists.
- **FR-003** A stored credential MUST record its source and, where the issuer provides one,
  its expiry. A credential with no recorded expiry MUST be reported as such rather than as
  unexpired.
- **FR-004** A client MUST check expiry before a call rather than discovering it via a 401.
- **FR-005** 401 and 403 MUST be reported as distinct findings: rejected credential versus
  valid-but-unscoped.
- **FR-006** Logout MUST revoke server-side where the issuer supports it, and MUST invalidate
  every derived credential — including refresh tokens.
- **FR-007** dkify MUST function with no platform reachable. No credential operation may
  require carbon.
- **FR-008** Where an OS keyring is available dkify SHOULD use it, with the 0600 file as a
  first-class fallback. The store in use MUST be visible in `status`.
- **FR-009** Carbon MUST NOT become a store of long-lived third-party secrets. It MAY broker
  short-lived, scope-narrowed, org-scoped credentials.
- **FR-010** Every credential carbon brokers MUST be written to the append-only audit ledger
  with the requesting principal — never `system`.
- **FR-011** Doppler remains the root of trust for deployed secrets. The `doppler-token-secret`
  bootstrap MUST have a rotation procedure in the repository, not only in a runbook.
- **FR-012** `dk.secrets.v1`'s `provider:` field MUST support at least `doppler`, `keyring`
  and `carbon`, so the store is a declaration rather than an assumption.
- **FR-013** A verifier or guard that authenticates callers MUST have a test asserting its
  credential is actually supplied. Black-box "a stranger gets 401" is not sufficient evidence.

### Non-Functional Requirements

- **NFR-001** No credential value may be printed, logged or placed in an error message.
  Names, sources and expiries only.
- **NFR-002** Any file holding a credential is created at, or immediately moved to, mode
  0600. The gladys vault's chmod-temp-then-rename is the reference pattern; write-then-chmod
  leaves a window.
- **NFR-003** Credential handling changes must not require a network call in the test suite.

### Key Entities

- **Credential** — a bearer value plus its subject, org, source, issuer and expiry. Never
  serialised into a log or an error.
- **Store** — where a credential rests: OS keyring, 0600 file, environment, Doppler, or a
  broker. Named in `dk.secrets.v1`'s `provider:`.
- **Broker** — carbon. Mints short-lived scoped credentials against an org-scoped Clerk
  principal and records the grant. Holds nothing long-lived.
- **Declaration** — a `dk.secrets.v1` row: name, secret flag, consumers, targets, reason.

---

## Success Criteria

- **SC-001** `dkify auth status` and `dk whoami` report the same subject, org and source on a
  machine with one credential, and both report not-logged-in on a machine with none.
- **SC-002** No tracked file in any Data Kinetic repository contains a private key or a
  credential value.
- **SC-003** Every file written by any DK tool that holds a credential is mode 0600,
  verified by a test that pre-creates the file at 0644 and asserts the mode afterwards.
- **SC-004** A logged-out session cannot refresh: presenting its refresh token is rejected.
- **SC-005** An expired credential is refreshed before the call, and no command spends a 401
  to discover expiry.
- **SC-006** Every dkify credential command completes with no network reachable.
- **SC-007** Production `/health/rls` reports `enforced`, and a non-enforcing role prevents
  startup rather than emitting a log line.
- **SC-008** Every credential carbon brokers appears in the audit ledger attributed to a real
  principal, and none is attributed to `system`.
- **SC-009** `dkify secrets check` reports zero bound-but-undeclared credentials in every
  repository that has adopted `dk.secrets.v1`.
- **SC-010** Each authenticating surface has a test that fails when its verifier is
  constructed without its credential.

---

## Assumptions

- **A1** **dkify is the prime CLI.** dk-cli's client surface folds into it (dkify#74); this
  spec assumes that direction without depending on its completion.
- **A2** **platform-api's `dk_clerk_*` token layer is out of scope** and stays as it is until
  the CLI merge. Its defects are recorded in US-1 and `research.md` and are fixed in place,
  not redesigned here.
- **A3** **Verity's separate Clerk tenant is deliberate.** `clerk.verity.preview.behaviorlabs.ai`
  is a distinct application by design and is not consolidation scope.
- **A4** Doppler remains the deployed root of trust. This feature does not replace it.
- **A5** Carbon's product cadence (staging soak, PR-pinned prod promotion) is acceptable for a
  broker but would not be acceptable for a store the toolchain cannot start without — which is
  part of why FR-007 requires local operation.
- **A6** Clerk remains the identity provider for people and machines. The three integration
  styles are a consequence of history, not of three requirements.

---

## Out of Scope

- Redesigning platform-api's device-code flow or its token minting (A2).
- Consolidating the Verity Clerk tenant (A3).
- Replacing Doppler.
- Building a general-purpose secrets manager. Where a real vault is needed, adopt one; do not
  grow one inside a product service.

---

## Clarifications

**Q: Should dkify store credentials locally, or delegate to carbon?**
**A: Both, with local as the floor.** Local is required (FR-007) so standalone and offline
work. Carbon is the broker for org-scoped, short-lived credentials (FR-009). The two are not
alternatives: the local store holds the credential that authenticates *to* the broker.

**Q: Why not make carbon the vault, given it has Clerk orgs, RLS and an audit ledger?**
**A: Because it has no cryptography, and because it has twice deleted at-rest secret storage
on purpose.** The tenant machinery is genuinely strong and is the argument *for* brokering.
Storing would require envelope encryption, a master key, rotation and key-versioned
decryption — none of which exist — and the master key would live in Doppler anyway. It would
also invert the layering: a product outage would become a toolchain outage.

**Q: Why is US-6 a P1 when US-5 is a P2?**
**A: Because the gates are cheap and the ordering is the point.** Proving the tenant boundary
is worth doing whether or not carbon ever brokers a credential — and doing it afterwards is
how you find out the boundary never held.
