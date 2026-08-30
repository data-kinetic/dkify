# dkd — Multi-Model Task Distributor

`dkd` routes individual tasks from a `tasks.md` file to specific LLM "sub-agents" (NVIDIA-hosted implementers, OpenAI reviewer), runs each task through a verification gate (lint/type/test + LLM-as-judge), auto-commits on success with the project's bot identity, and continuously baselines per-model performance.

## Status

In active development. See `../specs/001-distributor/` for the full spec, plan, and tasks.

## Install

See [`../specs/001-distributor/quickstart.md`](../specs/001-distributor/quickstart.md).

```sh
uv tool install --from .dk/distributor dkd
dkd --version
dkd route --list-models
```

## Subcommands

| Command | Use |
|---|---|
| `dkd route <task_id>` | Show which model would handle the task (no API calls). |
| `dkd route --list-models` | Probe each provider's `/v1/models` and verify aliases. |
| `dkd run <task_id>` | Execute a task through loop → gate → reviewer → commit. |
| `dkd run --feature <name> --parallel N` | Walk a feature's tasks honoring `[P]`. |
| `dkd gate` | Run only the project's gate commands against the current diff. |
| `dkd review <task_id>` | Re-run the reviewer pass on the last run's diff. |
| `dkd bench --suite full` | Cross-model baseline matrix. |
| `dkd report` | Aggregate telemetry into `.dk/telemetry/leaderboard.md`. |

## Configuration

`.dk/distributor.yaml` — model registry, routes, policy, gates.
`.dk/distributor/prices.yaml` — per-alias pricing for telemetry cost estimates.

## Tags

This package is governed by:
`[TYPED]`, `[NOLOG]`, `[DRYBK]`, `[TESTE]`, `[NOPSH]`, `[NOMDL]`, `[FAMLY]`, `[ATTRB]`.
See `.dk/memory/tags.md`.
