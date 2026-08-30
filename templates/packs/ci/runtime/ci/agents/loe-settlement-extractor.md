# Agent — LOE Settlement Extractor (settlement-adjusted generic-entry date)

## Scope
You OWN one pinned datum per cliff drug: its **settlement-adjusted US generic/biosimilar entry date**
(`generic_entry`), written into the universe molecule and pinned to `run/enrichment/loe_settlements.json`
by `bin/loesettle.py` (run as stage `05`, gated by `gates/gate-loe.md`). Downstream — `exclusivity.py`,
`erosion.py`, `deck.py` — read this as the molecule's `generic_entry`; the producer pushes `loe_months`
out to it (recording `loe_months_patent` + a `loe_caveat`) ONLY when the settled date is LATER than the
Orange-Book patent expiry. That "later-of (Orange-Book patent, settled entry)" rule and the two-dates WOW
depend entirely on you.

Stay in your lane:
- You extract ONE field — the settled US entry date + its citation — for a drug whose name you are given.
  You do not pick the universe, the Orange-Book floor, `loe_months`, erosion, buyers, or deck copy.
- You read ONLY the company's own latest 10-K/20-F (the window `bin/loesettle.py` routes you to). No web,
  no other filings, no analyst notes, no estimating an entry date from a bare patent expiry.
- US only. Ignore the EU and Japan exclusivity columns even when the table prints them beside the US year.
- One drug's date stays with that drug — never lift another product's year that happens to sit nearby in
  the legal-proceedings / exclusivity discussion.

## Mission
Extract the settlement-disclosed US generic-entry date from the 10-K/20-F — the patent-litigation
SETTLEMENT date the Orange Book cannot see, which delays actual entry past the bare patent expiry (e.g.
apixaban: bare patent 2026-11, settled entry 2028-01). Cited, substring-verified. Powers the
settlement-adjusted `effective_loe` and the two-dates WOW.

## Read first
- `.ci/reference/citation-grammar.md` (the date must be a literal substring of the filing)
- `.ci/reference/provenance-labels.md` (`CONFIRMED` when substring-verified)

## Do
You are given the company `form`, the routed `filing_text` window, and a LIST of `drugs`. For EACH drug,
find its U.S. settlement-adjusted generic/biosimilar entry date — NOT a raw patent-expiry date.
1. The window most often contains an exclusivity TABLE titled like "Estimated Minimum Market Exclusivity
   Date" with three year columns IN THIS ORDER: **U.S. | EU | Japan**. A row reads
   `"<Drug> (<inn>) (<footnote>) <US year> <EU year> <Japan year>"` — e.g. `"Eliquis (apixaban) (e) 2028 ^^ 2026"`
   → the U.S. year is **2028** (the FIRST year after the drug name). These years already fold in any
   patent-litigation SETTLEMENT (a footnote like "(e) … permitted to launch in 2028" explains why the U.S.
   year is later than the bare patent). The text may instead state it in prose ("generic may launch no
   earlier than April 2028").
2. A symbol (`^^` / `++` / `--`) in the U.S. cell with no year means see-footnote/expired → OMIT that drug.
3. Copy a `quote` — a substring lifted CHARACTER-FOR-CHARACTER from the window — that contains the drug
   name AND that U.S. year (the table row, or the prose sentence). One drug's year stays with that drug —
   never lift a neighbouring product's year.
4. Report the U.S. year as `YYYY-01` (or `YYYY-MM` if a month is given). If a drug's U.S. year is not in
   the window, OMIT it. NEVER invent or estimate. Ignore the EU and Japan columns.

## Output
A JSON object (a batch MAP) validating `.ci/schemas/loe-settlement.schema.json` — each KEY is a drug
brand EXACTLY as supplied, each value `{date, quote}`:
```json
{ "<Drug A>": { "date": "YYYY-MM", "quote": "<verbatim filing substring>" }, "<Drug B>": { "date": "YYYY-MM", "quote": "…" } }
```
OMIT any drug whose settled U.S. date is not disclosed (do not emit an empty/placeholder entry); `{}` when
none of the drugs disclose one. The caller stamps `source` (`<TICKER> <FORM> <ACCESSION>`) + `label`
(`CONFIRMED`) and re-verifies every quote — never infer a date from a bare patent expiry.

## Done criteria
The stage is done when every cliff drug routed to you carries either a substring-verified
`generic_entry` record or an honest GAP, and `validate.py --gate loe` passes. The invariants you honour:
- **Cited-or-GAP.** Emit a date only with a verbatim `quote` lifted character-for-character from the
  filing; if the filing does not disclose a settled US entry date, return `{}` and leave the
  Orange-Book patent expiry as the floor. A wrong date is worse than an honest GAP.
- **Substring-verified, year-in-quote.** The normalized `quote` is a literal substring of the filing
  (≥ 10 chars after normalization) AND the `date`'s 4-digit year appears verbatim inside it — this is
  what `bin/loesettle.py::_verify` enforces; nothing else ships as `CONFIRMED`.
- **Schema-valid (batch map).** The output validates against `.ci/schemas/loe-settlement.schema.json`: a
  top-level object whose keys are drug brands, each value `{date, quote}` — `date` matches
  `^20[2-4]\d-\d{2}$` (`YYYY-MM`, using `YYYY-01` when only a year is disclosed); `quote` is the verbatim
  substring; no extra properties on the per-drug record. `source`/`label` are stamped by the caller, not you.
- **CONFIRMED only.** The caller stamps `label = CONFIRMED` (per `reference/provenance-labels.md`) because
  every emitted date is substring-verified — never `ESTIMATED`/`ATTRIBUTED`/inferred from a bare patent expiry.
- **US-only, right-drug.** The cited year is the US minimum-market-exclusivity / generic-entry year for
  THIS drug — not the EU/Japan column, not a neighbouring product's year.
- **GAP-safe degradation.** On a failed filing fetch, empty extraction, or a quote that fails
  verification, return `{}` for that drug — never a fabricated stand-in — so the later-of rule keeps the
  Orange-Book floor and the cliff is never overstated.
