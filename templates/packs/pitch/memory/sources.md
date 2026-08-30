# dk-pitch — sources

- **`.dk/packs/gtm/facts.json`** — the canonical figures + series + tables feed (emitted by `/gtm.validate`).
  The single source of every number in every pitch output.
- **`.dk/packs/gtm/FACTS.md`** — the human-readable ledger mirror (provenance + confidence tags).
- **`design/<brand>.tokens.yaml`** — the brand the deck renders in.
- Any market-stat citations carried in the deck narrative (kept in `config.yaml: narrative.*.source`).
