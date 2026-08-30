---
version: [SEMVER e.g. 0.1.0]
name: [ORG] — Canonical Figures
as_of: "[YYYY-MM-DD]"
# Group your canonical figures under named groups. Each mapped token must equal
# its config.yaml: figures key (the `drift` lint asserts this).
[group]:
  [token]: [VALUE]
  [token]: [VALUE]
---

# Canonical Figures

**[ORG NAME] · as of [AS-OF DATE] · confidential**

> Single source of truth for the numbers that recur across tracks. Same
> two-layer pattern as a DESIGN.md — but a **figures ledger, not a visual
> system.** Docs reference these as `{group.token}`-style tokens.
> `lint-design.sh --facts` reconciles every mapped token against
> `config.yaml: figures` (`drift` rule). Every figure traces to a dataset or a
> discovered document.

## Figures

| Token | Value | Meaning |
|---|---|---|
| `{[group].[token]}` | [VALUE] | [what it is] |

## Provenance

- [Which figures come from a dataset/`config.yaml` (drift-checked) vs from
  discovered/executed documents.]

## Reconciliation

[Any source-vs-source discrepancy, the delta, the governing decision ID, and
which figure the `drift` rule reconciles. Carry both; never silently merge.]

## Open items

- [ ] [Recorded gaps — e.g. an unknown value; never guessed.]

## Sources

See `.dk/packs/kw/memory/sources.md`, `memory/decisions.md`, and each track's `source-map.md`.
