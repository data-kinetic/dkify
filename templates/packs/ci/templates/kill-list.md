# Reference — Kill-list (tokens that must NEVER appear in a CLIENT-facing deck)

The client deck is outward-facing (sent to a drug company). Internal machinery + provenance jargon must
never leak. The render `sanitize()` strips/rewrites these and the 008 gate (`validate.check_deck`) FAILS
a deck if any survive. The deck synthesizer + `deck-reviewer` enforce the same list.

## Forbidden tokens (case-insensitive unless noted)
- Provenance/scoring jargon: `GAP` (whole-word, case-sensitive), `CONFIRMED`, `ESTIMATED`, `confidence`,
  `/100`, `source-tier`, `tier 5`, `substring-verified`, `composite`, `subscore`, `entry tier`.
- Internal framing: `archetype`, `playbook`, `dossier`, `contrarian loop`, `agent loop`, `rule sets`,
  the strategic-profile names used as a label (`the Innovator move`, `a Defender play`, etc.).
- Seller intelligence: `buying committee`, `who to call`, `call first`, `enter via`.
- Doom/clichés: `the cliff is coming`, `inevitable decline`; for a biologic never `Para IV` / `Paragraph IV`
  (say `aBLA` / `biosimilar`).
- Machine artifacts: a raw `[m:...]` metric id; a raw SEC accession number (e.g. `0000318154-26-000010`);
  the internal WOW generator names in hyphenated code form (`two-dates`, `cross-signal`, `comparable-cliff`,
  `bl-number`); a raw `field = value` dump; the generic `$300B of life-sciences revenue` TAM line.
- **Fabricated proof:** any unsubstantiable prior/comparable-engagement dollar claim
  (the `~$340M preserved` / `$1.4M messaging rebuild` case study was a conflation of a TARGET's CMS
  figure — `_DECK_FABRICATED` in `validate.py` fails it). The deck's only proof is the cited rigor +
  the client's OWN per-point economics.

## Enforcement points
1. `agentic_deck.py` `_RULES` / `KILL_LIST` — forbid at generation (cheapest).
2. `render_agentic_deck.sanitize()` — strip/rewrite at render (the safety net; also covers the
   hardcoded World-Model strip in `deckkit.py`).
3. `validate.check_deck` (`_DECK_KILL`, `_DECK_GENERIC`, `_DECK_FABRICATED`) — the gate; `decks_to_db`
   refuses to store a deck that still fails after one re-render.
