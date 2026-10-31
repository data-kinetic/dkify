# Set up the dkify agent GitHub App

Agents that carry out dkify work push branches, open pull requests and comment on issues. This page is the one-time
setup that makes those actions come from a **dkify GitHub App** instead of whichever personal account `gh` happens to
hold: the App is the author, a person approves and merges from their own account (owner ruling, 2026-10-29;
data-kinetic/dkify#899, #937).

## Why an App

- **The work is attributable.** An agent's PR is authored by `dkify[bot]`, not by a maintainer who did not write it.
- **A human approval can exist.** GitHub refuses an approval from the PR's author, so while agents pushed as the owner
the required review on a protected branch could only be satisfied by the forbidden paths — admin merge or a ruleset
bypass. The App as author leaves the approval to a person.
- **The token is short-lived.** An installation token is minted per workflow run (one hour at most) and scoped to the
repositories the App is installed on. Nothing long-lived is stored in a repository or a checkout.

## What dkify already does

The seeded `.github/workflows/dk.yml` selects the identity itself, and never inherits one. `dkify` has no `agent` command: the three names below are steps inside that workflow, not dkify commands.

1. The step `dkify agent secrets` reports whether the repository (or its organisation) carries `DKIFY_APP_ID` and `DKIFY_APP_PRIVATE_KEY`.
2. The step `dkify agent token` mints the App's installation token with `actions/create-github-app-token`, pinned to a commit. The App's credentials come from that action inside the workflow, not from `gh`.
3. The step `dkify agent identity` exports it as `GH_TOKEN` and `GITHUB_TOKEN` for the job's steps, and the first checkout takes it, so a branch pushed from that job is pushed as the App.
4. Without the two secrets, one warning line says the job falls back to the `DKIFY_TOKEN` secret — a person's token —
   and existing projects keep working as before.

There is nothing to configure in dkify. The rest of this page is what a person does once per org.

## What you do

You need to be an owner of the org (about 10 minutes).

### 1. Create the App

1. **GitHub → org → Settings → Developer settings → GitHub Apps → New GitHub App**
   (`https://github.com/organizations/<org>/settings/apps/new`).
2. **GitHub App name:** `dkify`. **Homepage URL:** the dkify repository. **Webhook:** clear **Active** — the App
   receives no events.
3. **Repository permissions.** Leave everything else at *No access*:

   | Permission | Access | Why |
   |---|---|---|
   | Contents | **Read and write** | push the agent's branch, clone the repository |
   | Pull requests | **Read and write** | open the PR and comment on it |
   | Metadata | Read-only | set automatically |

   Do **not** grant **Administration**, **Workflows**, **Secrets** or **Organization** permissions. The App has exactly
   the access agent work needs; anything wider is what this setup exists to avoid.
4. **Where can this GitHub App be installed?** → **Only on this account**.
5. **Create GitHub App**, then copy the **App ID** (a number).

### 2. Make a private key

On the App's page, **Private keys → Generate a private key**. A `.pem` file downloads once and cannot be downloaded
again. Keep it in the org's secret store and delete the file; never commit it, paste it into an issue or send it in chat.

### 3. Install the App

**Install App → the org → Only select repositories** (the repos agents work in) or **All repositories**. Installation
is a separate step from creating the App: an App with no installation mints no token, and the job then falls back with a
warning.

### 4. Set the two secrets

Org level (recommended, one place for every repo) under **Settings → Secrets and variables → Actions**, or per
repository if the installations differ:

| Secret | Value |
|---|---|
| `DKIFY_APP_ID` | the App ID from step 1 |
| `DKIFY_APP_PRIVATE_KEY` | the whole `.pem`, including its `-----BEGIN …` and `-----END …` lines |

Both or neither: one alone is the same as none, and the job warns and falls back.

### 5. Check it

Run the workflow on a branch. The run no longer prints the fallback warning, and the PR it opens is authored by
`dkify[bot]`. A person — anyone but the author — approves it.

## What stays forbidden

- **Admin merge** (`gh pr merge --admin`) and **ruleset exemptions** (`bypass_actors`, `enforce_admins: false`). Both
  make the required approval optional, which is the opposite of the gate this setup creates.
- **An approval from the author.** If the App opened the PR, the App cannot approve it; that is the point.
- **A token in the tree.** The App's key lives only in the secret store; the installation token exists only inside a run.

No dkify template carries either escape hatch, and `tests/acceptance/test_ci_template.py` fails if one appears.
