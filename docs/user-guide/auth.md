# Authentication

Everything dkify does locally works without a credential. You need one only for the two
things that leave your machine: the **hosted mesh** and **telemetry**.

## Logging in

```bash
dkify auth login
```

It prompts for the token rather than taking it as an argument, because an argument lands
in your shell history and in the process list, where anyone on the box can read it. If
you need it non-interactive, `--token` exists and you should expect it to be recorded.

```bash
dkify auth login --org org_xxxxx --api-base https://api.datakinetic.com
```

**The credential is verified before it is stored.** A token that is saved and then turns
out not to work sends you looking at your mesh config instead of at your token.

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

## Checking it

```bash
dkify auth status
```

Prints the org, the API base, the subject, the expiry, and the **last four characters**
of the token — never the token. The usual reason to run this is to paste the output into
a bug report.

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

## Getting a token

A **Clerk API key** for the organization, from the Carbon dashboard. A Clerk session token
works too and is what the browser holds, but it expires quickly — an API key is the right
shape for a CLI.

The API documents both: *"Clerk session token, or a Clerk API key for headless callers"*
(`api.datakinetic.com/docs`).

## Logging out

```bash
dkify auth logout
```

Removes the profile from `~/.dk/credentials.json`. It does not revoke the token — do that
in Clerk if it has been exposed.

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
