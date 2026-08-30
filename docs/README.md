# dkify documentation

| | |
|---|---|
| [install.md](install.md) | installing, including the piped `curl` form and why it needs a header |
| [migrating.md](migrating.md) | coming from `dk-cli` 0.6.x: `dkify migrate --from dk-cli` |
| [commands.md](commands.md) | the pipeline, profiles, and what each command reads and writes |
| [agents.md](agents.md) | the seven runtimes, tiers, model aliases, and how a result comes back |
| [auth.md](auth.md) | `dkify auth`, credential storage, and CI |
| [mcp.md](mcp.md) | `dkify mcp serve` — project state as MCP tools, and the fallback it replaces |
| [mesh.md](mesh.md) | cross-project coordination: modes, handoffs, offline, migration |
| [tags.md](tags.md) | principle tags that execute, and efficiency budgets |
| [handover-phase-7.md](handover-phase-7.md) | picking up the last unbuilt phase: the blocker, the order, and what the design gets wrong |
| [telemetry.md](telemetry.md) | the design, and why it is not switched on |

## Start here

```bash
dkify init myproject --ai claude,codex --profile dev
```

Then, in your agent: `/dk.constitution`, `/dk.specify brief.md`, `/dk.plan`, `/dk.tasks`,
`/dk.implement`.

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
