# dkify

Spec-driven development for **Claude Code, Codex and OMP**. The agent does the work, natively, in its own session. `dkify` **reports and verifies**: what is true about your tasks, which can run in parallel, whether the gates pass, and what happened.

**Version 3.8.0.** See [CHANGELOG.md](CHANGELOG.md). Versions are git tags (`vX.Y.Z`). There are no wheels, and `main` is always installable. Each release also publishes a container image you can pin by digest (below).

## Install, update, pin

```bash
gh api -H 'Accept: application/vnd.github.raw' repos/data-kinetic/dkify/contents/install.sh | bash
cd your-repo && dkify init            # < 1 s, offline, ~10 files
```

- **Review an update:** `dkify upgrade --check`, then `dkify upgrade --plan /private/path/upgrade.json --all`. Review before applying; see [support, recovery and legacy routes](UPGRADING.md#reviewed-upgrade). Re-running the installer retains its noninteractive fleet sync behavior.
- **Pin a version:** add `DKIFY_REF=v3.8.0`.
- **Install from a checkout:** add `DKIFY_SOURCE=~/Code/dkify`.
- **Needs:** `uv`, `git` and `gh` (the repo is internal). uv supplies Python 3.14; 3.12 is the minimum.
- **Check it:** `dkify --version` prints the version and commit, and `dkify doctor` checks the install.
- **Pin the image instead:** each release has a reproducible image, `ghcr.io/data-kinetic/dkify@sha256:<digest>` (`linux/amd64`, `linux/arm64`), with build provenance and an SBOM. The digest is in the release-image workflow summary and its 90-day `release-image-record` artifact (`image.json`); retain the downloaded record with your pin. Pulling, running, verifying and reproducing it: [image/README.md](image/README.md).

On dkify 3.x (`.dk/config.yaml`)? `dkify adopt` is retired in 3.9: migrate with 3.8.x's `adopt`, then upgrade. See [UPGRADING.md](UPGRADING.md).

## Workflow

Run these in your agent:

1. `/dk-constitution`, once per project.
2. `/dk-specify <brief>` → `/dk-clarify` → `/dk-plan` → `/dk-tasks` → `/dk-analyze`.
3. `/dk-implement` or `/dk-swarm`.

Shortcuts and helpers:

- `/dk-auto <brief>` runs all of the planning steps, and `/dk-build` builds every stage to completion.
- `/dk-stage` shows where a feature stands.
- `/dk-debug` works a failure through.
- `/dk-harness` authors a harness.

## What you get

- **Installed once, overridable per repo.** Commands, templates and agent definitions live in `~/.dk/share`. Put your own version at the same path under `.dk/overrides/` and it wins.
- **One config file.** `.dk/config.toml` is layered over `~/.dk/config.toml`. `dkify config` shows every value and where it came from, and `dkify config explain <key>` says what it does.
  - A value with the wrong type, a misspelled choice, or a file that won't parse is refused. The refusal names the file and the fix.
- **Gates and tags.** `dkify task verify` runs your gates, then commits or rolls back. Principle tags (`dkify tag check`) and the agent hooks keep edits inside the plan. `dkify check` runs the same checks in CI, and it fails closed. `dkify tag add MEMHY` adds the shipped tag that keeps memory and context files within budget, free of resolved blockers, repeated headings and dangling paths.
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
