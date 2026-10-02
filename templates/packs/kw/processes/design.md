# Process: Design

> Build, lint, and export the design files. Backs `/kw-design`. Adopts the
> [google-labs-code/design.md](https://github.com/google-labs-code/design.md)
> format — see `.dk/packs/kw/design/SPEC.md`.

## Inputs
- `.dk/packs/kw/templates/brand-design-template.md` + `facts-design-template.md`
- `.dk/packs/kw/config.yaml` (`design:` block + `figures:` to reconcile)
- `.dk/packs/kw/memory/sources.md` + `decisions.md` (provenance for FACTS figures)
- The harness design helpers: `scripts/bash/lint-design.sh`,
  `scripts/bash/export-design.sh` (author these per project; the SPEC defines the
  rules they enforce).

## Steps

1. **Brand(s)** — one `design/brands/<brand>.DESIGN.md` per brand, built from
   `brand-design-template.md` (or distilled from an existing brand-identity
   system). Tokens (colors, typography, spacing, rounded, components) + prose in
   the canonical section order. If a brand isn't confirmed, ship a draft palette
   and record the open item — never block. Tracks pick a brand via
   `config.yaml: tracks[].brand`.
2. **Facts** — build `design/FACTS.md` from `facts-design-template.md`. Tokens =
   the canonical figures; the mapped ones MUST equal `config.yaml: figures`.
   Carry both values with provenance whenever two sources disagree.
3. **Lint** (the gate):
   - `bash scripts/bash/lint-design.sh design/brands/<brand>.DESIGN.md` (each)
   - `bash scripts/bash/lint-design.sh design/FACTS.md --facts`
   - Optionally `--scan <track>` to validate `{token}` refs in populated docs.
   - Zero errors required. `broken-ref` and `drift` are hard fails.
4. **Export** — `bash scripts/bash/export-design.sh css [brand-file]` →
   `design/dist/brand.css` (default brand = `config.yaml: design.default_brand`).
   For a styled deliverable: `export-design.sh html <doc.md> [brand-file]`
   (print → PDF).

## Output
- `design/brands/<brand>.DESIGN.md` (one per brand), `design/FACTS.md` (lint-clean)
- `design/dist/brand.css` (+ optional styled HTML)

## Rules
- Idempotent: regenerate from templates; never append duplicates.
- `FACTS.md` is the single source of truth for shared numbers — if it and
  `config.yaml` disagree, the `drift` lint fails; fix the ledger or the config,
  never both silently. Update them in lock-step.
- Brand palette may be a labeled draft; canonical figures may not be guessed.
- Honor `memory/principles.md`.
