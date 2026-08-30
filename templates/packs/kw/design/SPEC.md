# DESIGN.md format — vendored spec (harness subset)

> A self-contained summary of the [google-labs-code/design.md](https://github.com/google-labs-code/design.md)
> format and the lint rules this harness enforces. Vendored (not linked) so
> `.dk-kw` stays self-contained. Upstream is the source of truth for the full
> format; this is the slice we use.

## The two layers

A DESIGN.md-format file is **one file, two layers**:

1. **YAML front matter** (between `---` fences) — machine-readable **tokens**.
2. **Markdown body** — human-readable **rationale**, in a canonical section order.

```
---
version: <string>
name: <string>
colors:        { <token>: <Color> }
typography:    { <token>: { fontFamily, fontSize } }
rounded:       { <scale>: <Dimension> }
spacing:       { <scale>: <Dimension|number> }
components:    { <name>: { <token>: <string|ref> } }
---

## Overview
...prose...
```

Tokens are referenced from prose (or downstream docs) as brace references like
`{colors.primary}` or `{typography.h1.fontSize}`. References must resolve.

## Canonical section order (brand files)

`Overview` → `Colors` → `Typography` → `Layout` → `Elevation & Depth` →
`Shapes` → `Components` → `Do's and Don'ts`. Sections are optional, but those
present must appear in this order.

## How this harness uses the format

Same format, different jobs (kept distinct on purpose):

- **`design/brands/<brand>.DESIGN.md`** — one **brand** visual system per brand.
  True DESIGN.md files. The harness is multi-brand: each brand can have its own
  identity, and each track in `config.yaml` references one by id (`tracks[].brand`).
- **`design/FACTS.md`** — the **canonical-figures ledger**. The *same two-layer
  pattern*, but the tokens are domain numbers, not a visual system. It is
  **not** a visual design system; we never blur the two.

## Lint rules (enforced by `scripts/bash/lint-design.sh`)

| Rule | Level | Applies | Checks |
|---|---|---|---|
| `required-key` | error | both | `version` + `name` present |
| `broken-ref` | error | both | every brace reference resolves to a front-matter key |
| `drift` | error | FACTS | ledger figures agree with `config.yaml: figures` |
| `missing-primary` | warn | brand | `colors.primary` defined |
| `contrast-ratio` | warn | brand | primary/neutral meets WCAG AA (≥ 4.5:1) |
| `section-order` | warn | brand | `##` sections follow the canonical order |
| `token-summary` | info | both | token counts per group |

A `broken-ref` or `drift` (or missing `version`/`name`) fails the gate
(non-zero exit). Warnings are reported but do not fail.

## Export (`scripts/bash/export-design.sh`)

- `css` → CSS custom properties + base element styles (`dist/brand.css`).
- `html <doc.md>` → standalone styled HTML (offline via `pandoc` when present;
  print to PDF for a reader-ready deliverable).
- `tailwind` → optional `theme.extend` snippet for any future web surface.

The official Node CLI (`npx design.md lint|diff|export`) remains available for
`diff` and W3C-DTCG export if ever needed; it is **not** a harness dependency.

> The `lint-design.sh` / `export-design.sh` helpers are authored per project
> under `.dk/packs/kw/scripts/bash/` to enforce exactly the rules above (a no-Node
> port of the upstream CLI). This SPEC is the contract they implement.
