# dkify

The harness: the agent does the work; dkify reports and verifies. Run it from the project root. `--json` is a
global flag and goes before the verb.

## First run

```sh
dkify --version                 # must match the repo's pin
dkify config                    # every value and which layer set it
dkify doctor                    # environment, budgets and drift, each with its fix
dkify check                     # config, sync, tags, graph, harness, guardrails
```

## The verbs that matter

| Verb | Use |
|---|---|
| `init` | make a repo a dkify project (atomic, offline); `--docs` adds `.dk/docs/` |
| `sync` | re-resolve shared files and re-render agent surfaces; `--check` writes nothing |
| `config` | show, get, set, unset or explain a config key |
| `feature` | create, set, rename or show a feature (`.dk/specs/NNN-name/`) |
| `intent` | create, check, split and submit intents |
| `tasks` | every row of `tasks.md` with its state |
| `graph` | dependency check, waves, blast radius, critical path, why |
| `stage` | stage status, next action, close a stage |
| `task` | begin a task, verify it (commit or roll back), or abandon it |
| `gates` | list or run the project's verification gates |
| `swarm` | prepare a wave's worktrees and briefs, record reports, merge |
| `tag` | run and list the principle-tag checks |
| `constitution` | the principles C-01..C-10 and the tags that enforce them |
| `land` | open, enqueue and watch a PR to merge on green |
| `report` / `dashboard` | run evidence, issue drafts, the offline dashboard |
| `watch` | wait for a PR, CI run, feature or session to change |
| `ci` / `upgrade` | checkset and queue facts; reinstall from the hub tree |

## The task loop

```sh
dkify task begin <T>            # start one task
dkify task verify <T>           # run the gates; commit on green, roll back on red
dkify tasks                     # see what is landed, held, waiting or runnable
```

`dkify task verify` and CI run the same `[gates]` from `.dk/config.toml`. A gate that is not in `[gates]` is not
proof.

## The spec pipeline

`/dk-specify` → `/dk-clarify` → `/dk-plan` → `/dk-tasks` → `/dk-analyze` → `/dk-stage` → `/dk-implement` or
`/dk-swarm` → `/dk-checklist`. Each feature lives in `.dk/specs/NNN-name/`. `dkify tasks`, `dkify graph waves`,
`dkify stage status` and `dkify task verify` are the truth; read them, do not guess.

## Rules

- One task, one commit; one stage, one PR.
- A task is done when its gates pass, not when the code is written.
- Report a blocked task honestly; a missing proof stays an open gate.
- The workspace CLI is the one that matches the repo; do not trust a bare `dkify` from another install.