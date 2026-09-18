# Distributor — Multi-Model Task Dispatcher

> Routes individual development tasks to the cheapest viable model, gates the
> output through lint/type/test + LLM-as-judge review, and auto-commits on
> success — or escalates up the chain on failure.

## TL;DR

| Action | Command |
|--------|---------|
| Annotate task with explicit model | `[model:claude-sonnet-impl] <task description>` |
| Auto-fill markers across tasks.md | `dkify distributor allocate <feature>` (or `/dk-allocate`) |
| Dispatch a single task | `dkd run --task T0042` (or `/dk-distribute`) |
| Dispatch a whole feature | `dkd run --feature 0042-auth` |
| See routing decision (no execution) | `dkd route --task "implement auth"` |
| Health check | `dkify distributor check` |
| Leaderboard / cost report | `dkd report` |

## How routing works

Resolution order on every dispatched task:

1. **Marker** — `[model:<alias>]` on the task wins.
2. **`routes.by_task_kind`** — exact match on the inferred kind (`code`, `refactor`, `docs`, `test`, `setup`, `review`).
3. **`routes.by_phase_label`** — substring match on the verbatim phase heading (e.g. `User Story` → premium tier).
4. **`routes.default`** — cost-floor fallback (`deepseek-flash` by default).

If `routing.mode` is `leaderboard` or `hybrid` and the alias has ≥`cold_start_min_runs` runs in `.dk/telemetry/leaderboard.md`, the leaderboard's top performer for the (alias, kind) tuple may override.

## Verification loop

```
LLM loop ──▶ gates (ruff/mypy/pytest) ──▶ reviewer (LLM-as-judge, different family)
   │                                              │
   └── stuck-loop detector (3 consecutive          ├─ pass ──▶ auto-commit (Dkify identity)
       identical tool/error tuples halts run)     └─ fail ──▶ rollback + escalation_chain retry
```

## Providers

| Provider | Env var | Best for |
|----------|---------|----------|
| `nvidia` | `NVIDIA_API_KEY` | Cost-floor implementers (deepseek-flash, qwen-coder-480b) |
| `openai` | `OPENAI_API_KEY` | Direct OpenAI access (rare; prefer openrouter) |
| `openrouter` | `OPENROUTER_API_KEY` | Frontier models (Claude, GPT, Gemini, Grok) via single endpoint |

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
| `[CHEAP]` | Default routes resolve to a `cheap`-tagged alias |
| `[ATTRB]` | Commits use Dkify identity + canonical trailer |

See `.dk/memory/tags.md` for the full enforcement table.

## Disabling

```bash
dkify distributor disable     # writes mode: off into config; preserves files
```

To remove entirely, delete `.dk/distributor/`, `.dk/distributor.yaml`, `.dk/prices.yaml`, `.dk/gates.yaml`, and the `distributor:` block in `.dk/config.yaml`.

## More

- `docs/distributor.md` — complete reference
- `docs/commands.md` — `/dk-distribute`, `/dk-allocate` skill docs
