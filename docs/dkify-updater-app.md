# Set up the dkify-updater GitHub App

The **dkify-updater** App lets an app repo keep its dkav3 platform pin current. When dk-alchemy-v3 publishes a new
`platform-v<semver>` release, the `platform-pin-update` workflow in the app repo does the following:

- downloads the release;
- checks the files against the release's `SHA256SUMS`;
- commits them to `.dk/platform/`;
- updates `[platform]` in `.dk/app.toml`;
- opens a pull request in that repo.

The App never writes to dk-alchemy-v3 and never merges anything. The pull request goes through the repo's normal
checks and review.

**Why an App and not `GITHUB_TOKEN`.** dk-alchemy-v3 is private, so an app repo's own token can't download its
releases. On top of that, GitHub doesn't run workflows on a pull request opened with `GITHUB_TOKEN`, so the app's
required checks would never run on the pin bump. The App's installation tokens last an hour and are scoped to the repos
it's installed on (owner decision, 2026-10-20; data-kinetic/dkify#792).

You need to be an owner of the `data-kinetic` org. The whole setup takes about 15 minutes.

---

## 1. Create the App

1. Go to **GitHub → data-kinetic org → Settings → Developer settings → GitHub Apps → New GitHub App**
   (`https://github.com/organizations/data-kinetic/settings/apps/new`).
2. Fill in:
   - **GitHub App name:** `dkify-updater`
   - **Homepage URL:** `https://github.com/data-kinetic/dkify`
   - **Webhook:** clear **Active**. The App receives no events.
3. **Repository permissions.** Leave everything else at *No access*:

   | Permission | Access | Why |
   |---|---|---|
   | Contents | **Read and write** | download dk-alchemy-v3 release assets; push the pin branch in the app repo |
   | Pull requests | **Read and write** | open the pin-bump PR |
   | Metadata | Read-only | set automatically |

   Don't grant **Workflows**, **Administration** or **Secrets**. The pin-bump PR only touches `.dk/app.toml` and
   `.dk/platform/`.
4. **Organization permissions:** none.
5. **Where can this GitHub App be installed?** → **Only on this account**.
6. Click **Create GitHub App**.

## 2. Note the App ID and make a private key

1. On the App's page, copy the **App ID**, which is a number.
2. Under **Private keys**, click **Generate a private key**. A `.pem` file downloads.
3. Store the key in Doppler (for example, project `dk-infra`, config `prd`, as `DKIFY_UPDATER_PRIVATE_KEY`) and delete
   the downloaded file. Don't commit it, paste it into an issue, or send it in chat.

## 3. Install the App

App page → **Install App** → **data-kinetic** → **Only select repositories**, then add:

- **`dk-alchemy-v3`**, which is where the platform releases come from, and
- **each app repo** that pins the platform (for example `dk-os`).

> **About write access on dk-alchemy-v3.** Permissions belong to the App, not to an installation, so the
> installation on dk-alchemy-v3 also has contents *write*. dk-alchemy-v3's ruleset requires a code-owner approval and
> the `gate` check on `main`, and its platform releases are immutable. So that write access can't change `main` or a
> published release. To narrow it further, a follow-up could have the workflow mint a separate read-only token for
> dk-alchemy-v3 (`permission-contents: read` on `actions/create-github-app-token`).

## 4. Add the secrets to each app repo

Do this in each app repo (**Settings → Secrets and variables → Actions → New repository secret**). An org-level secret
limited to the app repos works too.

| Secret | Value |
|---|---|
| `DKIFY_UPDATER_APP_ID` | the App ID from step 2 |
| `DKIFY_UPDATER_PRIVATE_KEY` | the full contents of the `.pem`, including the `-----BEGIN … KEY-----` lines |

With the `gh` CLI, from the app repo (the key comes from Doppler and never touches disk or your shell history):

```bash
gh secret set DKIFY_UPDATER_APP_ID --body "<app id>"
doppler secrets get DKIFY_UPDATER_PRIVATE_KEY --plain --project dk-infra --config prd \
  | gh secret set DKIFY_UPDATER_PRIVATE_KEY
```

## 5. Add the workflows to the app repo

The app repo needs dkify installed and pinned (`.github/dkify.pin` names a 40-hex dkify commit at **v3.10.0 or
later**). From the app repo:

```bash
cp "$(dkify path --packaged templates/platform-pin-update.yml)" .github/workflows/platform-pin-update.yml
cp "$(dkify path --packaged templates/platform-compat.yml)"     .github/workflows/platform-compat.yml
```

- In `platform-compat.yml`, fill in the **Setup** step with the app's toolchain, for example `uv sync` or
  `pnpm install --frozen-lockfile`.
- `.dk/app.toml` needs a `[platform]` block once, because `dkify app pin` only rewrites one that already exists. For
  the first pin, copy the tag and the two sha256 values from the release's `SHA256SUMS`:

  ```toml
  [platform]
  tag = "platform-v1.0.0"

  [platform.sha256]
  "platform.json" = "d48efdaa3aea75dc922afa2c92a79dd7381b42ace71ee228b3cd2bd8abddb767"
  "dkav3.app.v1.schema.json" = "192b87b16b77d1f4f880840b67d4df6ea23f62e8066815b44a50e23ed50a6a18"
  ```

Commit these through a normal PR.

## 6. Check it works

1. In the app repo, open **Actions → platform-pin-update → Run workflow** (`gh workflow run platform-pin-update.yml`).
2. What to expect:
   - If `.dk/platform/RELEASE` already names the newest release, the run logs *already pinned to platform-vX* and
     stops.
   - Otherwise it opens a PR titled **`chore(platform): pin platform-vX`** from the branch `dkify/platform-pin-platform-vX`,
     authored by `dkify-updater[bot]`.
3. Check that the PR runs the repo's **required checks**, including `platform-compat`. If no checks start, the PR was
   opened with the wrong token; see troubleshooting below.
4. Locally, `dkify app check` and `dkify app check --only pin` should both pass on that branch.

After this the workflow runs every day at 06:17 UTC and whenever you trigger it by hand.

## Rotate the key

1. App page → **Private keys → Generate a private key**.
2. Update `DKIFY_UPDATER_PRIVATE_KEY` in Doppler and in each app repo's secrets (step 4).
3. Run the workflow once (step 6) to confirm the new key works.
4. Delete the old key on the App page.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `Resource not accessible by integration` on `gh release` | the App isn't installed on dk-alchemy-v3 | install it there (step 3) |
| `create-github-app-token` fails on the repositories list | the App isn't installed on this app repo | add the repo to the installation |
| `no [platform] tag and sha256 entries to update` | `.dk/app.toml` has no `[platform]` block yet | add it once (step 5) |
| `must be there and match its SHA256SUMS; nothing pinned` | a downloaded asset doesn't match the release's `SHA256SUMS` | don't work around it: report it on dk-alchemy-v3, since the release is wrong |
| the PR opens but no checks run | it was opened with `GITHUB_TOKEN`, not the App token | make sure the template's `GH_TOKEN` is `steps.app.outputs.token` (unchanged from the template) |
| `.github/dkify.pin names no 40-hex dkify commit` | the app repo pins no dkify commit | pin dkify v3.10.0 or later (see `dkify init --ci`) |

Related: `dkify app check` (the app.toml contract and the `PLATFORM_PIN` tag), the `platform-compat` workflow, and
data-kinetic/dk-alchemy-v3 `docs/platform-contract.md`.
