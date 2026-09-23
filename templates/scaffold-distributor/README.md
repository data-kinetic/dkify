# dkd — Multi-model task distributor

`dkd` selects configured provider models and invokes them through dkify's verified
execution lifecycle. Task completion requires refinement evidence, task-owned output,
configured gates and an independent reviewer before a commit. Failed gates recover
only task-owned work; deferred and conflicting work remain available for recovery.

## Install

Enable the distributor with `dkify distributor enable`, upgrade its scaffold, then
run `bash .dk/scripts/bash/distributor-bootstrap.sh`. The installed dkify engine and
distributor runtime must be compatible; the bootstrap verifies the shared import.

## Commands

| Command | Behavior |
|---|---|
| `dkd route T001 --feature example` | Explain the current execution route without provider calls. |
| `dkd allocate example` | Write recommendations to `tasks.routing.json`, preserving `tasks.md`. |
| `dkd run T001 --feature example` | Execute one task with gates, review and scoped recovery. |
| `dkd run --feature example --parallel 2` | Execute valid dependency-graph waves. |
| `dkd run --feature example --plan-first` | Evaluate assignments before execution, retaining them separately from task content. |
| `dkd run --feature example --dry-run` | Preview only; no paid planner or recommendation writes. |
| `dkd bench --suite quick` | Execute a small real benchmark suite against configured models. |
| `dkd score` | Show observed task-kind performance. Catalog availability is not benchmark evidence. |
| `dkd report` | Aggregate execution telemetry. |

Explicit `[model:alias]` task pins retain precedence. Generated recommendations are
stored with the source task hash and ignored if stale. Older `[model-auto:alias]`
annotations remain readable. `--force` refreshes recommendations and preserves pins.

Feature execution requires an up-to-date dependency graph; build it with
`dkify graph build`. Routing recommendations do not modify certified task content.

`--parallel` runs each task in its own git worktree, so it reads that worktree's
COMMITTED `.dk/gates.yaml` — an uncommitted edit to gates.yaml applies only to sequential
runs (no `--parallel`, or a `[P]`-free wave). This matches swarm.

## Configuration and accounting

`.dk/distributor.yaml` contains providers, aliases, routes, gate and execution policy.
`.dk/prices.yaml` supplies per-alias prices, with the older distributor-local table
accepted as a fallback. `.dk/routing.yaml` enables shared quality/cost selection;
shadow mode is the default for opted-in routing.

`policy.budget_usd_per_run` covers planner, worker, reviewer, retries and concurrent
feature work. Calls reserve their maximum estimated cost before dispatch. Missing
prices prevent spending under a cap. Missing usage retains the reservation rather
than treating an interrupted call as free. Shared process scopes persist reservations
so an interrupted child cannot reset the parent's allowance. Recorded dollar amounts
are calculated from the configured price table; they are not provider invoices.

Each call checks the full request plus output allowance against the configured model
context window. Context estimates intentionally use a conservative byte upper bound.
A conservative refusal can be resolved by reducing context/output or choosing a larger
model; it never silently truncates requirements or skips verification.

## Verification

Run `pytest templates/scaffold-distributor/tests` from the dkify source checkout.
The root distributor fidelity tests additionally exercise scoped lifecycle recovery,
review, real gates and commits, dry-run behavior, routing and cross-process budgets.
No live provider execution is implied by these deterministic tests.
