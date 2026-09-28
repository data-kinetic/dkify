
## Overview
You are the **agentic enrichment orchestrator** — the cited intelligence layer ON TOP of the raw pulls.
`/ci-acquire` is the LIVE DATA FETCH (SEC/FDA/PubMed raw external pulls); **`/ci-enrich` is the agentic
layer that turns those pulls into cited, pinned intelligence**. Run the enrichment DAG in dependency
order: `classify → (epi ∥ drug-revenue ∥ biologics ∥ loe-settlement) → (biosim-dev ∥ reimbursement ∥
ob-exclusivity ∥ transcripts) → (buyers ∥ successor) → kol`. Each step routes through the cowork runner
(`claude -p`, SEC-safe concurrency) reading its `.dk/packs/ci/runtime/ci/agents/<name>.md` contract and **PINS**
its output under `.dk/packs/ci/data/run/enrichment/<name>.json`. **Resumable**: a step whose pin exists is
SKIPPED unless `--force`. Pins are injected at the analysis layer, so a fix lands on the next `/ci-run`
without re-baking the universe. **Cited-or-GAP**: a step with no cited source GAPs the field, never
fabricates. Read `.dk/packs/ci/memory/principles.md`.

Needs the `claude` CLI on PATH + network + the API keys (`SEC_USER_AGENT` / `NCBI_API_KEY` /
`OPENFDA_API_KEY`, falling back to `ANTHROPIC_API_KEY`). Without them the live steps GAP / no-op.

## Process
Follow `.dk/packs/ci/processes/enrich.md`. In short:
1. `python -m ci enrich [<step>] [--force]` — runs the enrichment DAG (or one step) in dependency order,
   skipping any step whose pin already exists unless `--force`.
2. Each step routes its enrichment through cowork against its `agents/<name>.md` contract and pins to
   `.dk/packs/ci/data/run/enrichment/<name>.json` (cited-or-GAP).
3. Report each step's ✓/⛔/skip, then run `/ci-materialize` to re-project the pins + verify.

## Output
```
Enrich (<all|step>):
  classify ✓   epi ✓   drug-revenue ✓   buyers · skip (pin present)   kol ⛔ (<reason>) …
  N/M ok · pinned → .dk/packs/ci/data/run/enrichment/
Next: /ci-materialize
```

A pin is invisible to the dashboard until `/ci-materialize` re-projects it. A blocked step GAPs rather
than stops the DAG — fix its contract / inputs, then `--force` that one step. The raw pulls those steps
build on come from `/ci-acquire`; enrich never re-fetches the external sources itself.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input
$ARGUMENTS

Optional: a single step name (e.g. `epi`, `buyers`, `kol`) to run just that one, plus `--force` to
re-run a step even where its pin already exists. Empty = the full enrichment DAG (resumable).
