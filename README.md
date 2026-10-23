# dkify

Spec-driven development for **Claude Code, Codex and OMP**. The agent does the work, natively, in its own session. `dkify` **reports and verifies**: what is true about your tasks, which can run in parallel, whether the gates pass, and what happened.

**Current beta: 3.10.1.** Start with [the getting-started guide](GETTING_STARTED.md) for access, installation, agent setup and your first verified feature. Install from `main`; `dkify --version` identifies the version and commit. Versions are git tags (`vX.Y.Z`); see [CHANGELOG.md](CHANGELOG.md). There are no published wheels or GitHub Releases. Container instructions are in [containers/dkify/README.md](containers/dkify/README.md).

## Install, update, pin

Accept your GitHub invitation to the private `data-kinetic/dkify` repository first. Have Git, uv, the GitHub CLI and your chosen agent installed. If needed, authenticate with `gh auth login`.

```bash
gh auth status
gh repo view data-kinetic/dkify
gh api -H 'Accept: application/vnd.github.raw' repos/data-kinetic/dkify/contents/install.sh | bash
export PATH="$(uv tool dir --bin):$PATH"
dkify --version
cd your-repo
dkify init --agents codex             # choose claude, codex, omp or a comma-separated list
dkify doctor
```

- **Review an update:** `dkify upgrade --check`, then `dkify upgrade --plan /private/path/upgrade.json --all`. Review before applying; see [support, recovery and legacy routes](UPGRADING.md#reviewed-upgrade). Re-running the installer retains its noninteractive fleet sync behavior.
- **Pin a version:** download `install.sh`, then run `DKIFY_REF='<approved-tag>' bash install.sh`, replacing the placeholder.
- **Install from a checkout:** add `DKIFY_SOURCE=~/Code/dkify`.
- **Needs:** `uv`, `git` and `gh` (the repo is internal). uv supplies Python 3.14; 3.12 is the minimum.
- **Check it:** `dkify --version` prints the version and commit, and `dkify doctor` checks the install.
- **Container option:** use the digest and proof from a successful release-image workflow, when available; retain its `release-image-record` artifact with your pin. Availability and owner steps: [containers/dkify/README.md](containers/dkify/README.md).

The installer writes machine-wide shared files and syncs registered projects. Existing users should review [its effects](UPGRADING.md#install-or-update) before re-running it.

On dkify 3.x (`.dk/config.yaml`)? `dkify adopt` is retired in 3.9: migrate with 3.8.x's `adopt`, then upgrade. See [UPGRADING.md](UPGRADING.md).

## Workflow

For a first feature in Codex, run `$dk-auto <brief>`, review the generated spec, assumptions, plan and tasks, then run `$dk-build`. `dk-auto` plans; `dk-build` implements, verifies and reviews the work, checkpointing progress so it can resume. For larger features, `$dk-stage init` groups tasks into stages sized for PRs; `status`, `next` and `resume` report progress and the next action. Build initializes stages when needed.

Run these in your agent. In **Codex**, replace `/dk-` with `$dk-` (for example `$dk-auto`); Claude uses the slash syntax below. In OMP, invoke the loaded skills through its skill interface.

1. `/dk-constitution`, once per project.
2. `/dk-specify <brief>` → `/dk-clarify` → `/dk-plan` → `/dk-tasks` → `/dk-analyze`.
3. `/dk-implement` or `/dk-swarm`.

Shortcuts and helpers:

- `/dk-auto <brief>` runs all of the planning steps, and `/dk-build` builds every stage to completion.
- `/dk-stage` shows where a feature stands.
- `/dk-debug` works a failure through.
- `/dk-harness` authors a harness.
- `/dk-upgrade` helps align unresolved upgrade findings; `/dk-memory-audit` recommends repairs to memories and principles without rewriting their sources.

## What you get

- **Installed once, overridable per repo.** Commands, templates and agent definitions live in `~/.dk/share`. Put your own version at the same path under `.dk/overrides/` and it wins.
- **One config file.** `.dk/config.toml` is layered over `~/.dk/config.toml`. `dkify config` shows every value and where it came from, and `dkify config explain <key>` says what it does.
  - A value with the wrong type, a misspelled choice, or a file that won't parse is refused. The refusal names the file and the fix.
- **Gates and tags.** `dkify gates run` runs your application checks; `dkify task verify` runs gates, then commits or rolls back. Principle tags (`dkify tag check`) and the agent hooks enforce configured constraints. `dkify check` validates configuration, sync, tags and configured contracts in CI; application tests/builds still need their own gates. `dkify tag add MEMHY` adds the shipped memory/context hygiene tag. Configure the project's quality bar before building; see [getting started](GETTING_STARTED.md#4-set-the-projects-quality-bar).
- **Emits, never hides.** Every command prints what it did (`--json` for NDJSON), and every change is logged in `.dk/runs/events.jsonl`.
  - `dkify report review`, `dkify dashboard --serve` and `dkify watch` read that log.
  - A stop-hook nudge keeps stalled work moving.
- **Plugins, connectors and harnesses.**
  - **Plugins:** external integrations, installed from a marketplace with `dkify plugin add <name>`. A connector is a plugin with `role: connector`. Jev and Plane are connectors.
  - **Harnesses:** app tooling. A harness is either repo-local in `harness/<name>/` or pinned from a marketplace with `dkify harness add`.
  - **Pins** live in `.dk/dkify.lock`.
  - `dkify marketplace` creates, validates and publishes marketplace repos.
- **Offline by default.** Connecting to DK-OS (`dkify connect`) is opt-in.

For the source layout, maintainer setup and checks, see [the development guide](docs/development.md). Standalone work briefs follow the [numbered intent convention](docs/intents.md); implementation plans live with their feature specs.

The [planning draft disposition](docs/planning-drafts.md) records retired design inputs; current implementation, tests and supported contracts define behavior.

## License and contributions

Copyright 2026 Data Kinetic Corp. dkify-owned code and documentation use [Apache-2.0](LICENSE); the exact reusable scaffold assets listed in [REUSE.toml](REUSE.toml) use [MIT-0](LICENSES/MIT-0.txt). See [licensing and generated-file scope](LICENSING.md), [third-party notices](THIRD_PARTY_NOTICES.md) and [contribution guidance](CONTRIBUTING.md). Your independently authored application code is yours to license.

The repository remains a private beta. [Outstanding publication and rights checks](docs/licensing-review.md) remain separate from adopting these licenses.
