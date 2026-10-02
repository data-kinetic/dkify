# dkify documentation

Two sections — **user guides** (install, configure, operate) and **technical
architecture** (design, protocols, internals).

## User guides — `docs/user-guide/`

| doc | what it covers |
|---|---|
| [install.md](user-guide/install.md) | accepted immutable installation and explicit pilot wheels |
| [upgrading-to-3.0.md](user-guide/upgrading-to-3.0.md) | coming from dkify 2.x: install, `dkify upgrade`, config changes, opt-outs ([release notes](releases-3.0.md)) |
| [releases-3.1.md](releases-3.1.md) | 3.1: app harnesses, `harness verify`, `runs list`, dashed command IDs and the pack migration, the pack deprecation, the 3.1.0rc1 rollback floor |
| [migrating.md](user-guide/migrating.md) | coming from `dk-cli` 0.6.x: `dkify migrate --from dk-cli` |
| [commands.md](user-guide/commands.md) | the pipeline, profiles, and what each command reads and writes |
| [harnesses.md](user-guide/harnesses.md) | app harnesses: `harness.yaml`, dashed command IDs, `dkify harness verify` in CI, removal, local runs |
| [arc-worker.md](user-guide/arc-worker.md) | authenticated ARC service, atomic admission and execution budgets |
| [local-worker.md](user-guide/local-worker.md) | standalone, enrolled and explicitly delegated execution |
| [fleet-updates.md](user-guide/fleet-updates.md) | accepted wheels, rollback, optional scheduling and portable fleet checks |
| [fidelity-routing.md](user-guide/fidelity-routing.md) | shared execution, shadow routing, measured promotion and acceptance evidence |
| [auth.md](user-guide/auth.md) | `dkify auth`, credential storage, and CI |
| [auto.md](user-guide/auto.md) | `dkify auto` — the autonomous spec pipeline |
| [implement.md](user-guide/implement.md) | `dkify implement` — task execution with verification gates |
| [swarm.md](user-guide/swarm.md) | `dkify swarm` — parallel implementation in worktrees |
| [graph.md](user-guide/graph.md) | `dkify graph` — the dependency DAG |
| [mcp.md](user-guide/mcp.md) | `dkify mcp serve` — project state as MCP tools |
| [tags.md](user-guide/tags.md) | principle tags that execute, and efficiency budgets |

## Technical architecture — `docs/tech/`

| doc | what it covers |
|---|---|
| [agents.md](tech/agents.md) | the seven runtimes, tiers, model aliases, and how a result comes back |
| [mesh.md](tech/mesh.md) | cross-project coordination: modes, handoffs, offline, migration |
| [ledger.md](tech/ledger.md) | the run ledger — every invocation, typed |
| [telemetry.md](tech/telemetry.md) | the telemetry design, and why it is not switched on |

## Deployment status

A live breakdown of dkify's functionality and its deployment status lives in the
project-root **`index.html`** — open it in a browser, or read on.

## Staying current

- `dkify check --updates` — offline report of which of this project's scaffolded
  files are behind the current dkify templates (no network).
- `dkify upgrades scan [paths...]` — evaluate available fixes across repo deployments
  (e.g. the adjacent carbon-monorepo / dk-alchemy checkouts) in one table.

## Start here

```bash
dkify init myproject --ai claude,codex --profile dev
```

Then, in your agent: `/dk-constitution`, `/dk-specify brief.md`, `/dk-plan`, `/dk-tasks`,
`/dk-implement`.

## The shape of it

`dkify` keeps one canonical copy of each command at `.dk/commands/<name>.md` and renders
it into every agent runtime the project uses. The agent layer can also *run* those
commands headlessly, which is what `dkify auto`, `dkify implement` and `dkify swarm` use.

Everything durable lands in `.dk/`:

```
.dk/
  commands/          the canonical bodies — one source of truth
  memory/            principles, constitution, decisions, lessons, stack
  specs/<feature>/   spec · plan · tasks · stage-status · verification
  runs/              the run ledger — every invocation, typed
  graph/graph.json   the dependency DAG the planners read
  tags.yaml          constraints that execute
  gates.yaml         the verification gates each task passes
  models.yaml        one alias, seven concrete model ids
  pipelines/auto.yaml  what `dkify auto` walks
  manifest.json      what dkify wrote, so regeneration never clobbers your edits
```
