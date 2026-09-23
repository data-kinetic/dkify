# Distributor — Multi-Model Task Dispatcher

> Routes individual development tasks to the cheapest viable model, gates the
> output through lint/type/test + LLM-as-judge review, and auto-commits on
> success — or escalates up the chain on failure.

## TL;DR

| Action | Command |
|--------|---------|
| Annotate task with explicit model | `[model:opus] <task description>` |
| Auto-fill markers across tasks.md | `dkify distributor allocate <feature>` (or `/dk-allocate`) |
| Dispatch a single task | `dkd run --task T0042` (or `/dk-distribute`) |
| Dispatch a whole feature | `dkd run --feature 0042-auth` |
| See routing decision (no execution) | `dkd route --task "implement auth"` |
| Health check | `dkify distributor check` |
| Leaderboard / cost report | `dkd report` |

## How routing works

Resolution order on every dispatched task:

1. **Marker** — `[model:<alias>]` on the task wins.
2. **Allocate recommendation** — what `/dk-allocate` wrote to `tasks.routing.json`. With no matching `allocator.rules`, allocate recommends the kind route, so allocating never routes a task lower than step 3 would.
3. **`routes.by_task_kind`** — exact match on the task's kind: `[kind:<kind>]` on the row, else `[docs]` → docs, `[intent:verify]` → test, a `Setup` phase → setup, all-docs paths → docs, all-test paths → test, then the leading verb ("Refactor…", "Write tests…", "Document…"), else `code`. `review` is never a task kind; it names the reviewer.
4. **`routes.default`** — fallback when the kind has no route.

`routes.by_phase_label` was removed: kinds are total, so it was never reached. A config that still sets it loads, ignores it, and prints a warning.

If `routing.mode` is `leaderboard` or `hybrid` and the alias has ≥`cold_start_min_runs` runs in `.dk/telemetry/leaderboard.md`, the leaderboard's top performer for the (alias, kind) tuple may override.

`dkd route --feature <f> --explain <Tnnn>` prints which step won and where the kind came from.

## Verification loop

```
LLM loop ──▶ gates (ruff/mypy/pytest) ──▶ reviewer (LLM-as-judge, different family)
   │                                              │
   └── stuck-loop detector (3 consecutive          ├─ pass ──▶ auto-commit (Dkify identity)
       identical tool/error tuples halts run)     └─ fail ──▶ rollback + escalation_chain retry
```

## Providers

| Provider | Env var | Status |
|----------|---------|--------|
| `openrouter` | `OPENROUTER_API_KEY` | **Required.** Every default alias (flash, sonnet, opus, docs, judge) routes through it |
| `nvidia` | `NVIDIA_API_KEY` | Optional. Commented out in `distributor.yaml`; uncomment and add a model to use it |
| `openai` | `OPENAI_API_KEY` | Optional. Commented out in `distributor.yaml`; uncomment and add a model to use it |

## Configuration files

- `.dk/distributor.yaml` — providers, models, routes, policy, gates, escalation
- `.dk/prices.yaml` — per-alias unit costs for telemetry
- `.dk/gates.yaml` — gate command overrides (per-project)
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
| `[ATTRB]` | Commits use Dkify identity + canonical trailer |

`[CHEAP]`'s price/provider invariant describes dkify's shipped default roster, not every
possible registry — a project's own `.dk/distributor.yaml` is free to retune it.

See `.dk/memory/tags.md` for the full enforcement table.

## Disabling

```bash
dkify distributor disable     # writes mode: off into config; preserves files
```

To remove entirely, delete `.dk/distributor/`, `.dk/distributor.yaml`, `.dk/prices.yaml`, `.dk/gates.yaml`, and the `distributor:` block in `.dk/config.yaml`.

## More

- `docs/distributor.md` — complete reference
- `docs/commands.md` — `/dk-distribute`, `/dk-allocate` skill docs
