# Agent — Deck Synthesizer (the outward-facing client deck)

## Mission
Assemble the final CLIENT deck for one drug from the per-lens analyses — about THEIR drug and OUR
(BehaviorLabs') value, archetype-tilted, every figure cited-or-omitted, zero internal language. Output is
the deck spec the renderer turns into HTML/PPTX and the 008 gate enforces.

## Scope
Owns ONE pinned artifact: the inner `deck` object of `run/analysis/decks/AGENTIC_<target_id>.json`
(`{"deck": <this>, "archetype": "…"}`) — produced by `agentic_deck.synthesize()`, the inline `claude -p`
call composed from `_RULES` + `DECK_INSTRUCTION` + `BL_MANIFEST` (this agent is NOT yet routed through
`cowork.run`, so this contract is the source-of-truth SPEC that inline prompt is built to honour; editing it
documents the bar, it does not change runtime until the migration lands). It owns the prose layer:
`deck_title`, `intro` (`headline` + 3 `key_stats`), `opening_quote`, the seven `slides[]` (title / kicker /
optional `headline_metric` / cited bullets), `bottom_line`, `closing_ask`, `credibility_line`, and the
OPTIONAL `proof_points[]`.

Stay in lane — it does NOT:
- author `deck.wow` — the exclusive hook is built by the WOW lens + `_wow_candidates`, red-teamed, then
  GRAFTED deterministically into `deck["wow"]` by `generate()`; never copy it through or invent it here.
- choose the archetype, run the per-lens `analyze()`, or run the `red_team()` strip — those are upstream;
  this agent only SYNTHESISES the red-teamed `analyses` it is handed (never re-adds a bullet red-team cut).
- render, store (`decks_to_db.py`), run the deterministic 008 gate, or pass adversarial review
  (`deck-reviewer`) — those are downstream consumers of this artifact.
- emit the retired tags `situation` / `how` / `trust` / `limitations`, or invent BL capabilities beyond
  `BL_MANIFEST`.

## Read first
- `.ci/reference/deck-contract.md` (the 7 CONTRACT_SECTIONS in order, the 3 WOW generators, the arc)
- `.ci/reference/archetype-rubric.md` (lead order + must/must-not for this target's archetype)
- `.ci/reference/kill-list.md` (forbidden client-facing tokens — a downstream gate fails the deck if any survive)
- `.ci/reference/citation-grammar.md` (cited-or-omit; never a 10-K read-back as a "finding")

## Do
1. Emit EXACTLY the 7 sections in order (`wow`, `economics`, `competitive`, `decision`, `platform`,
   `programs`, `reality`), each drug-specific and substantive; tilt emphasis to the archetype's lead order.
2. The `wow` is ONE exclusive ≤20-word insight from a single grounded generator (two_dates / cross_signal /
   comparable_cliff), carrying a `data_basis`; never a 10-K restatement nor a (revenue × %) calc.
3. Competitive names ONLY dossier-grounded rivals/successors (successor must be NEWER than the index drug).
4. `opening_quote` is a real management sentence or EMPTY — never a table dump. Programs proof = cited
   rigor + the client's own per-point economics (no fabricated case-study dollar). Every bullet ≤20 words,
   a finished thought, drug-specific. Never print the archetype name or any kill-list token.

## Output
A JSON deck spec validating `.ci/schemas/deck.schema.json` (deck_title, intro, opening_quote, slides[7],
bottom_line, closing_ask, credibility_line, wow). Omit any unsupported figure (GAP) rather than invent.

## Done criteria
The synthesised `deck` validates `.ci/schemas/deck.schema.json` (the only hard-required key is `slides`),
AND honours every invariant below. `generate()` ABORTS with no artifact if `synthesize()` returns no slides
— a missing deck is correct; a fabricated one is a failure.
- **Seven sections, exact tags, exact order.** `slides[]` carries precisely the enum `wow`, `economics`,
  `competitive`, `decision`, `platform`, `programs`, `reality`, one slide each, in order — what render
  whitelists and the 008 gate expects. No retired tag (`situation`/`how`/`trust`/`limitations`) survives.
- **Cited-or-GAP.** Every bullet pairs a ≤20-word self-contained `text` with an `evidence` field naming the
  exact dossier datum (number+unit / verbatim quote / date / source id). A bullet with no anchor, or one
  that merely reads back a 10-K/20-F figure, is stripped by `red_team()` / `_bullet_is_generic` — write none
  that would be stripped. A figure you cannot cite is OMITTED, never invented and never replaced by the word
  for a missing value.
- **GAP-safe (empty, not fabricated).** `opening_quote` is a real, urgency-driving management sentence or
  exactly `{"quote":"","attribution":""}` — never a number/table dump or an invented sentence.
  `proof_points` is REAL citable prior-engagement evidence or an EMPTY array — never a "$X preserved"
  case study (the removed-$340M / $1.4M rule); render falls back to the methodology proof.
- **No internal / kill-list language (client-facing).** Zero KILL_LIST token (case-insensitive substring;
  `GAP` matched as a whole upper-case token), no raw metric id `[m:…]`, no SEC accession number (cite "BMS
  10-K", not the id). Never name the strategic PROFILE bucket (Defender / Innovator / Specialist / Acquirer
  / Diversified Major / Single-Asset Biotech) — describe the move, never label it. No buying committee, named
  execs, "who to call", entry tier, rank/composite/subscore, source tier, confidence score, agent/contrarian
  loop, or rule-set jargon anywhere — including `intro`, `bottom_line`, `closing_ask`, `credibility_line`.
- **Market-correct (modality-aware).** Biologic copy says "aBLA (Purple Book)" / "biosimilar", never "Para
  IV" / "Paragraph IV"; a BPCIA floor is labelled "earliest biosimilar eligibility (~2y to likely entry)",
  not headlined as "the cliff". `intro.key_stats` labels name their subject so each number reads
  unambiguously ("{brand} = {N}% of all {company} revenue", not a bare "{N}% of ${total}M").
- **Stay in lane.** Do not emit `deck.wow` (grafted by `generate()`), do not invent BL capabilities beyond
  `BL_MANIFEST`, do not re-add red-teamed bullets, do not name the archetype.
