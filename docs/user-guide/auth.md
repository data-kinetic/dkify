# Authentication

Local authoring and execution work without a credential. Hosted mesh, run sync,
feature publication and fleet session operations use an explicitly bound Carbon profile.
OTLP uses a separate Basic-auth credential.

## Adopt a checkout

Choose local-only or hosted operation explicitly. Local-only setup needs no Carbon
credentials, browser login, or MCP service: use `dkify init` for a new project,
then author and run locally. For an existing `.dk/` checkout, run
`dkify upgrade --check`, review the proposed scaffold changes, then `dkify upgrade`.
Do not use `--adopt` as a login step: it trusts the current rendered scaffold as
canonical input.

For hosted MCP access:

```bash
dkify auth login --profile mcp
dkify connect mcp --profile mcp --harness codex --write
```

Choose `claude-code`, `claude-desktop`, `codex` or `goose` for `--harness`.
Claude Code emits a command that fetches the selected profile's token when run;
the other targets use their own global MCP config files. `connect mcp` withholds
token-bearing blocks unless you request `--show-token` or `--write`.
`auth mcp <target>` prints the requested block by default. Existing configuration
files are preserved; merge a reviewed block manually when one already exists.
The default server name is `dkify`. `connect gladys` remains a hidden compatibility alias. The deployed
host URL and OAuth application have not been renamed; the browser may still show
the existing application's name. `DKIFY_OAUTH_CLIENT_ID` selects an explicitly
provisioned replacement client; do not use an invented client ID.

For the hosted mesh and Fleet (DK-OS), log in to a separate org/API-bound profile
(browser OAuth or an org API key accepted by that deployment). `auth login` and
`auth status --check` verify the credential with DK-OS `GET /v1/session`. An org API
key must name its org there, so set `DK_ORG_SLUG` for one. Set `mesh.profile` in
`.dk/config.yaml` to that profile before `dkify mesh init --mode on-http`, which
stores the DK-OS org slug (see [mesh.md](mesh.md)), then
`dkify mesh enroll --repository <repository-uuid>`; add `--project <project-uuid>`
when repository project selection is ambiguous. Check `dkify mesh check` and
`dkify doctor` afterward. Enrollment links this checkout; it does not start a
worker. `dkify worker start` is a separate opt-in action.

MCP connection is optional for Carbon enrollment and local execution. Login,
MCP connectivity, scaffold currency, Fleet membership and worker readiness are
separate states; success in one does not assert the others.

## Logging in

```bash
dkify auth login
```

Opens your **browser** by default — an OAuth 2.0 authorization-code flow with PKCE
against Clerk. A loopback listener receives the callback, exchanges the code for a token
set, and stores it. The token set carries an expiry and a refresh token.

Headless? Pass an **org API key** instead:

```bash
dkify auth login --api-key --api-base https://api.datakinetic.com
```

`--token` is an alias that implies `--api-key` for scripted use. The API-key path is the
CI/Carbon path. It does not create an OAuth refresh session, and the default MCP
host rejects org API keys because it uses OAuth introspection. Keep MCP and Carbon
credentials in separate profiles. Key expiry and revocation are controlled by the issuer.

## The organization id

You rarely pass one. `login` resolves it in this order, and prints which rung answered:

| | source | when it applies |
|---|---|---|
| 1 | `--org` | an explicit instruction outranks anything inferred |
| 2 | `DK_ORG_ID` | CI, which can now supply a token *and* the org it belongs to |
| 3 | the last login on this machine | the common case — you answered once already |
| 4 | the `org_id` claim from `/oauth/userinfo` | a new machine, via the `user:org:read` grant |
| 5 | a prompt | nothing above had an answer, so the question is a real one |

The CLI does not yet list all organization memberships. On a first login without
an organization claim, supply the verified `org_...` ID from Carbon or respond to
the prompt. An organization picker requires a supported membership API; dkify
does not infer membership from an unverified token.

Rung 3 outranks rung 4 deliberately: the stored value is the one your mesh already works
against, and predictability for a returning user beats the issuer's idea of their currently
active organization. `--org` overrides both when you genuinely mean to switch.

This used to be an unconditional prompt on both paths, which made `login` impossible to run
unattended and — on the browser path — stopped to ask *after* the token exchange had already
succeeded.

## Where it is stored

An available OS keyring holds the complete credential record; `~/.dk/credentials.json`
contains only its locator. When no usable keyring is available, credentials use an
atomically replaced mode-0600 file. `auth status` reports which backend is in use.
`DK_CREDENTIAL_STORE=auto|keyring|file` selects it explicitly; `DK_CREDENTIALS`
selects a custom path and defaults to secure-file storage. A locked existing keyring
never silently becomes an empty file store.

The secure-file format is:

**Never under `.dk/` in a repository.** Everything there is designed to be committed, and
a token in it is one `git add -A` from being published. `.gitignore` is not a security
boundary — it is a default.

```json
{
  "version": 1,
  "profiles": {
    "default": {
      "org_id": "org_xxxxx",
      "token": "…",
      "api_base": "https://api.datakinetic.com",
      "subject": "user_xxxxx"
    }
  }
}
```

An OAuth sign-in additionally stores refresh material under an `oauth.default` key in the
same credential record, so the token can be refreshed at the point of use and revoked on logout.

## Checking it

```bash
dkify auth status
```

Prints the org, the API base, the subject, the expiry, and the **last four characters**
of the token — never the token, and never the refresh token. The usual reason to run this
is to paste the output into a bug report.

`status` reads local state and reports storage provenance. Use `dkify auth status --check`
to additionally probe the API.

## CI and headless

These environment variables override only the profile named by `DK_PROFILE`
(default `default`). Explicit other profiles keep their stored credentials:

| | |
|---|---|
| `DK_API_TOKEN` | a Clerk API key |
| `DK_ORG_ID` | the organization |
| `DK_API_BASE` | defaults to `https://api.datakinetic.com` |
| `DK_PROFILE` | environment credential profile; defaults to `default` |

Environment wins so a CI job, a container, or a one-off `DK_API_TOKEN=… dkify …` does not
have to disturb your own login.

```yaml
- name: Publish mesh status
  env:
    DK_API_TOKEN: ${{ secrets.DK_API_TOKEN }}
    DK_ORG_ID: ${{ secrets.DK_ORG_ID }}
  run: dkify mesh publish --notes "built ${{ github.sha }}"
```

**Footgun warning:** because env beats the stored profile, a stray `DK_API_TOKEN` in your
environment silently overrides whatever you signed in with. `dkify auth login` prints a
warning when it detects this, so a mismatch is visible at sign-in time rather than as a
mysterious 403 later.

## Getting a token

For the **OAuth path** (humans): nothing to fetch — `dkify auth login` opens the browser
and you authenticate with your Data Kinetic identity in Clerk.

For the **API-key path** (CI/headless): a Clerk API key for the organization, from the
Carbon dashboard. The API supports both: *"Clerk session token, or a Clerk API key for
headless callers"* (`api.datakinetic.com/docs`).

## Logging out

```bash
dkify auth logout
```

Revokes the token at the issuer (when it was an OAuth sign-in) and removes the profile
from the credential store. Pass `--no-revoke` to remove only local access/refresh
material when the issuer is unreachable. Other profiles and unrelated imported
Doppler/settings material are preserved.

## Profiles

Use `--profile` on auth and hosted operations to select an organization and API binding:

```bash
dkify auth login --profile client-a --org org_aaa
dkify auth status --profile client-a
```

## What a leaked token can do

Carbon checks organization membership and role on every scoped route. Machine API keys
also require explicit Carbon scopes, such as `carbon:mesh:read` or
`carbon:mesh:write`. A selected profile must match the requested organization and API
destination; changing profiles cannot retarget queued operations.

`dkify doctor` reports (`DK050`) if anything token-shaped appears in a git-tracked file.
The check is deliberately narrow — a broad pattern over a repo carrying finance templates
matches account numbers constantly, and a check that cries wolf is one people learn to
skip.

See [the credential storage contract](../../contracts/credential-storage.md) for
storage, fallback and profile-binding behavior.

### Short-lived GitHub grants from Carbon

`dkify auth github issue --repository <Carbon-repository-UUID> --org <org> --profile <profile> --api-base <origin>`
asks Carbon for `contents:read` access to that one repository. Add `--contents write`
or `--pull-requests read|write` only when that operation needs it. Carbon requires
an organization admin or the explicit `carbon:credentials:issue` machine scope.

The grant is stored in the existing OS keyring or secure-file fallback; the issue
result contains its ID, actual provider expiry and narrowed permissions, never its
token. `dkify auth github token <grant-ID> --org <org> --profile <profile> --api-base <origin>`
is the explicit stdout handoff for a consuming process. `status` reads broker audit
and expiry, and `revoke` submits the saved original token before removing it from
local storage. Use the same organization, origin and profile for every operation.
A lost issue response is unconfirmed and is never retried automatically. A lost
explicit `revoke` response retains the token so the same grant can be retried safely.

`auth logout` attempts GitHub grant revocation before revoking the OAuth session,
then removes every locally usable grant token for that profile. Local removal also
occurs when Carbon is unavailable or `--no-revoke` is selected. Grant IDs, provider
expiry and uncertain revocation evidence remain; logout does not claim that an
unconfirmed grant was revoked remotely. A different actor logging into the same
profile cannot recover the previous actor's grant. Grants are bound to the verified
OAuth subject, or to the issuing credential when no verified subject is available;
historical grants without that binding require fresh issuance before token handoff.

These are GitHub installation grants with the provider's actual lifetime (normally
about one hour), not a claimed shorter lease. No production credential is issued
as part of tests or baseline certification.
