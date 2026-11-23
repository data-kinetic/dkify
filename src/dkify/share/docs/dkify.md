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

## Workflows and step kinds

```sh
dkify workflow plan workflows/attention           # lanes, models and kinds; offline
dkify workflow run workflows/attention --dry-run  # the same validation; writes nothing
dkify workflow run workflows/attention            # dispatch each step and record it
dkify workflow run workflows/attention --stub     # gates only; no model is called
```

- A step names a lane (`fast`, `mid`, `premium`, `judge`), never a model: the lane resolves to the first agent in
  `agents` order that has a `[lanes.<lane>.<agent>]` pin. An unpinned lane fails `plan` and `run` before any dispatch,
  naming the lane and the agents checked.
- `kind: "<plugin>.<kind>"` makes a step's work a plugin's declared kind. `plan` names the plugin that provides it and
  refuses a kind no installed plugin declares; an unreadable plugin is a refusal, never a fetch.
- A missing agent binary, an unreadable plugin or an unknown kind refuses `run` before the first dispatch, and no
  record is written. `--dry-run` performs the same checks.
- `.dk/runs/<run_id>/workflow.json` holds `executor` (the dkify version, and `sha`/`ref` on a stamped build) and one
  row per step: `state` (`ran`, `failed`, `skipped`), `exit`, `seconds`, `agent`, `model`, `kind`, `attempts` and
  `reason` (`budget`, `gate`, `output`, `runner`, `missing`). No plugin payload, input value or credential is stored.
- `budget.minutes` caps the step's wall clock, dispatch and gate together; a breach is a failure. `on_failure` is
  `stop` (every later step is `skipped`), `continue` (the run proceeds and still exits 1), or `retry` (one further
  attempt, recorded as `attempts: 2`).
- `dkify plugin exec <plugin> <kind> --input NAME=VALUE` runs one kind by hand in the plugin's own environment.
  `-- <args…>`, and a first argument the plugin does not declare as a kind, still pass raw arguments to its runtime
  entry.

## The gate budget

Every gate on the machine shares one slot budget (`[gates] budget`; 0 means half the cores), across projects, sessions
and swarm lanes, in arrival order. A gate that asks for no `workers` asks for **all** of it, so it runs alone: that is
how a full-suite gate is kept from fighting three parallel lanes for CPU, and it is a config decision, not a scheduler
one — declare the suite as an extra gate without `workers` in a `preset = "none"` project, and every other gate waits
its turn. A gate that finds no slot says so once and fails closed as `unavailable` rather than passing on a starved
run; a gate that times out records the budget's state beside the timeout, so a loaded machine is not read as a slow
gate.

## Routines

The daily clean-up crew: scheduled skills outside the spec pipeline. Each routine has one job, one tier and one
record, and a person may run any of them by hand at any time. Nothing in dkify schedules them; whichever scheduler the
repo uses calls the skill.

| Routine | Job | Tier | Cadence |
|---|---|---|---|
| `/dk-routine-triage` | re-check every open finding and issue the system owns against the tree; close with the proving sha, reopen a regression, fold duplicates | file | daily |
| `/dk-routine-prs` | classify every open PR; arm the green ones, update cancelled branches, nudge idle and file dirty ones | pr | 3× daily |
| `/dk-routine-hygiene` | intent shape and number collisions, stale specs, memory and docs drift; mechanical fixes by PR | pr | daily |
| `/dk-routine-ci` | red or flaky gates on the default branch, queue time, cancelled suites, publish jobs that did not fire | file | daily |
| `/dk-routine-closeout` | work sitting in a ref, worktree, issue or declared pin that the record does not account for | file | 2× weekly |
| `/dk-routine-sweep` | delete branches and prune worktrees the default branch provably contains; file the rest | sweep | weekly |
| `/dk-routine-digest` | one message from the last day's routine records: what was found, what needs a person | read | daily |
| `/dk-routine-system` | cluster and estate health; one finding per cause, and the prd pin PR only on a green soak | pr | 4× daily |
| `/dk-routine-factory` | the factory's own runs: attempts, red rate by station, judge disagreements, cost, stalls | file | daily |
| `/dk-routine-security` | adversarial security review; every finding reproduced or source-traced before it is filed | file | weekly |
| `/dk-routine-reliability` | agent work audited against the baseline: rollbacks, unverified edits, reverts, repeated fingerprints | file | monthly |
| `/dk-routine-evals` | run the eval suites that are due; decide each experiment by one PR | pr | daily |
| `/dk-routine-experiments` | propose bounded experiments from named findings; each graduates by PR or fails with its reason | pr | daily |

- **Tiers**: `read` writes nothing outside its record; `file` writes issues; `pr` also pushes its own branches, opens
  PRs and arms auto-merge on green; `sweep` deletes only what `git merge-base --is-ancestor` proves contained. No tier
  merges, pushes the default branch, applies to a cluster, moves prd or reads a secret value.
- **Enabling**: `[routines] enabled` in `.dk/config.toml` lists the routines the repo runs. Empty is the default and
  means none. `[routines.tiers]` raises or lowers a routine's ceiling; `[routines.budget]` caps the day's model spend.
- **The record**: `dk.routine-run.v1` under `.dk/runs/routines/<name>/`, never committed. `dkify routine show <name>`
  prints the latest; `dkify routine begin|source|action|finding|finish` is the contract every routine runs through, and
  a routine with a built-in runner also runs end to end as `dkify routine <name>`. `--dry-run` writes nothing a real
  run reads.
- **One cause, one issue**: everything a routine writes carries `<!-- dk-routine:<name>:<cause> -->`, and a second run
  on the same facts comments or does nothing. A run is never an issue.
- A routine that finds work worth building writes an intent; the spec pipeline picks it up like any other. A routine
  never builds a feature.

## Rules

- One task, one commit; one stage, one PR.
- A task is done when its gates pass, not when the code is written.
- Report a blocked task honestly; a missing proof stays an open gate.
- The workspace CLI is the one that matches the repo; do not trust a bare `dkify` from another install.