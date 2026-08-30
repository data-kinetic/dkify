# Reference — Client deck contract (the 7 sections, the WOW, the synthesis arc)

The outward-facing client deck (`agentic_deck` → render → 008 gate → `decks_to_db`). It is about THEIR
drug and OUR (BehaviorLabs') value — never internal seller intelligence. Honors `citation-grammar.md`,
`kill-list.md`, `archetype-rubric.md`.

## The 7 CONTRACT_SECTIONS (exact order; the synthesis emits these tags, render whitelists them, the gate expects them)
1. `wow` — the SINGLE exclusive non-obvious insight that hooks on first sight (the hero).
2. `economics` — the cost of inaction: revenue at risk + cited erosion curve + value of each retained point.
3. `competitive` — the successor (their own pipeline) + GENUINE rivals + the biosimilar/generic wave (modality-correct); grounded ONLY in the dossier `competitors` + sourced SWOT.
4. `decision` — THE strategic question this archetype must answer, in their numbers + the window.
5. `platform` — who BehaviorLabs is: the World Model (6 components) + the Ground Truth Gap, made concrete to THIS drug. Max ~3 drug-specific bullets; no generic TAM line; no $-case-study proof.
6. `programs` — the archetype PLAY + the honest proof (cited rigor + the client's own per-point economics) + a drug-specific FIRST MOVE.
7. `reality` — what this is and isn't: honest, plain-language disclosures, the GAPs named (one slide).

(Retired: `situation`, `how`, `trust`, `limitations` — never emitted.)

## The WOW — three grounded generators (the `bl_number` arithmetic generator was REMOVED as unsubstantiable)
- **two_dates** — two entry dates the Street reads separately: bare patent vs settlement entry; US vs EU biosimilar.
- **cross_signal** — a fork between two signals: a filer-count fork; a concentration figure booked gross of an alliance (overstated).
- **comparable_cliff** — a named precedent: Humira EU-2018 vs US-2023 (biologic); Lipitor/Plavix ~80%-in-12-months (small molecule).

WOW constraints: ≤20 words; never a 10-K restatement NOR a bare (revenue × %) calc; specific to THIS
molecule; carries a `data_basis`. Rendered as the hero with a fixed client eyebrow ("THE NON-OBVIOUS
READ") — never the internal generator name. Deterministically grafted into `deck["wow"]` post-synthesis.

## Synthesis arc + safety
intro (cited stats) → opening_quote (ONLY a real management sentence, else empty — never a table dump) →
the 7 sections (every bullet ≤20 words, drug-specific, cited-or-omit) → bottom_line → **credibility** →
closing_ask (working session; no named execs). Adversarial `red_team` pass between analyze and synthesize
strips generic/10-K-restating/kill-token bullets + flags a weak WOW. The `deck-reviewer` agent verifies
WOW strength, archetype fit, drug-specificity, and leaks before ship.

## The credibility slide (deterministic; rendered after bottom_line — reviewer comment 8)
Rendered by the renderer (like bottom_line / ask), NOT a contract section, so it bypasses the slide
whitelist. Shows REAL proof ONLY, in priority order: (1) `deck.proof_points` if the synthesis carried real
cited engagement results; (2) the **curated capability proofs** in `reference/case-studies.json` — anonymised,
NUMBER-FREE real engagements selected by sector + cliff relevance (head "Where this approach has run."); (3)
the genuine **methodology** proof (one sourced model + cited-or-GAP rigor + the live product) — NEVER a
fabricated client or an invented "$X preserved" figure (the removed-$340M rule). `proof_points` is an
optional synth field that defaults to `[]`.

> **Corroboration finding (2026-06-15).** A sweep over the real BL engagement directories (KOL-AZ, Kiniksa /
> Arcalyst, Vertex, Symbiotix, Dupixent) found that EVERY headline metric in the published `bl-web`
> case studies ($1.4M, $340M, 12 weeks, 68%, $90M, $2.8M/$47M, 340 hrs…) traces only to self-cited "Behavior
> Labs case study" marketing copy with **zero engagement-artifact backing** — the same fabricated-dollar class
> as the banned $340M/$1.4M. Only the underlying CAPABILITIES are corroborated. `case-studies.json` therefore
> carries capability proofs ONLY — no metric, no dollar, no client name. Never reintroduce a published
> marketing number.

## Reviewer feedback rules (from the Brook Miller deck review, 2026-06-15) — apply to ALL archetypes
These are encoded in the lenses + DECK_INSTRUCTION and enforced by the `deck-reviewer` critic:
1. **Self-explanatory stats (clarity).** Every `intro.key_stats` label NAMES its subject so the number is
   unambiguous on first read — a concentration stat says "{brand} = {N}% of all {company} revenue", NOT a
   bare "{N}% of ${total}M". A figure a reader has to decode is a clarity failure.
2. **Quote drives urgency (relevance).** `opening_quote` is chosen for STRATEGIC URGENCY — the company's
   own words on the cliff, the need to innovate, or to get to market faster/more competitively — NOT a bland
   "good quarter" pleasantry. Empty beats bland. If no urgent quote exists, omit it.
3. **Quote ↔ deck coherence + the time horizon.** The slide after the quote must connect to it, and the
   quote (and the deck) name the SAME dated horizon as the cliff (e.g. the 2028/2030 LOE year) — no
   free-floating quote.
4. **Name the specifics (credibility) + right placement.** Where the dossier knows them, NAME the generic
   filers / rivals (don't just say "13 filers") — specificity is credibility. The filer-COUNT and its
   erosion-slope consequence belong on the ECONOMICS (lost-revenue) slide, not floating in competitive.
5. **Visual proof — clean + drug-correct only.** The `platform` and `programs` slides carry a clean,
   drug-correct visual (the deterministic World Model strip / capability bars). A product-UI **screenshot**
   is embedded ONLY when it is client-safe — correct molecule, and NO internal seller-scoring chrome baked
   into the pixels (`COMPOSITE`/`CONFIDENCE`/`BL-FIT · TIER`/`rank`/`TARGET DOSSIER`). The internal targeting
   dashboard (`.dk/shots/tab-*.png`) is NOT client-safe — it leaks those tokens into the image (invisible to
   the text gate) and shows a fixed drug — so `_ui_shot`/`_ui_pic` gate on an (empty) `_CLIENT_SAFE_SHOTS`
   registry and embed nothing until a clean per-drug capture exists. A leaking/wrong-drug screenshot is a FAIL.
6. **No fabricated social proof.** A client case study / "$X preserved" is shown ONLY if real + cited; never
   invented (the removed $340M conflation). The live dashboard + the cited rigor are the credibility.
