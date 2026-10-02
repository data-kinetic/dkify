# Process — `/ci-enrich` (the agentic enrichment DAG)

Turn the raw external pulls into cited, pinned intelligence. `/ci-acquire` is the LIVE DATA FETCH
(SEC/FDA/PubMed raw pulls); **`/ci-enrich` is the agentic layer on top** that routes each step through the
cowork runner against an agent contract and pins a cited artifact. Read `.dk/packs/ci/memory/principles.md`
first.

## The dependency DAG
```
classify
  → (epi ∥ drug-revenue ∥ biologics ∥ loe-settlement)
    → (biosim-dev ∥ reimbursement ∥ ob-exclusivity ∥ transcripts)
      → (buyers ∥ successor)
        → kol
```
Steps within a tier run together (cowork bounds the SEC-safe concurrency); a tier waits on the one above
it. The orchestrator owns the ORDER + the resume/skip; the cowork runner owns the concurrency.

## The pins (`.dk/packs/ci/data/run/enrichment/<name>.json`)
Each step pins its output; the pin file is what "done" means:
- `epi` → `epi_named.json`   · `biosim-dev` → `biosim_pipeline.json`   · `reimbursement` → `reimbursement.json`
- `ob-exclusivity` → `ob_exclusivity.json`   · `transcripts` → `earnings.json`   · `buyers` → `buyers_named.json`
- `successor` → `successors.json`   · `kol` → `people.json`
(`classify` / `drug-revenue` / `biologics` write into the run state rather than a standalone pin.)

## The cowork + cited-or-GAP contract
- Every step routes its enrichment through cowork (`claude -p`, Max subscription) reading its
  `.dk/packs/ci/runtime/ci/agents/<name>.md` contract — never a metered model API, never the distributor.
- **Cited-or-GAP**: a step with no cited source GAPs the field, never fabricates. A GAP is a valid output.

## The resume / skip rule
A step whose pin already exists is **SKIPPED** unless `--force`. So a re-run only does the missing steps;
`--force` (optionally with a single step name) re-runs even where a pin is present. A blocked step is
recorded ⛔ but does NOT stop the DAG — the other steps still run.

## Steps
1. `python -m ci enrich [<step>] [--force]` — runs the DAG (or one named step) in dependency order,
   skipping pinned steps unless `--force`.
2. Report each step's ✓ / ⛔ / skip and where each pin landed.
3. Run `/ci-materialize` afterward to re-project the pins into the analysis layer + verify in the API —
   a pin is invisible to the dashboard until then.

## Prerequisites
- The `claude` CLI on PATH + network + the API keys (`SEC_USER_AGENT` / `NCBI_API_KEY` / `OPENFDA_API_KEY`,
  falling back to `ANTHROPIC_API_KEY`). Without them the live steps GAP / no-op.

## Config keys
- `config.yaml: read_allowlist` — the allow-listed hosts the steps may reach.
- `CI_COWORK_CONCURRENCY` (default 2) — the single SEC-safe external fan-out cap (tune here, never per-step).

## Failure handling
- **A blocked step GAPs, it does not stop the DAG.** Fix its contract / inputs, then `--force` that one
  step — don't re-bake the whole universe.
- **A pin changes nothing the dashboard serves until `/ci-materialize`.** Always re-project after enrich.
- **Never widen concurrency per-step** — SEC rate-limits bursts; the cap is central.
- This is the agentic layer, NOT the raw fetch (`/ci-acquire`) and NOT the deterministic DAG (`/ci-run`).
