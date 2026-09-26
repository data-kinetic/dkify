# dkify

The spec-driven delivery harness for multi-agent codebases.

`dkify` scaffolds a `.dk/` tree into a repository and renders **one** canonical command
pipeline into **every** agent runtime the project uses — so the same road works whether
the person at the keyboard is driving Claude Code, Codex, goose, Cursor, Gemini, Qwen or
opencode:

```
/dk-specify → /dk-clarify → /dk-plan → /dk-tasks → /dk-stage → /dk-implement
```

One source of truth for the work. Six other people's CLIs. And when you want it to run
unattended, the same commands execute headlessly with verification gates, a durable run
ledger, and a dependency graph that knows which tasks can safely run at once.

## Install

dkify is in development and installs from `main`. The repository is internal, so the
one-liner authenticates through `gh` (run `gh auth login` once):

```bash
gh api -H 'Accept: application/vnd.github.raw' repos/data-kinetic/dkify/contents/install.sh | bash
```

It needs [uv](https://docs.astral.sh/uv/getting-started/installation/) and git. It clones
the ref, stamps the build with its commit so `dkify --version` can name it, and runs
`uv tool install --force`. Set `DKIFY_REF=<branch>` to try a branch (or a full commit sha), or
`DKIFY_SOURCE=/path/to/checkout` to build from a local clone's committed HEAD.

**Stable, when releases resume:** set `DKIFY_MANIFEST=/path/to/accepted.json` and the same
script installs only that certified, immutable release. It verifies every artifact and
never falls back to a moving branch. See [installation](docs/user-guide/install.md),
[connected/local worker modes](docs/user-guide/local-worker.md), and
[2.2 release evidence](docs/releases-2.2.md).

**Coming from 2.x?** Installing from `main` already gets the unreleased 3.0 changes. Read the [3.0 release notes](docs/releases-3.0.md) and
[upgrading to 3.0](docs/user-guide/upgrading-to-3.0.md). The default roster is
OpenRouter-only, gates live only in `.dk/gates.yaml`, and the Jev gate is on in shadow mode.

## Quickstart

```bash
cd your-repo
dkify init your-project --ai claude,codex --profile dev
```

`init` reads the repo's stack (`pyproject.toml`/`setup.cfg`, `package.json` plus a lockfile,
or `go.mod`) and activates that stack's gates in `.dk/gates.yaml`; the generated
`.github/workflows/ci.yml` runs the same checks. A repo it does not recognise gets no active
language gate rather than gates whose tools are missing.

**Existing repos.** `init` leaves a repo's own conventions alone:

- **CI.** If `.github/workflows/` already holds any workflow (`*.yml` or `*.yaml`), `init`
  adds no `ci.yml`. It prints one line naming the workflows it found. Pass `--github-ci` to
  install dkify's workflow beside them anyway. `upgrade` never adds `ci.yml`.
- **Attribution.** `attribution: dkify | none` in `.dk/config.yaml` decides whether agents
  commit as `Dkify by Data Kinetic` with the Dkify trailer (`dkify`, the default) or follow
  the repo's own authorship policy (`none`). `.dk/memory/attribution.md` is the one
  statement of the rule; principles §6 and every command body point at it. With `none`,
  that file and the generated Attribution section carry no author or trailer rule. Commits
  dkify makes then use the repo's own git identity and carry no trailer.
  `init` picks `none` when it finds a rule against co-author or tool trailers, and prints
  the file and line. A sentence or list item has to both prohibit something and name
  co-authors or tool attribution. A ban on one named tool's trailer, such as
  `Co-Authored-By: Claude`, does not count, because dkify bans those too. It reads
  `AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING*` and the PR template (at the root, in `.github/`
  or in `docs/`), commitlint `never` rules, and husky, lefthook and workflow lines that fail
  when a commit carries `Co-authored-by`. A check that requires the trailer is not a
  conflict. Each line is judged on its own: it does not follow a workflow into a script it
  calls, and a multi-line `if grep …; then` block is not counted.
  `--attribution dkify|none` overrides the check, and `init --force` keeps a setting already
  in `.dk/config.yaml`. Change the setting later with `dkify config set attribution <mode>`
  and then `dkify upgrade`.

By default `init` also builds `.dk/.venv`, the environment the gates run in. This needs the
network: it pip-installs the gate tools (ruff, mypy, pytest) and your project in editable mode,
which runs your project's build backend. The build is capped at 15 minutes and never fails
`init`. Pass `--no-runtime` to skip it, and build the venv later with
`bash .dk/scripts/bash/setup-runtime.sh`. Set `DK_SKIP_PROJECT_INSTALL=1` to skip installing
the project itself.

Every option `init` sets, and the ones it doesn't (reviewer, gate preset, routing,
Jev), can be listed and changed later:

```bash
dkify configure --list            # every option: value, file:line, allowed, how to change it
dkify configure                   # walk through them; Enter keeps the current value
```

Then, in your agent of choice:

```
/dk-constitution         # conventions, and the tags this project enforces
/dk-specify brief.md     # a spec, on its own feature branch
/dk-plan                 # plan, research, data model, contracts
/dk-tasks                # a dependency-ordered task list
/dk-implement            # execute it, each task behind gates
```

Or without an agent session at all:

```bash
dkify auto run brief.md        # the whole pipeline, resumable
dkify implement run            # each task: gates, then commit or roll back
dkify graph waves              # what can safely run in parallel
dkify swarm run                # run those waves in isolated worktrees
```

`dkify doctor` answers "will this run *here*, from *this* clone?" — run it after a fresh
checkout or a move.

Telemetry is off until you enable it, and it is inspectable before it is enabled:

```bash
dkify telemetry status               # consent, pending deliveries and durable acknowledgements
dkify telemetry preview <run_id>     # the exact outbound payload, rendered offline
dkify telemetry enable               # explicit consent — renders a real run, typed confirm
```

The consent gate is three keys in `.dk/config.yaml` plus a `DK_TELEMETRY=0` kill switch;
`dkify telemetry audit <run_id>` later certifies that what `sent.jsonl` recorded is
exactly what the projection re-renders. Design and status: [docs/tech/telemetry.md](docs/tech/telemetry.md).

## Standalone and Carbon capabilities

dkify remains an independently installed scaffold and execution tool. Specification
workflows, project packs, local execution and gates, SQLite run history, local/git
mesh, and offline fleet inspection work without Carbon or a Carbon credential.
Project-specific workflows and business logic stay in the consuming project.

Carbon optionally adds hosted mesh, published task sequences, shared fleet/session
visibility, and durable remote run delivery. An unavailable remote preserves local
work and queued writes; unsupported Carbon contracts keep deliveries pending with
an explicit compatibility finding. Queued deliveries remain bound to their original
profile and destination when another profile is selected. Hosted operations report
availability or authorization failures instead of claiming successful delivery.

OTLP is independently opted in: enabling it does not enable or suppress Carbon
delivery. The two sinks have separate credentials, queues, acknowledgements, and
opt-outs. Neither sink is required for standalone use.

## Signing in to carbon

A Carbon credential enables the hosted capabilities above, served by Carbon at
`https://api.datakinetic.com`; it is not required for local/git coordination.

(Telemetry uses two credentials, not one: this Clerk token for durable run records in
carbon, and a separate Basic-auth credential for the OTLP endpoint at
`otlp.datakinetic.com`. Neither is needed to use dkify — telemetry ships **off by
default**, egresses only under explicit consent, and each sink has its own opt-out. Carbon delivery requires authenticated capability
negotiation and a matching durable receipt. Production collector readiness remains a
separate release prerequisite. See
[docs/tech/telemetry.md](docs/tech/telemetry.md) and the quickstart usage below.)

```bash
dkify auth login                 # opens the browser — OAuth authorization code + PKCE
dkify auth status                # org, subject, expiry — never the token itself
dkify auth logout                # revokes at the issuer and forgets the local copy
```

`auth login` is an **OAuth browser flow** against Clerk by default: it starts a loopback
listener, opens your browser, and exchanges the authorization code (PKCE) for a token set
that carries a refresh token and an expiry. That is the right shape for humans — the token
refreshes at the point of use and can be revoked.

For CI and other headless callers, pass an org API key instead:

```bash
dkify auth login --api-key       # paste an API key (or --token, which implies it)
```

An org API key has no lifetime and cannot refresh or revoke, so it is the CI-only path —
never the default. `--api-base` defaults to `https://api.datakinetic.com` and only needs
setting against a different carbon deployment.

**`--org` is optional.** Login resolves the organization itself: `--org`, then `DK_ORG_ID`,
then what your last login settled on, then the `org_id` claim Clerk returns for the
`user:org:read` grant. It asks only on a machine where none of those exist, and it names
which one it used. Pass `--org` to override the lot — for a second organization, say.

Stored in the OS keyring when available, with an explicit mode-0600 file fallback.
`~/.dk/credentials.json` is the store or keyring locator; local `auth status` reports
provenance and `auth status --check` adds an API probe. **Never inside a repository**: everything
under `.dk/` is designed to be committed, and a token there is one `git add -A` from being
published. The OAuth refresh material is kept in a separate `oauth.*` namespace in the same
credential record, and `auth status` never prints the full token or refresh token.

For CI, `DK_API_TOKEN` / `DK_ORG_ID` / `DK_API_BASE` override the profile selected by
`DK_PROFILE` (default `default`), so a job never needs a login flow. Beware: if `DK_API_TOKEN` is set, it silently overrides whatever
you just signed in with — `auth login` warns when it detects this. `--profile` keeps more
than one identity on the same machine; queued operations retain their original binding.
Storage, fallback and profile-binding behavior are described in
[the credential storage contract](contracts/credential-storage.md). Full detail in
[docs/user-guide/auth.md](docs/user-guide/auth.md).

### Pointing a project at the hosted mesh

Signing in stores a credential; it does not change what any project uses. The mesh backend
is per-project, in `.dk/config.yaml`. `dkify init` cannot select the hosted backend — its
`--mesh-mode` covers `off`, `on-local` and the git modes only — so switch it afterwards:

```bash
dkify mesh init --mode on-http --org org_...   # --api-base only if not the default
dkify mesh enroll                              # register this project, clear read-only
dkify mesh status                              # what every project in the mesh is doing
dkify mesh check                               # is it healthy, is anything going quiet?
```

`--org` and `--api-base` fall back to the stored credential, so after `auth login` a bare
`dkify mesh init --mode on-http` is usually enough. Without a credential the backend
refuses to construct rather than silently doing nothing.

**Already on a filesystem or git mesh?** `dkify mesh migrate` copies it into the hosted
one, so switching backends does not abandon your existing status, handoffs and decisions:

```bash
dkify mesh migrate
```

**Check the project's mesh identity before enrolling.** `name:` in `.dk/config.yaml` is
what the project registers as. If it has been renamed, enrolling registers a *second*
project under the new name rather than moving the existing one.

Writes queue when carbon is unreachable — `mesh.offline: queue` is the default, and each
queued write carries the idempotency key minted on its first attempt, so draining the
queue with `dkify mesh sync` cannot double-apply.

## Agent runtimes

Every agent gets the same commands in its own native format. Tiers reflect how far each is
certified for *headless* execution — all seven get artifacts regardless.

| agent       | commands land at                   | context file    | tier             |
| ----------- | ---------------------------------- | --------------- | ---------------- |
| Claude Code | `.claude/skills/<name>/SKILL.md` | `AGENTS.md`   | A — certified   |
| Codex       | `.codex/skills/<name>/SKILL.md`  | `AGENTS.md`   | A — certified   |
| goose       | `.goose/recipes/<name>.yaml`     | `.goosehints` | A — certified   |
| Cursor      | `.cursor/commands/<name>.md`     | `AGENTS.md`   | B — best effort |
| Gemini CLI  | `.gemini/commands/<name>.toml`   | `GEMINI.md`   | B — best effort |
| Qwen Code   | `.qwen/commands/<name>.toml`     | `QWEN.md`     | B — best effort |
| opencode    | `.opencode/commands/<name>.md`   | `AGENTS.md`   | C — emit only   |

Adding an agent is one module in `src/dkify/agents/` plus one line in its registry.
Everything downstream picks it up with no further edits. See [docs/tech/agents.md](docs/tech/agents.md).

## What it gives you beyond the prompts

**Verification that has consequences.** `.dk/gates.yaml` runs after each task. Work that
fails its gates is rolled back, not left in the tree with a tick beside it.

**A dependency graph, not a keyword scan.** `dkify graph waves` returns topological levels
split so no two tasks in a wave write the same file — a check `[P]` alone cannot make.

**A durable run ledger.** `.dk/runs/` records every invocation: agent, model, tokens, cost,
gates, outcome, and a `parent_run_id` that makes `dkify auto resume` possible.

**Tags that execute.** `.dk/tags.yaml` holds runnable checks, and a tag with no check is
refused at load. Plus efficiency budgets for what the harness itself spends —
[docs/user-guide/tags.md](docs/user-guide/tags.md).

**Cross-project coordination.** The mesh: status, directed handoffs, and shared decisions
across repositories, on a local directory, a git remote, or the hosted API —
[docs/tech/mesh.md](docs/tech/mesh.md).

## Profiles and packs

A **profile** filters the core command set; a **pack** adds a domain bundle. Different
mechanisms on purpose — a profile is one, exclusive, and owns nothing.

```bash
dkify init myapp --profile dev      # the developer surface (default)
dkify pack add gtm                  # a domain pack, on any profile
```

## Layout

```
.dk/
  commands/          canonical command bodies — the single source of truth
  memory/            principles, constitution, decisions, lessons, stack
  specs/<feature>/   spec · plan · tasks · stage-status · verification
  runs/              the run ledger
  graph/graph.json   the dependency DAG the planners read
  tags.yaml          constraints that execute
  gates.yaml         verification gates
  models.yaml        one alias, seven concrete model ids
  manifest.json      what dkify wrote, so regeneration never clobbers your edits
  .venv/             the one interpreter every pack runtime uses
```

## Regeneration is non-destructive

`.dk/manifest.json` records the hash of **what dkify wrote**, not what the template holds.
So `dkify upgrade` can tell a file you edited from one that simply drifted, and leaves
yours alone. A file you changed *and* a template that moved is reported as a conflict and
nothing is written. Generated blocks inside files you own — `AGENTS.md`, `.goosehints` — are
marker-spliced, and a half-present marker pair raises rather than truncating your prose.
`AGENTS.md` is the one complete context file; `CLAUDE.md` is a dkify-managed pointer
(`@AGENTS.md` between the markers) for Claude Code builds that read only `CLAUDE.md`. Your
notes around it are kept, and a symlinked `CLAUDE.md` is never written through.

**Restore is `dkify context refresh`, never `git checkout AGENTS.md CLAUDE.md`.**
The restore path for a stale or damaged context file is to re-splice the generated block:

```bash
dkify context refresh
```

It rewrites each configured agent's context file and `AGENTS.md` from one renderer, keeps
everything you wrote outside the `dk:generated` markers, and operates only on the files
that exist — a file that is absent (say, root `AGENTS.md` on a project whose `.dk/` is
docs-only) is created, not declared an error, and the run never aborts because one listed
file is missing. `git checkout` is the wrong restore for exactly that shape: on a project
that does not track those files it fails outright, and on one that does it would discard
the hand-written prose the splice exists to preserve.

## Documentation

[install](docs/user-guide/install.md) · [migrating](docs/user-guide/migrating.md) ·
[commands](docs/user-guide/commands.md) · [agents](docs/tech/agents.md) · [auth](docs/user-guide/auth.md) ·
[mcp](docs/user-guide/mcp.md) · [mesh](docs/tech/mesh.md) · [tags](docs/user-guide/tags.md) ·
[telemetry](docs/tech/telemetry.md)

## Relationship to `dk-cli`

`dkify` is the clean-room successor to `dk-cli` 0.6.x. The package, the CLI namespace
and the module layout are new; the command pipeline, the pack catalogue and the
manifest/refresh engine carry forward.

An existing dk-cli project moves across with one command:

```bash
dkify migrate --from dk-cli --check   # report, write nothing
dkify migrate --from dk-cli
```

It pins the profile the project has been running on, carries the `tags.md` table into the
executable `tags.yaml` without losing which tags were active, and delegates every file to
the same non-destructive engine described above. `dkify upgrade --check` is clean
immediately afterwards. See [docs/user-guide/migrating.md](docs/user-guide/migrating.md) — in particular for a
0.5.x project, which has no manifest and so cannot be migrated without you choosing between
keeping your files and taking dkify's.

## Development

```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

CI runs four jobs, each for a failure a laptop does not catch: the declared Python floor in
a clean environment, the **wheel** (the install mode users actually get), a full
**scaffold** end-to-end with every pack and every agent, and a **hygiene** grep for
credentials and for someone's home directory baked into a template.

## License

MIT — see [LICENSE](LICENSE).
