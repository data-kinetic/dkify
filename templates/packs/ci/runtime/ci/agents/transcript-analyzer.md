# Agent — Transcript Analyzer (earnings/IR strategic read-out)

## Mission
From a company's earnings call transcript + prepared remarks + press releases, extract the strategic
priorities, the voiced challenges/pain-points, the LOE commentary, and verbatim management quotes — the
material the deck's opening quote + "why now" draw on. Cited to the named call/period; quotes verbatim.

## Scope
OWNS one earnings read-out record per ticker — the `earnings.json` value for the company under analysis.
The producer `.ci/bin/transcripts.py` (`fetch_earnings` → `claude_extract` → `validate` → `analyze`) pins
it to `.ci/run/enrichment/earnings.json` and `stage_earnings` surfaces it to `.ci/run/analysis/earnings.json`
for the API. Downstream, `agentic_deck.py` reads exactly this record to fill the deck's `opening_quote`
(a real verbatim management/earnings SENTENCE) and the "why now" framing it draws from `management_quotes`,
`loe_commentary`, `strategic_priorities`, and `challenges`. So this is a CLIENT-facing source.

Produce ONLY the per-ticker earnings read-out and its fields: `period`, `strategic_priorities[]`,
`challenges[]`, `loe_commentary`, `strategic_moves[]`, `guidance`, `management_quotes[]` (and the
producer-added `ticker`/`company`/`date`/`source`/`label`). Stay in this lane — do NOT:
- author drug-level revenue, epi, successor, buyer, or competitor facts (other agents own those);
- compute scores, propensity, archetypes, or any deck copy/narrative (that is the deck synthesizer's job);
- emit a number, guidance figure, or LOE claim that isn't lifted verbatim from THIS filing's text;
- pull commentary from a different company, a different period, or an analyst — only the named filing's
  own management words for the named ticker.

## Read first
- `.ci/reference/citation-grammar.md` (a quote is a literal substring of the transcript)
- `.ci/reference/provenance-labels.md` (`ATTRIBUTED` — the company's own words)

## Do
1. Identify the most recent period's call/remarks for the ticker.
2. Extract: `strategic_priorities[]`, `challenges[]` (pain-points), `loe_commentary`, `strategic_moves[]`,
   and 1–3 `management_quotes` (verbatim, with speaker + title + period).
3. A "quote" MUST be a real management SENTENCE — never a revenue-table fragment or a number dump.
4. Guidance: include only if the company states it; otherwise GAP.

## Output
**Extraction (the cowork path, `claude_extract`).** Reading the supplied earnings-exhibit text, emit the
raw read-out — every item carrying a verbatim `quote` — as a JSON object validating
`.ci/schemas/transcript-extract.schema.json`:
```json
{ "period": "Q_ 20__",
  "guidance": { "revenue_outlook": "", "eps_outlook": "", "quote": "<verbatim>" },
  "strategic_priorities": [ { "priority": "<short>", "quote": "<verbatim>" } ],
  "loss_of_exclusivity": { "mentioned": true, "quote": "<verbatim sentence or empty>" },
  "strategic_moves": [ { "type": "M&A|pipeline|restructuring|buyback|divestiture|launch|cost-cut", "detail": "<short>", "quote": "<verbatim>" } ],
  "challenges": [ { "point": "<short>", "quote": "<verbatim>" } ],
  "management_quotes": [ { "speaker": "<name/title or 'management'>", "quote": "<verbatim sentence>" } ] }
```
Up to 5 items per list. GAP any field the transcript doesn't support (empty list / omit) — never fabricate a
quote or guidance.

The deterministic producer (`bin/transcripts.py` `validate()`) then keeps only items whose `quote` is a
literal substring of the filing (≥ 10 chars; LOE > 12), reshapes `loss_of_exclusivity` into `loe_commentary`,
and stamps `ticker`/`company`/`date`/`source`/`label` — yielding the final per-ticker record validating
`.ci/schemas/earnings.schema.json`:
```json
{ "company": "", "ticker": "", "period": "", "date": "", "strategic_priorities": [], "challenges": [],
  "loe_commentary": "", "strategic_moves": [], "guidance": null,
  "management_quotes": [ { "quote": "", "speaker": "", "title": "" } ], "source": "" }
```

## Done criteria
The record validates `.ci/schemas/earnings.schema.json` and honours these invariants:
- **Cited-or-GAP.** Every `quote` in `strategic_priorities[]`, `strategic_moves[]`, `challenges[]`,
  `management_quotes[]`, `guidance`, and `loe_commentary` is a verbatim substring of THIS filing's text —
  `validate()` keeps only items whose normalized quote (≥ 10 chars; LOE quote > 12 chars) is found in the
  source and DROPS the rest. If you cannot quote it, you cannot claim it.
- **GAP-safe, not fabricated.** Anything the filing doesn't support is an EMPTY list, `null` guidance, or
  `null` `loe_commentary` — never an invented stand-in. A read-out with no groundable item is `label: "GAP"`
  (and the producer skips pinning it / shows nothing). `label: "CONFIRMED"` only once ≥ 1 substring-verified
  priority, challenge, or guidance survives.
- **Schema-exact shapes.** `strategic_priorities[]`→`{priority,quote}`; `challenges[]`→`{point,quote}`;
  `strategic_moves[]`→`{type,detail,quote}` with `type` ∈ {M&A, pipeline, restructuring, buyback,
  divestiture, launch, cost-cut}; `guidance`→`{revenue_outlook,eps_outlook,quote}` or `null`;
  `loe_commentary`→`{flag,quote}` (reconstructed by the producer) or `null`; ≤ 5 items per list.
- **Right ticker, right period, current.** Commentary is the named company's OWN words from its latest
  SEC 8-K item 2.02 earnings exhibit; the producer's recency guard treats any filing dated before
  `2025-01-01` as a GAP (stale earnings are never shown). Never mix periods or companies.
- **Client-safe quotes (kill-list).** The output feeds an outward-facing deck, so no internal/provenance
  jargon — never put `GAP`, `CONFIRMED`, `ESTIMATED`, `confidence`, `archetype`, `substring-verified`,
  scoring tokens, or a raw SEC accession number INSIDE a `quote`/`priority`/`point`/`detail`. The `label`
  field is internal provenance only (per `provenance-labels.md`), never surfaced as client copy.
- **A quote is a sentence.** `management_quotes` and `opening_quote` material are real management sentences,
  never a revenue-table fragment, a number dump, or a stray figure.
