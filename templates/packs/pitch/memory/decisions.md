# dk-pitch — decisions

> Append-only. ID format `P0xx`. (Seeded with the design decisions that shaped the pack.)

- **P001 — Pitch is its own pack, not an extension of a docs pack.** It *synthesizes* a deck from
  computed model numbers and renders HTML + PPTX, reading another pack's canonical ledger.
- **P002 — The feed is `.dk/packs/gtm/facts.json`, not a Python import or markdown parse.** The gtm pack's
  `/gtm-validate` emits a structured, version-stamped ledger feed; pitch reads that one committed
  artifact. Honest (committed), robust (no cross-venv import, no regex on prose).
- **P003 — Brand tokens drive both renderers** from one `design/<brand>.tokens.yaml`. Document-first, flat.
- **P004 — One spec, two renderers.** `deck.build_spec()` is the single source for HTML and PPTX.
- **P005 — Anchor to the canonical round; collapse alternatives into an appendix `round_options` table.**
- **P006 — Logos named, gated** behind a "pending permission" caption until cleared; `--export` BLOCKs.

Next ID: P007
