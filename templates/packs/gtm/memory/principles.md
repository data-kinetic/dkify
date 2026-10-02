# gtm — principles

> Canonical rules for the growth-model / GTM / investment-case harness. Every `gtm.*` command reads
> this. **Simple, complete, senior** — plus rules for building a credible, fundable business model.

## The Bar

1. **Simple** — an investor-ready model. No vanity metrics; the math an analyst can follow.
2. **Complete** — every driver assumed or sourced; no hand-waving from traction to ARR to valuation.
3. **Senior** — would a lead investor's diligence team trust this model and its assumptions?

## Data-integrity rules (non-negotiable)

1. **Every figure traces to a source.** Pipeline → CRM (record IDs); burn/CAC → the spend store;
   pricing/scenarios → `config.yaml` (which traces to your pricing model/deck); valuation → the
   cap-table engine. Anything else is `[ASSUMPTION]` and labeled as such.
2. **Bottoms-up, not top-down.** ARR builds from pipeline × pricing × scenario assumptions — never a
   round number reverse-engineered to hit a valuation.
3. **One canonical raise.** If the repo has conflicting raise figures, use `raise.canonical`.
   `gtm-validate` reconciles the rest (`raise.other_figures_seen`); never silently mix them.
4. **Reuse the engine.** Forecast (runway/burn) and valuation (ARR×multiple, reconcile) come from your
   cap-table engine. The growth model produces its **inputs** (`arrRampQuarterly`, `monthlyBurn`) and
   consumes its **outputs** — it does not reimplement cap-table math.
5. **Separate confirmed vs projected.** Actuals (CRM pipeline, bank burn) are labeled distinctly from
   modeled/scenario figures. Never blur them in a memo.
6. **State the thesis honestly.** If the efficiency/AI-native thesis is part of the story, state it with
   its evidence; don't overclaim.

## Security & privacy

1. **Read-only CRM.** Pull pipeline/deals only (via the CRM's CLI/MCP) — never mutate the CRM.
2. **Raw data stays local.** CRM + target-universe snapshots and the model DB live in `data/`
   (gitignored). Only the derived `outputs/gtm/` reports + dashboard definitions are committed.
3. **No secrets in reports.** DB passwords and the Metabase admin password are never printed or
   committed; they live in `.env.local` / the machine-global services state.

## Process rules

- **Idempotent.** Re-running a command for a period overwrites that report/run cleanly; the DB upserts
  by run date.
- **Snapshot then compute.** `gtm-crm` pulls the CRM and writes a snapshot to `data/`; the Python runtime
  computes from the snapshot + config (the MCP isn't callable from the runtime).
- **Validate before quoting.** A figure isn't investor-ready until `gtm-validate` traces it to a source.
- **Record surprises** in `memory/lessons.md`; reconciliations/decisions in `memory/decisions.md` (G0xx).
