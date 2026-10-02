# Process: Populate

> Fill a track's folder from templates + discovered data. Backs `/kw-populate`.

## Inputs
- `.dk/packs/kw/templates/*` — the document shapes
- `.dk/packs/kw/memory/sources.md` + each `discovery-log.md` — the data
- `.dk/packs/kw/config.yaml` — `tracks:`, `dataset:`, `design:`, `figures:`
- Any on-disk dataset (copied via `scripts/bash/copy-data.sh`)

## Steps (per track)

1. **Copy source data** — if the track is built from a dataset, run
   `scripts/bash/copy-data.sh` (idempotent) to seed it self-contained.
1b. **Design layer** — ensure the track's brand
   (`design/brands/<brand>.DESIGN.md`, per `config.yaml: tracks[].brand`) +
   `design/FACTS.md` exist and are current (run `/kw-design` if not), then
   `scripts/bash/export-design.sh css design/brands/<brand>.DESIGN.md`.
   `FACTS.md` is the source of truth for shared figures the docs reference.
2. **Build the track's documents** — each from a `templates/*` template. Pick the
   templates that fit the track's purpose. The general building blocks:
   - `README.md` ← `round-readme-template.md` — the track's overview/status.
   - a structured snapshot ← `cap-table-snapshot-template.md` — a current-state
     table built from a dataset (rename/relabel for your domain).
   - a roster ← `investor-roster-template.md` — a list of items/holders/records.
   - one detail doc per item ← `safe-summary-template.md` /
     `investor-position-template.md` — a per-record summary or position.
   - analysis docs ← `valuation-recon-template.md` /
     `board-pack-outline-template.md` — reconciliations and summary packs.
   - `source-map.md` — a track-scoped copy of the relevant `memory/sources.md`
     rows so the track is self-explaining.
3. **Fill figures from the data** — pull computed values from the dataset and
   `design/FACTS.md`, and narrative facts from the discovered docs. Carry every
   gap forward as a recorded open item (`[NEEDS SOURCE]`), never a guess.

## Output
A populated track folder, every file derived from a template, every fact sourced.

## Rules
- Idempotent: regenerate cleanly, never append duplicates.
- Carry forward every gap as an explicit open item (don't fill with guesses).
- Honor `memory/principles.md` (provisional vs final; cite sources).
