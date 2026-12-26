# dkify

Spec-driven development for **Claude Code, Codex, OMP and Google Antigravity**. Your agent does the work in its own
session. `dkify` scaffolds its skills, tells you what is true about the work, runs the project's gates and verifies
the result. It never writes your application code and never runs a nested agent loop.

[Quickstart](QUICKSTART.md) · [Getting started](GETTING_STARTED.md) · [Documentation](docs/README.md) ·
[Changelog](CHANGELOG.md)

dkify is in beta on the 3.27 line. The source is licensed under [MIT](LICENSE), with the
scaffold assets listed in [REUSE.toml](REUSE.toml) under [MIT-0](LICENSES/MIT-0.txt); see [Licensing](#license-and-contributions).
The public standalone repository is [data-kinetic/dkify](https://github.com/data-kinetic/dkify);
the clone below needs no repository access.

## What dkify does

An agent can produce a plausible diff in minutes. The hard part is knowing whether the work is finished: whether the
scope was respected, the tests actually ran, the gates passed, and the change survived a fresh clone. dkify makes those
questions answerable and gives each one a command, a record and an exit code.

| You want to… | Use | dkify gives you |
|---|---|---|
| Decide what to build | an intent (`.dk/intents/NNN-slug.md`), `/dk-auto` | a spec, assumptions, plan, dependency-ordered tasks, a graph check and an analysis — checkpointed so a dead session resumes |
| Cut the work into reviewable slices | `/dk-stage` | stages sized for one PR each, with entry/exit gates and a `stage-status.md` resume point |
| Implement without losing the thread | `/dk-implement` | one task at a time: `task begin` snapshots, `task verify` runs the gates and commits only that task's files; a red gate rolls the attempt back |
| Build a whole feature | `/dk-build` | every stage implemented, verified, reviewed and closed, with a `build.json` checkpoint |
| Parallelise independent tasks | `/dk-swarm` | one worker per task in its own worktree, then one merge; conflicts are never auto-resolved |
| Know whether it is done | `dkify gates run`, `dkify task verify`, `dkify check` | the project's own tests/builds as gates, a green task commit, and a repo check that fails closed |
| See where things stand | `dkify tasks`, `dkify graph waves`, `dkify stage status`, `dkify report log` | one state model, NDJSON with `--json`, and every change in `.dk/runs/events.jsonl` |
| Look at it | `dkify dashboard --serve --open` | a local, loopback dashboard with tasks, stages, attempts and tokens |
| Extend it | plugins, connectors and harnesses | marketplace-installed integrations and repo-local app tooling, pinned in `.dk/dkify.lock` |
| Stay offline | — | install, init, sync, verify and check make no outbound call by default; DK-OS and marketplaces are opt-in |

The agent still writes the code. dkify is the part that remembers, reports and refuses to call it done on faith.

## Install

Git and [uv](https://docs.astral.sh/uv/getting-started/installation/) are required; dkify needs Python 3.12 or newer
(uv supplies 3.14). Install your agent separately. `gh` is optional.

```bash
git clone https://github.com/data-kinetic/dkify.git
cd dkify
bash install.sh
export PATH="$(uv tool dir --bin):$PATH"
dkify --version
```

Then initialize a repository with an agent surface:

```bash
cd /path/to/your-repo
dkify init --agents omp            # omp, claude, codex, agy (Antigravity), or a comma-separated list
dkify doctor
```

- **A tag instead of `main`:** `DKIFY_REF='v3.27.0' bash install.sh`.
- **A local checkout:** `DKIFY_SOURCE="$PWD" bash install.sh`; its stamp records local provenance.
- **Move later:** `dkify upgrade --check` reports the difference; `dkify upgrade --ref <tag>` reinstalls from that
  source and republishes the share. See [UPGRADING.md](UPGRADING.md#moving-the-installation).
- **Container:** `ghcr.io/data-kinetic/dkify` is built per release tag; see
  [containers/dkify/README.md](containers/dkify/README.md). Image visibility is separate from source visibility.
- **No PyPI package or wheel assets yet.** The tagged source and the container image are the release.

The installer writes shared files under `~/.dk` and syncs registered projects. Read
[the installer effects](UPGRADING.md#install-or-update) before re-running it. A project still on dkify 3.x
(`.dk/config.yaml`) needs the [3.8 migration route](UPGRADING.md#a-project-already-on-dkify-3x-dkconfigyaml-dkmanifestjson).

## Your first feature

```bash
dkify intent create --kind feature --slug add-rate-limiting
# fill in Outcome, appetite, workstreams and the person-only decisions
dkify intent check .dk/intents/001-add-rate-limiting.md
```

In your agent, run the planning pipeline on that brief, then build it:

| Client | Plan | Build |
|---|---|---|
| OMP (default) | `/dk-auto .dk/intents/001-add-rate-limiting.md` | `/dk-build` |
| Claude Code | `/dk-auto .dk/intents/001-add-rate-limiting.md` | `/dk-build` |
| Codex / Antigravity | `$dk-auto .dk/intents/001-add-rate-limiting.md` | `$dk-build` |

`/dk-auto` stops after planning. Review `spec.md`, the recorded assumptions and `tasks.md` before building. For a
small change, `/dk-stage` can be skipped; for a larger one, `/dk-stage init` groups the tasks into stages first.
[QUICKSTART.md](QUICKSTART.md) walks the whole path with the expected output at each step.

## The workflow

1. `/dk-constitution` once per project: the conventions, constraints and enforceable tags.
2. `/dk-specify <brief>` → `/dk-clarify` → `/dk-plan` → `/dk-tasks` → `/dk-analyze` (or `/dk-auto` for all six).
3. `/dk-stage init` for a feature that needs more than one PR.
4. `/dk-implement` for tasks, `/dk-swarm` for a parallel wave, or `/dk-build` for the whole feature.
5. `/dk-checklist` before merge; `/dk-land` turns leftovers into issues and drives the PR.

Useful helpers: `/dk-debug` (reproduce, fix, prove), `/dk-harness` (author repo-local app tooling), `/dk-upgrade`
(move this machine's build), `/dk-memory-audit` (audit memories without editing them), `/dk-intents` (sweep the
intent board).

## What you get

- **Installed once, overridable per repo.** Commands, templates and agent definitions live in `~/.dk/share`; put
  your own version at the same path under `.dk/overrides/` and it wins.
- **One layered config.** `.dk/config.toml` over `~/.dk/config.toml`; `dkify config` shows every value and its
  origin, and `dkify config explain <key>` says what it does. A wrong type, a misspelled choice or an unparseable
  file is refused by name, not guessed around.
- **Gates and tags.** `dkify gates run` runs your application checks; `dkify task verify` runs them, then commits or
  rolls back. `dkify check` validates configuration, sync, tags and contracts in CI; it does **not** replace your
  tests and builds. Principle tags (`dkify tag check`) make configured rules enforceable.
- **A gate run says what it checked.** `dkify ci checkset` hashes the gate run's inputs (the `[gates]` block, the
  lockfiles, the pinned interpreter and Node, dkify's own tree); a skipped `changed_only` gate is reported as skipped,
  never executed, and a CI-published `checkset-<sha>` can be compared with the local attempt.
- **A verdict names its proof.** The publish workflow resolves the completed `ci` push run for protected `main`, and
  verifies the merge queue's proof from its `proof-receipt-<queue head>` artifact (tree and checkset equality, plus
  linkage when the merge rewrote the SHA). The pinned reader and `dkify app check` validate the app declaration against
  the vendored `dkav3.app.v1` contract. See [the documentation](docs/README.md#publish-verdicts).
- **A wave reaches the remote once.** `dkify swarm push` pushes a merged wave's head in one push and refuses a dirty
  tree; `dkify swarm pr` opens a draft PR and `--ready` marks it ready. Without `gh`, the push stands and the PR step
  is skipped, never fatal.
- **Intents before plans.** `dkify intent create` writes the next brief; `dkify intent check` names the first shape
  violation with its fix; `/dk-auto` and `/dk-specify` refuse an unchecked intent before creating a feature.
- **Emits, never hides.** Every command prints what it did (`--json` for NDJSON) and appends to
  `.dk/runs/events.jsonl`; `dkify report review`, `dkify dashboard --serve` and `dkify watch` read that record.
- **Plugins, connectors and harnesses.** Plugins are external integrations installed from a marketplace; a connector
  is a plugin with `role: connector`. Harnesses are app tooling under `harness/<name>/`. Pins live in
  `.dk/dkify.lock`. A marketplace is a repo with `marketplace.yaml` plus `plugins/<name>/` and `harnesses/<name>/`.
- **Offline by default.** Connecting to DK-OS (`dkify connect`), OpenRouter nudges, marketplace installs and
  `feedback send` are explicit actions; nothing phones home on install, init, sync or verify.

## DK API credentials

`dkify` has two credential paths: a person's interactive Clerk OAuth login and an automation API key.

```bash
DK_OIDC_ISSUER=https://sterling-lemur-7894.clerk.accounts.dev \
DK_API_URL=https://api.stage.datakinetic.com \
dkify auth login --org dk --scopes dk:org:read,dk:intents:write,dk:repositories:write
dkify api status    # url, org, key source, config mode (0600); never the secret
dkify auth logout   # remove the session file only
```

`dkify auth login` runs Authorization Code + PKCE against a 127.0.0.1 loopback callback, stores the
`dk.session.v1` session at `~/.config/dkify/session.json` (0600 in a 0700 directory), resolves the person's
org, and mints/stores a scoped key via `~/.config/dkify/api.json`. Use `--invite CODE` to redeem an invite,
`--create-org SLUG:NAME` to create an org as admin, or `/v1/orgs/join-by-domain` with a verified-email session
to join an org that claims the person's domain. A person with multiple orgs must name one with `--org`; the CLI
refuses to guess. Approval actions remain session-only and bind to the approval audience; a CLI credential is not
an approval party by default. Automation uses `dkify api connect --url … --org …` with a key and needs no browser.

## Documentation

| Start here | |
|---|---|
| [QUICKSTART.md](QUICKSTART.md) | install → intent → plan → stage → implement → verify, in one page |
| [GETTING_STARTED.md](GETTING_STARTED.md) | the beta walkthrough with access, setup and first-feature detail |
| [docs/README.md](docs/README.md) | the product map: what each capability guarantees, and every topic guide |

Reference: [UPGRADING.md](UPGRADING.md) (moving an installation and legacy routes),
[docs/development.md](docs/development.md) (source layout, tests, architecture), [CHANGELOG.md](CHANGELOG.md),
[PUBLISHING.md](PUBLISHING.md) (how the standalone repo is generated).

## License and contributions

Copyright 2026 Data Kinetic Corp. dkify-owned code and documentation are licensed under the
[MIT License](LICENSE). The exact reusable scaffold assets listed in [REUSE.toml](REUSE.toml) are licensed under
[MIT-0](LICENSES/MIT-0.txt). See [LICENSING.md](LICENSING.md) for the file-level scope,
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for dependencies and imported material, and
[CONTRIBUTING.md](CONTRIBUTING.md) for submission rights and review. Your own application code, specs and memories
remain yours.

The publication evidence and the remaining checks are tracked in [docs/licensing-review.md](docs/licensing-review.md).
