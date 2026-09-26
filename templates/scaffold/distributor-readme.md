# Distributor — Multi-Model Task Dispatcher

> Routes individual development tasks to the cheapest viable model, gates the
> output through lint/type/test + LLM-as-judge review, and auto-commits on
> success — or escalates up the chain on failure.

## TL;DR

| Action | Command |
|--------|---------|
| Annotate task with explicit model | `[model:premium] <task description>` (lanes: fast, docs, mid, premium) |
| Name the lane a failed task retries on | `[fallback:premium]` on the row (or let `/dk-allocate` write it) |
| Force every task onto one lane | `dkd run --feature 0042-auth --force-model mid` (pins; no escalation) |
| Auto-fill markers across tasks.md | `dkify distributor allocate <feature>` (or `/dk-allocate`) |
| Dispatch a single task | `dkd run --task T0042` (or `/dk-distribute`) |
| Dispatch a whole feature | `dkd run --feature 0042-auth` |
| See routing decision (no execution) | `dkd route --task "implement auth"` |
| Health check | `dkify distributor check` |
| Leaderboard / cost report | `dkd report` |

## How routing works

Resolution order on every dispatched task:

Models are **lanes** — `fast`, `docs`, `mid`, `premium`, and `judge` for the reviewer —
mapped once in `.dk/models.yaml`, whose `dkd` column is this registry (#414). The same
lane names the agent CLIs' models for `dkify implement`, so an allocation means the same
capability on both paths. Pre-3.0 names (`flash`, `sonnet`, `opus`) still resolve.

0. **`--force-model <lane>`** — every task, pinned (no escalation). Overrides everything
   below, and says so.
1. **`[model:<lane>]` marker** — an explicit marker on the task row always wins over the
   rest.
2. **Recommendation** — what `/dk-allocate` wrote to `tasks.routing.json` (*only* when an `allocator.rules` entry actually matched that row; a row with no matching rule gets nothing written for it, so step 3 keeps deciding it — see below), or an inline `[model-auto:<alias>]` on the row. When both exist, the sidecar wins.
3. **`routes.by_task_kind`** — exact match on the task's kind: `[kind:<kind>]` on the row, else `[docs]` → docs, `[intent:verify]` → test, a `Setup` phase → setup, all-docs paths → docs, all-test paths → test, then the leading verb ("Refactor…", "Write tests…", "Document…"), else `code`. `review` is never a task kind; it names the reviewer.
4. **`routes.default`** — fallback when the kind has no route.

An allocator rule can route a task *above or below* its kind route — the rule table is arbitrary, and dkd doesn't compare the two. The rules dkd ships with only ever route up (e.g. bump to `premium` on high complexity/risk); nothing stops a project's own rules from routing a row cheaper than `routes.by_task_kind` would. Because an unmatched row is never persisted (step 2 above), editing `routes.by_task_kind` after `/dk-allocate` has already run still changes every row that no rule claimed.

`routes.by_phase_label` was removed: kinds are total, so it was never reached. A config that still sets it loads, ignores it, and prints a warning.

**When a task fails** for a model reason, it retries on its row's `[fallback:<lane>]` first
(what `/dk-allocate` writes to the sidecar's `fallbacks`, or a marker on the row), then one
rung up `escalation_chain.<kind>` — never down. `--escalate-to <lane>` replaces both with
one lane; `--no-escalate` gives one attempt.

If `routing.mode` is `leaderboard` or `hybrid` and the alias has ≥`cold_start_min_runs` runs in `.dk/telemetry/leaderboard.md`, the leaderboard's top performer for the (alias, kind) tuple may override steps 2–4 (never an explicit `[model:]` pin). Hybrid mode falls back to the static order above until a cell clears `cold_start_min_runs`.

`dkd route --feature <f> --explain <Tnnn>` prints which step won and where the kind came from.

## Verification loop

```
LLM loop ──▶ gates (ruff/mypy/pytest) ──▶ reviewer (LLM-as-judge, different family)
   │                                              │
   └── stuck-loop detector (3 consecutive          ├─ pass ──▶ auto-commit (attribution.md)
       identical tool/error tuples halts run)     └─ fail ──▶ rollback + escalation_chain retry
```

## Providers

| Provider | Env var | Status |
|----------|---------|--------|
| `openrouter` | `OPENROUTER_API_KEY` | **Required.** Every default lane (fast, docs, mid, premium, judge) routes through it |
| `nvidia` | `NVIDIA_API_KEY` | Optional. Commented out in `distributor.yaml`; uncomment and add a model to use it |
| `openai` | `OPENAI_API_KEY` | Optional. Commented out in `distributor.yaml`; uncomment and add a model to use it |

### OpenRouter host preferences

One OpenRouter model id is served by many hosts, some at fp4. dkd sends OpenRouter's `provider`
routing object on every implementer and reviewer request. Default, when you set nothing:

```yaml
providers:
  openrouter:
    provider_preferences:
      quantizations: [fp8, fp16, bf16, fp32, unknown]   # no fp4/int4/int8/fp6
      require_parameters: false                         # see note below
      allow_fallbacks: true
```

`unknown` must stay in the list: OpenRouter reports every Anthropic, OpenAI and Google endpoint
as `unknown`, and dropping it leaves those models with no host.

`require_parameters` defaults to `false`, not `true`. OpenRouter's public catalogue
(`GET https://openrouter.ai/api/v1/models`, `supported_parameters`, checked 2026-09-23) shows
that `anthropic/claude-sonnet-5` and `openai/gpt-6-sol` do not list `temperature`, and that
*none* of the five shipped roster models list `stream_options` — both of which dkd always
sends. With `require_parameters: true`, OpenRouter refuses to route to any host that doesn't
support every parameter in the request, so live requests to the default roster would fail
outright. Turn it on per-provider or per-model once you know your own parameter set clears it.

Set the provider block to `{}` to send no preferences at all (a model under it still gets
nothing unless the model sets its own block). A model's `provider_preferences` merges KEY BY
KEY over the provider's: `models.fast.dkd.provider_preferences: {order: [deepinfra], allow_fallbacks: false}` (in `.dk/models.yaml`)
keeps the provider's `quantizations` but replaces `allow_fallbacks` and adds `order`. A list
value REPLACES the provider's list — it does not union with it, so a model that only wants to
add one host to `order` must repeat the provider's `quantizations` (or any other list key) it
still wants. A model can also turn an individual provider-level key back off, e.g.
`models.premium.dkd.provider_preferences: {require_parameters: false}` when the provider block turned
it on. Keys: `order`, `only`, `ignore`, `quantizations`, `sort`
(`price|throughput|latency`), `allow_fallbacks`, `require_parameters`, `data_collection`
(`allow|deny`), `zdr`, `max_price` (a mapping of `prompt`/`completion`/`request`/`image` to a
non-negative per-unit ceiling). An unknown key, a value of the wrong shape (a string where
a list is expected, say), or an empty `quantizations: []` (omit the key instead, for no
filter) fails at load.

### Reasoning effort

Every alias with `thinking: true` sends OpenRouter a `reasoning` object on each request
(`extra_body: {reasoning: {effort: "medium"}}` by default — see `kwargs_for` in
`dkd/agent/thinking.py`). Set an optional per-lane `reasoning_effort:` to change it:

```yaml
# .dk/models.yaml
models:
  premium:
    dkd:
      thinking: true
      reasoning_effort: high   # low | medium | high — default: medium
```

OpenRouter maps `effort` to each upstream's own knob (Anthropic/Gemini thinking-token
budgets, OpenAI's own `reasoning_effort`). Only `low`, `medium` and `high` are accepted; any
other value fails at load with a `RegistryError` naming the alias, rather than being sent to
OpenRouter unchecked. A model with `thinking: false` ignores `reasoning_effort` entirely (no
reasoning kwarg is sent at all).

`temperature` is omitted from the request whenever a model actually sends a reasoning kwarg —
Anthropic via OpenRouter rejects `temperature` alongside `reasoning`. `max_tokens` is also
raised from 8192 to 16384 in that case: at effort `medium`, OpenRouter gives thinking about
half of `max_tokens`, and 8192 would leave only ~4k for the visible output and tool-call
arguments.

## Configuration files

- `.dk/models.yaml` — the lanes, mapped per backend; the `dkd` column is dkd's registry
- `.dk/distributor.yaml` — providers, routes, policy, escalation (and any extra alias)
- `.dk/prices.yaml` — per-lane unit costs for telemetry
- `.dk/gates.yaml` — the verification gates, the same file `dkify implement` and swarm run
- `.dk/distributor/` — vendored Python runtime (`dkd` CLI)
- `.dk/telemetry/leaderboard.md` — per-(alias, kind) success rate
- `.dk/telemetry/runs/*.json` — detailed run logs

## Principle tags (CI-enforced when distributor is on)

| Tag | Constraint |
|-----|-----------|
| `[TYPED]` | Strict typing — no `Any` escape hatches |
| `[NOLOG]` | No API keys, secrets, or PII in logs/transcripts |
| `[DRYBK]` | `--dry-run` mandatory on `dkd run` |
| `[TESTE]` | Every public function has a test |
| `[NOPSH]` | Dispatcher source MUST NOT call `git push` |
| `[NOMDL]` | Commit subject/body MUST NOT contain LLM model names |
| `[FAMLY]` | Reviewer's `family:*` MUST differ from implementer's |
| `[CHEAP]` | setup/test start on a `cheap` alias; escalation chains only climb in price and stay on one provider |
| `[ATTRB]` | Commits use the author and trailer `.dk/memory/attribution.md` names |

`[CHEAP]`'s price/provider invariant describes dkify's shipped default roster, not every
possible registry — a project's own `.dk/distributor.yaml` is free to retune it.

See `.dk/memory/tags.md` for the full enforcement table.

## Disabling

```bash
dkify distributor disable     # writes mode: off into config; preserves files
```

To remove entirely, delete `.dk/distributor/`, `.dk/distributor.yaml`, `.dk/prices.yaml`, and the `distributor:` block in `.dk/config.yaml`. Keep `.dk/gates.yaml`: it is the gate file for the whole engine (`dkify implement`, the swarm and `dkd`), not the distributor's alone.

## More

- `docs/distributor.md` — complete reference
- `docs/commands.md` — `/dk-distribute`, `/dk-allocate` skill docs
