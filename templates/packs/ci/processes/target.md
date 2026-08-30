# Process — `/ci.target` (add a target to the live universe, end-to-end)

Add a drug or a company to the **live universe** with no hand-edit of any pipeline file. A thin
orchestrator — every mechanic already exists (discover, run, materialize, validate, cowork); the judgment
lives in the agent contracts + the gate. Read `.dk/packs/ci/memory/principles.md` first.

## The chain (`add` / `build`)
```
resolve+grain-detect (cowork)
  → verify live (SEC revenue + Orange-Book LOE, cited-or-GAP)
    → idempotent admit
      → full deterministic re-rank (ci run rerank, network=none)
        → targeted cowork enrichment of the new molecule(s)
          → materialize a DRAFT snapshot (is_live=false)
            → mandatory target gate + adversarial cowork pass
              → promote to live  (unless --review)
```
- **resolve** — freeform text → grain (drug vs company) + identity via the company-resolver cowork agent;
  the ticker is validated against SEC's real filer list (an unlisted ticker becomes an honest GAP).
- **verify** — drug grain → one molecule; company grain → the filer's cliff set. Cited-or-GAP throughout.
- **admit** — idempotent: a re-add updates the existing row, never duplicates.
- **re-rank** — the full deterministic DAG re-ranks over the pinned snapshot (no whole-universe re-acquire).
- **enrich** — targeted cowork enrichment of just the new molecule(s).
- **materialize DRAFT → gate → promote** — a DRAFT (`is_live=false`) is materialized, the **mandatory
  target gate** (deterministic, no network/no model API) runs + an adversarial gap-auditor cowork pass;
  only a clean verdict promotes to live.

## The verbs
- `add "<x>" [--review] [--deck] [--hubspot]` — one drug or a whole company, e2e to a new live snapshot.
  `--review` leaves the verified DRAFT for a manual `promote`; `--deck` also builds the gated client deck;
  `--hubspot` also syncs CRM (dry-run unless `CI_HUBSPOT_ENABLE=1` + token).
- `stage "<x>"` — admit + queue for a batch build (idempotent: one entry per key).
- `build [--review|--deck|--hubspot]` — build everything staged into ONE snapshot; clears the queue on a
  promoted build.
- `promote <run_id>` — flip a reviewed DRAFT live.
- `list` — added / staged targets + the current live snapshot.

## DRAFT vs live
A failed target gate (or `--review`) keeps the snapshot a **DRAFT** (`is_live=false`) — it can never
clobber the live snapshot. Only a clean gate + an explicit `promote` flips one live.

## Steps
1. `python -m ci target add "<drug|company>" [flags]` (or `stage` / `build` / `promote` / `list`).
2. On a gate FAIL, read the printed cited failures + any adversarial finding; fix the root cause, re-run.
3. Report the admitted target(s), the draft/live snapshot id, and the gate verdict.

## Prerequisites
- Network + the `claude` CLI on PATH + a provisioned DB (it materializes). Live-universe (`CI_LIVE_UNIVERSE=1`).

## Config keys
- `config.yaml: discovery.deep_enrich_top` — how deep the targeted enrichment goes.
- `config.yaml: gates.target` — the mandatory pre-promotion gate contract.

## Failure handling
- **A failed gate keeps the snapshot a DRAFT, never promoted.** The data or its citation is wrong — fix
  the cause, don't re-run blindly.
- **Admission is idempotent** — re-adding a target updates, never duplicates.
- **Cited-or-GAP admission** — a molecule with no substring-verified revenue is admitted GAP/unranked with
  a reason, never fabricated.
