# Authentication

Everything dkify does locally works without a credential. You need one only for the two
things that leave your machine: the **hosted mesh** and **telemetry**.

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
CI story, not the default: an org API key has no lifetime and cannot refresh or revoke,
so it should never be what a human signs in with.

## The organization id

You rarely pass one. `login` resolves it in this order, and prints which rung answered:

| | source | when it applies |
|---|---|---|
| 1 | `--org` | an explicit instruction outranks anything inferred |
| 2 | `DK_ORG_ID` | CI, which can now supply a token *and* the org it belongs to |
| 3 | the last login on this machine | the common case — you answered once already |
| 4 | the `org_id` claim from `/oauth/userinfo` | a new machine, via the `user:org:read` grant |
| 5 | a prompt | nothing above had an answer, so the question is a real one |

Rung 3 outranks rung 4 deliberately: the stored value is the one your mesh already works
against, and predictability for a returning user beats the issuer's idea of their currently
active organization. `--org` overrides both when you genuinely mean to switch.

This used to be an unconditional prompt on both paths, which made `login` impossible to run
unattended and — on the browser path — stopped to ask *after* the token exchange had already
succeeded.

## Where it is stored

`~/.dk/credentials.json`, mode `0600`.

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
same file, so the token can be refreshed at the point of use and revoked on logout.

## Checking it

```bash
dkify auth status
```

Prints the org, the API base, the subject, the expiry, and the **last four characters**
of the token — never the token, and never the refresh token. The usual reason to run this
is to paste the output into a bug report.

It then calls the API and reports what came back, so `status` answers "is this credential
still good?" rather than only "is there a file?".

## CI and headless

Three environment variables, and they **beat the stored profile**:

| | |
|---|---|
| `DK_API_TOKEN` | a Clerk API key |
| `DK_ORG_ID` | the organization |
| `DK_API_BASE` | defaults to `https://api.datakinetic.com` |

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
from `~/.dk/credentials.json`. Pass `--no-revoke` to delete only the local copy — for
example when the issuer is unreachable. The local file is deleted whether or not the
revoke succeeded.

## Profiles

`--profile` on every command, for more than one org:

```bash
dkify auth login --profile client-a --org org_aaa
dkify auth status --profile client-a
```

## What a leaked token can do

It is scoped to one Clerk organization, and every mesh route checks membership through the
same guard as the rest of the Carbon API. It can read and write **that org's** mesh, and
nothing else.

`dkify doctor` reports (`DK050`) if anything token-shaped appears in a git-tracked file.
The check is deliberately narrow — a broad pattern over a repo carrying finance templates
matches account numbers constantly, and a check that cries wolf is one people learn to
skip.