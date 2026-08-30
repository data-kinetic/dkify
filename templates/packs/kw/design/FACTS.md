---
version: 0.1.0
name: Canonical Figures (example)
as_of: "2026-01-01"
example:
  headline_count: 100
  target_total_usd: 1000000
---

# Canonical Figures

**Example Org · as of 2026-01-01 · confidential**

> The single source of truth for the numbers that recur across every track.
> Same two-layer pattern as a DESIGN.md (tokens + rationale) — but this is a
> **figures ledger, not a visual design system.** Populated docs reference these
> as `{example.headline_count}`-style tokens; `lint-design.sh --facts`
> reconciles every mapped token against `config.yaml: figures` (the `drift` rule)
> so the tracks can never quietly disagree. Honors
> `.dk/packs/kw/memory/principles.md`: every figure traces to a dataset or a document.
>
> TODO: replace the `example.*` tokens below with your own canonical figures,
> and mirror them under `config.yaml: figures` + `design.reconcile`.

## Figures

| Token | Value | Meaning |
|---|---|---|
| `{example.headline_count}` | 100 | Example headline count (replace) |
| `{example.target_total_usd}` | $1,000,000 | Example target total (replace) |

## Provenance

- Each mapped figure must equal its `config.yaml: figures` key — the `drift` lint
  asserts this. State here, per figure, whether it comes from a computed dataset
  or a discovered/executed document.

## Reconciliation

> When two sources disagree on a figure, carry **both** values here, labeled,
> with the governing decision ID from `memory/decisions.md`. The `drift` rule
> reconciles only the mapped (config-backed) token; never silently merge.

_No reconciliation needed yet._

## Open items

- [ ] Replace the `example.*` figures with the real canonical numbers for your
  corpus (and update `config.yaml` + `design.reconcile` in lock-step).

## Sources

See `.dk/packs/kw/memory/sources.md`, `memory/decisions.md`, and each track's
`source-map.md`.
