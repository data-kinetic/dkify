# Reference — Citation grammar (the anti-hallucination contract, every agent reads this)

Every number an agent emits is ONE of two cell types — anything else is `UNCITED — DO NOT SHIP`:

1. **Cited external fact**
   - `[CIT]` — a LOCAL source (a filing, an Orange/Purple Book row). The `quote` MUST be a literal
     substring of the source text, and the figure MUST appear verbatim in the quote.
   - `[WCIT]` — a WEB source. Carry `url` + `retrieved_at` + a `quote`, verified against a
     content-hashed cached payload. (See `web-provenance.md`.)
2. **Formula over cited cells** — a metric whose `query_ref == metric_id`, re-derivable byte-equal at
   the gate from its cited inputs.

## Rules an agent must honor
- **Substring verification.** A `CONFIRMED` claim's quote is a literal substring of its source and the
  number is inside that quote. If you cannot quote it, you cannot claim it.
- **GAP, never guess.** If the source does not support a value, emit GAP (omit the field / return `{}`).
  A wrong number is worse than an honest GAP. A multiplied/assumed funnel is not a citation.
- **One disease's number stays with that disease.** A population/figure must sit next to the entity it
  describes (the condition, the brand) — never a stray number from elsewhere in the document.
- **Modelled values are the only exception** and must be labelled `ESTIMATED` with the benchmark cited
  and the assumption disclosed (e.g. the erosion curve) — never labelled `CONFIRMED`.
- **Reproducibility.** On the pinned snapshot, the ranking re-derives from the committed `[WCIT]`/`[CIT]`
  cells; the gate recomputes formulas byte-equal.

Provenance labels for the figure: see `provenance-labels.md`. Web specifics: see `web-provenance.md`.
