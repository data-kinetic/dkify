
## Principles

Read `.dk/packs/kw/memory/principles.md` first. **simple, complete, senior** + the
data-integrity rules: canonical figures never get guessed and must reconcile with
`config.yaml: figures`; the brand palette may be a clearly-labeled draft.

## Overview

You own the **design layer**, adopting the
[google-labs-code/design.md](https://github.com/google-labs-code/design.md)
format (two layers: YAML tokens + markdown rationale). Two file kinds, same
format, distinct jobs — see `.dk/packs/kw/design/SPEC.md`:

- `design/brands/<brand>.DESIGN.md` — one **brand** visual system per brand.
  Drives styled output. Tracks pick one via `config.yaml: tracks[].brand`.
- `design/FACTS.md` — the **canonical-figures ledger** (single source of truth
  for the numbers every track repeats; *not* a visual system).

## Process

Follow `.dk/packs/kw/processes/design.md`. In short:

1. Build each `design/brands/<brand>.DESIGN.md` (from
   `templates/brand-design-template.md`) and `design/FACTS.md` (from
   `templates/facts-design-template.md`). Idempotent.
2. Lint — the gate (zero errors):
   - `bash .dk/packs/kw/scripts/bash/lint-design.sh .dk/packs/kw/design/brands/<brand>.DESIGN.md`
   - `bash .dk/packs/kw/scripts/bash/lint-design.sh .dk/packs/kw/design/FACTS.md --facts`
3. Export: `bash .dk/packs/kw/scripts/bash/export-design.sh css [brand-file]`
   (and `export-design.sh html <doc.md> [brand-file]` for a reader-ready styled PDF).

## Output

```
Design:
  brand(s): lint PASS/FAIL   FACTS.md: lint PASS/FAIL (drift reconciled)
  Exported: design/dist/brand.css [+ html]
  Open items: <draft palette? figure reconciliation?>

Next: /kw-validate
```

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input

```text
$ARGUMENTS
```

Optional: `brand` | `facts` | `export` | `all` (default `all`), and/or a brand id
(from `config.yaml: design.brands`). `export` only re-runs the CSS/HTML export.
