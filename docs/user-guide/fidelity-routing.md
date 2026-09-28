# Fidelity, routing and verification

[NOLOG] Routing records contain decisions and evidence hashes, not source text,
credentials or microphone recordings.

## Execution

`dkify distributor run` retains its public command but now uses the same task
lifecycle as `dkify implement`: refinement, gate preflight, scoped ownership,
independent review, deferred work preservation and authoritative completion.
A feature run needs a current dependency graph. Build/refine the feature before
dispatch; missing evidence is not bypassed to make a run start.

`dkify distributor allocate` writes `tasks.routing.json` beside the task list.
Recommendations are bound to the exact task bytes and ignored when stale. They
do not modify the certified task list. Existing `[model:<lane>]` markers remain
explicit choices, including when allocation uses `--force`. Allocation also writes a
`fallbacks` map: each row's retry lane, one rung above its first (#414).

## Lanes

Every model is named by a **lane** — `fast`, `docs`, `mid`, `premium`, and `judge` for
dkd's reviewer — defined once in `dkd/lanes.py` and mapped per backend in
`.dk/models.yaml`: one column per agent CLI and a `dkd` column (dkd's registry). A
row's `[model:<lane>]` is that task's first model on the engine and on dkd, whether or
not `.dk/routing.yaml` exists; when it does, the lane is routed as the row's marker and
must be one of the policy's candidates for the agent. Pre-3.0 names (`impl-mid`,
`sonnet`, …) are read as their lane, and candidates written with them match. See
[Which model a task runs on](implement.md#which-model-a-task-runs-on).

The provider runtime delegates execution to the invoking installed dkify engine.
After changing Python minor versions, use `dkify distributor bootstrap --force`;
mixing provider extension modules built for another Python ABI is refused.

## Opt-in policy

Existing projects retain their routes until `.dk/routing.yaml` is configured.
Start in shadow mode. For example, the following names an existing scaffold
alias without inventing a model price or benchmark result:

```yaml
schema: dk.routing.v1
mode: shadow
defaults:
  codex: premium
min_samples: 20
pass_rate_floor: 0.9
output_tokens: 4096
candidates:
  - agent: codex
    alias: premium
    family: openai
    billing: subscription
    context_window: null # set to the verified capacity of this model/build
    mean_cost_usd: null
    review_cost_usd: null
```

Add candidates for configured agent aliases, including Goose providers backed by
APIs or local inference. `agent: dkd` identifies a direct API lane — the `dkd`
column of `.dk/models.yaml` (or an extra alias in `.dk/distributor.yaml`); its
credentials and context capacity come from that registry. `defaults` can name a baseline for each initiating agent. Direct
execution remains a runtime adapter, not an eighth scaffold format.

Candidates can declare observed `pass_rate`, `samples`, `mean_cost_usd`,
`retry_cost_usd`, `review_cost_usd`, `input_per_million`, `output_per_million`,
`quota_remaining`, `available` and `tools`. These are data supplied by the
operator, not measurements created by configuration. Missing prices, quality
or context limits remain unknown. Do not enter zero to mean unknown.

Optional `history: {days: 30}` derives worker quality/cost from recent local
ledger records matching model identity, task kind, complexity, risk and context
size. Successful code evidence requires recorded passing gates and a commit.
History does not manufacture reviewer cost or subscription prices. Explicit
model-specific reasoning settings are rejected until an adapter can honor them;
the decision records `reasoning: null` rather than pretending a setting was used.

Preview without provider calls or a new run record:

```bash
dkify routing preview dk-implement --agent codex --arguments '001-feature T001'
dkify routing preview dk-plan --agent codex --arguments '001-feature'
```

Selection filters capability, tools, availability, context and quality before
comparing expected cost per verified completion. Context assessment uses a
conservative UTF-8 byte estimate plus output allowance. Required instructions
are retained. Evidence caching is memory-only and invalidated by changed input
or policy hashes. Uncertain work receives conservative capability requirements;
assessment does not silently spend on an evaluator model.

The pipeline selects reviewers independently. A reviewer call is never routed
back through the implementer optimizer. Cross-executor provider review requires
explicit, different model families; missing family evidence refuses the route.

## Promotion and budgets

Run a representative, independently checked benchmark corpus with the existing
`dkd bench` command. Its matrix includes actual known cost, latency and retries.
Catalog discovery (`dkify models review`) is separate: `--live` saves catalog
observations and never inserts fabricated performance scores.

```bash
dkify routing compare .dk/bench/matrix.json --baseline baseline --candidate candidate
```

The comparison requires paired passing cases, known metrics, lower total cost,
no retry regression and bounded latency. Missing/failed cases are visible and
do not qualify. To use that evidence, configure:

```yaml
mode: active
promotion:
  matrix: .dk/bench/matrix.json
  baseline: baseline
  candidate: candidate
  min_cases: 20
  max_latency_ratio: 1.1
```

Use your actual aliases and matrix location. Without eligible measured evidence,
an active request remains shadow. An eligible comparison only covers its named
baseline/candidate pair; it is not blanket approval for other models.

Metered calls reserve spend before dispatch, including planner, workers, review,
escalation and benchmarks. Direct task/phase subprocesses share reservations by
root run identity, including across restarts. Unknown prices fail closed under
a cap; lost usage retains the reservation. Fix the missing receipt rather than
assuming a failed request was free.

Native agent subscriptions and opaque provider usage have **advisory aggregate
limits**. A native per-invocation budget flag is not a cross-agent spending cap.
Each run records its scope, configured amount and enforcement class. Mixed
execution does not imply a hard ceiling over opaque native calls.

## Acceptance inventory

`dkify fidelity report` inventories all canonical commands, supported agent
renderings, packs and runtime surfaces. Status defaults to `not_exercised`.
`--evidence evidence.json` accepts objects keyed by the inventory capability IDs.
Each entry has `status`, optional `note`, and an `evidence` array. Each reference
contains `path` (relative to the evidence JSON), `sha256` (`sha256:` plus digest),
`observed_at` (timezone-aware timestamp), `kind` (`test`, `live`, `hardware`, or
`review`), `outcome` (`passed` or `failed`), and `facets` drawn from `inputs`,
`outputs`, `side_effects`, and `recovery`. Files must exist within that directory
and match their hashes. Verified status requires passing evidence for all four
facets; failed status requires a failed observation. Keep the source revision,
commands, logs and live/hardware limitations in those retained files. The
inventory also lists profiles, individual renderings and group acceptance
contracts; declarations alone never establish verification.

See [fleet updates](fleet-updates.md) for accepted release artifacts and proposal
binding. `dkify goose-voice doctor` reports whether the installed binary carries
the maintained native patch; setup/build instructions and manual release gates
ship with the patch under `dkify/integrations/goose_voice/`.
