# Getting started with the dkify beta

dkify adds a planned, verifiable workflow to your repository. Your agent writes the specs and code in its own session; the `dkify` CLI scaffolds its skills, reports progress and verifies your checks. Start with one small change in a repository you can test. For the one-page path, see [QUICKSTART.md](QUICKSTART.md).

## 1. Check access and prerequisites

You need Git and [uv](https://docs.astral.sh/uv/getting-started/installation/). Install and authenticate a supported agent (Claude Code, Codex or OMP) separately to use the skills. The installer uses uv to supply Python 3.14; dkify requires Python 3.12 or newer. `gh` is optional: ordinary Git credentials work too.

The repository is public once the owner publishes it. Until then, the clone needs an account with access and working Git authentication; once public, it needs neither. If you use the GitHub CLI, `gh auth status` and `gh repo view data-kinetic/dkify` show whether your credentials work. A repository-not-found or permission error means access is missing; retries will not grant it.

## 2. Install and verify

Clone and install without `gh` or `curl`:

```bash
git --version
uv --version
git clone https://github.com/data-kinetic/dkify.git
cd dkify
bash install.sh
dkify --version
```

Once the repository is public, that clone/install route needs no GitHub account or authentication; while it is private, use an account with access. Alternatively, GitHub CLI users with access can fetch and run the installer:

```bash
gh api -H 'Accept: application/vnd.github.raw' repos/data-kinetic/dkify/contents/install.sh | bash
```

This installs `main` from the selected Git source into a uv tool environment, writes shared templates and a hook shim under `~/.dk`, preserves existing machine configuration and constitution, removes named legacy machine files, and syncs registered projects. Existing users should read [the installer effects and upgrade routes](UPGRADING.md) first. Re-running performs the same noninteractive sync; it does not provide reviewed upgrade or recovery. The default installer clones the canonical remote, recording HTTPS provenance. To install from your local Git checkout instead, use `DKIFY_SOURCE="$PWD" bash install.sh`; its stamp records `file://` provenance and does not qualify as trusted upstream evidence for automatic activation.

Ordinary setup/init/sync requires no DK-OS connection, private integration or installed agent executable. Using an agent's skills does require that client and its own authentication.

If your shell cannot find `dkify`, add uv's tool bin directory to its PATH and persist that setting in your shell profile:

```bash
export PATH="$(uv tool dir --bin):$PATH"
dkify --version
```

Keep the printed version and commit when reporting a beta issue. Installation follows `main`; a tag pins a release, and a release also builds the container image. The installer accepts branch/tag names, not arbitrary commit SHAs. To install an approved tag, download `install.sh` and run `DKIFY_REF='<approved-tag>' bash install.sh`, replacing the placeholder. See [UPGRADING.md](UPGRADING.md) for local-checkout installs and CI pins.

## 3. Initialize your repository

Use your application's Git checkout, with an initial commit and working Git author identity. Commit or otherwise preserve existing work before asking an agent to build a feature.

```bash
cd /path/to/your-repo
dkify init --agents omp
dkify doctor
git status --short
```

Choose `--agents claude` or `--agents codex` instead, or a comma-separated list for clients you actually use. Initialization writes `.dk/config.toml`, project memory, agent skills/hooks and managed instruction blocks. It registers this checkout for machine-wide sync; temporary-directory projects are intentionally excluded. Once installed, ordinary init/sync does not require a DK-OS connection.

Read doctor's findings and fix the named prerequisite. Missing agent binaries, an unexpected CLI on PATH, stale renders and hook trust are distinct findings. Review the generated project files before committing them. Project configuration is layered over machine defaults; `dkify config` shows each effective value and its origin.

OMP's lanes ship OpenRouter models, so give OMP an OpenRouter key or pin your own. Warnings about unpinned lane models mean workers inherit the session model. If you want distinct worker/reviewer models and escalation, configure those lanes with model identifiers supported by your client and account, then re-run doctor.

Open or reload your agent in this repository so it discovers the new skills. Trust the repository and hooks in the client UI; **Codex requires approving the current hooks in `/hooks`**. If skills are missing, run `dkify sync`, reload the client and check doctor again. Changed hooks may need fresh approval.

## 4. Set the project's quality bar

In your agent, run `/dk-constitution` in OMP or Claude, or `$dk-constitution` in Codex. Describe the project's actual conventions, constraints and checks. Review the proposed principles and which rules have automated enforcement.

Back in the terminal, inspect and run the application gates:

```bash
dkify gates list
dkify config explain gates.preset
dkify config explain gates.extra
dkify gates run
```

Auto detection selects checks from your stack. Confirm these commands are the checks your application needs, with its dependencies installed. For a custom test/build command, configure `gates.extra` in `.dk/config.toml`; use the help and examples from `config explain`, then run the gates again. An empty repository needs real checks before it can prove a feature works.

Inspect the principle tags too:

```bash
dkify tag list
dkify tag add MEMHY
dkify sync
dkify tag check
dkify check
```

`MEMHY` is a shipped error-severity tag for memory/context hygiene. Use it when appropriate and add tags for the project's other enforceable rules. It does not prove application correctness. By default, `dkify check` requires an active error-severity tag and validates configuration, sync, tags and other configured contracts. **Run application gates separately**; `dkify check` is not a replacement for tests or builds.

For GitHub CI, `dkify init --agents omp --ci` seeds `.github/workflows/dk.yml` and `.github/dkify.pin`; an existing `.github/` directory also triggers seeding. Inspect the workflow: its dkify checkout uses `secrets.DKIFY_TOKEN` when set, otherwise `github.token`. A public `data-kinetic/dkify` needs no token. For a private mirror or fork, set `DKIFY_TOKEN` to a fine-grained token with Contents: read on that repository, one per client so each can be revoked on its own (how to create it: [CI details](UPGRADING.md#ci)); never commit its value. When the checkout fails, the job names the token it used and says to set `DKIFY_TOKEN`. Both files are then user-owned. The workflow installs dkify from one 40-character commit, the build commit of the dkify that ran `init`, written into both `dk.yml` and `.github/dkify.pin`; machine upgrades do not update either. The seeded workflow requires a passing tags check by default; it also accepts the explicit skip reported when `check.require_tags = false` is configured. Retain your application's CI checks alongside it. See [CI details](UPGRADING.md#ci).

Commit the reviewed setup before starting the feature.

## 5. Plan and build your first small feature

These are **agent skills**, entered in your agent chat:

| Client | Plan | Build the approved plan |
|---|---|---|
| OMP (default) | `/dk-auto Add a regression test and fix <specific small bug>` | `/dk-build` |
| Codex | `$dk-auto Add a regression test and fix <specific small bug>` | `$dk-build` |
| Claude Code | `/dk-auto Add a regression test and fix <specific small bug>` | `/dk-build` |
| Antigravity | `$dk-auto Add a regression test and fix <specific small bug>` | `$dk-build` |

Replace the example with a concrete change and expected behavior. Planning creates the spec, plan and tasks under `.dk/specs/`; review their scope and assumptions before building. Include any permission limits in the brief, such as requiring review before opening a PR or merging.

During the build, the agent works through tasks and uses `dkify task verify` to run the configured gates and commit successful work. Verification can roll back a failed task attempt, so keep unrelated edits out of the task. For several features, name the feature explicitly when invoking skills or CLI commands.

Inspect progress from the same repository:

```bash
dkify tasks
dkify graph waves
dkify stage status
dkify report log
dkify dashboard --serve --open
```

The dashboard uses the browser viewport and serves on loopback. If the default port is busy it reports the conflict; retry with `dkify dashboard --serve --open --port 0` to request a free port. Stop the server with Ctrl-C. Review the final diff, test evidence and pre-merge checklist before merging your feature.

## 6. Keep the beta current and report problems

```bash
dkify upgrade --check
```

`dkify upgrade` reinstalls the tool from the source the installation came from, or from a `--ref` or `--path`; `--check` reports the difference first and changes nothing. See [moving the installation](UPGRADING.md#moving-the-installation). One runtime serves every registered project, so an upgrade changes all of them.

After an upgrade, `$dk-upgrade` (Claude: `/dk-upgrade`) helps align unresolved findings. `$dk-memory-audit` (Claude: `/dk-memory-audit`) audits memories and principles and recommends repairs; it leaves their sources unchanged until repairs are authorized.

For a failure, retain the command, version/commit, expected behavior and the reported incident fingerprint. Inspect a recorded incident locally with `dkify feedback show <fingerprint>`. You can also record one:

```bash
dkify feedback add "Command and version; actual result; expected result"
```

Feedback is local until you explicitly send it. Review content before sharing it with maintainers; omit credentials and private project data. For a stale scaffold run `dkify sync`; for legacy `.dk/config.yaml`, use the [3.x migration route](UPGRADING.md#a-project-already-on-dkify-3x-dkconfigyaml-dkmanifestjson) instead of forcing initialization.

For contributors working on dkify itself, use [the development guide](docs/development.md). The [planning draft disposition](docs/planning-drafts.md) records retired design inputs; use this guide, current contracts and CLI help for supported behavior.
