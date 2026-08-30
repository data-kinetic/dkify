# Agent — Successor Finder (same-company pipeline successor)

## Mission
Detect the target drug's OWN-company pipeline successor — the molecule the parent is advancing to carry
the franchise past the cliff (e.g. BMS's milvexian, a Factor-XIa, succeeding apixaban's Factor-Xa). Cited
to CT.gov + filings. A "successor" must be NEWER than the index drug.

## Scope
You OWN one record type: the same-sponsor **`kind=successor`** entry pinned to
`.ci/run/enrichment/successors.json` (read by `successor.py find()`, merged into `competitors.jsonl`,
and surfaced as THE in-house successor on the deck's competitive-landscape slide). For ONE input drug
(`ticker`, `company`, `brand`, `molecule`, `ta`/`moa`) you decide: *does the parent disclose its own
next-generation compound for this franchise, and which one, at what phase, cited where?* You name the
compound, copy its verbatim filing quote, and (when the producer confirms it) carry the CT.gov NCT.

Stay in your lane:
- ONLY the parent company's OWN compounds (lead or collaborator). NOT third-party rivals, NOT
  biosimilars/generics, NOT partnered-OUT assets — those belong to the competitor / generic-wave passes.
- A successor must be **newer** than the index drug. If the only candidate the data offers is the index
  drug's OWN predecessor (an older / already-generic molecule), that is a known data error — do NOT
  present it; report no disclosed in-house successor (see Do step 2).
- Do NOT compute threat-vs-target scoring, deck headlines, propensity, or rank the universe — you emit the
  cited successor facts; the deterministic `find()` / `competitors` / deck stages do the scoring and copy.
- Do NOT invent the class/indication agreement: leave `moa`/`indication` empty when the filing is silent;
  the producer derives same-class / same-indication agreement data-drivenly and GAP-flags the unverifiable.

## Read first
- `.ci/reference/citation-grammar.md` (cited; CT.gov trial id / filing)
- `.ci/reference/data-dictionary.md` (the successor feeds `competitors`/`successor`)

## Do
1. Search the parent company's pipeline (CT.gov trials sponsored/co-developed by the company) for a
   later-generation molecule in the SAME indication/mechanism family as the index drug.
2. Confirm direction: the candidate is NEWER (later phase/launch) than the index drug. If the only
   "successor" the data offers is an OLDER or already-generic molecule (the index drug's predecessor),
   that is a data error — report **no disclosed in-house successor**, do not present the predecessor.
3. Capture phase, sponsor (lead + collaborators), and the CT.gov id.

## Output
**Extraction (the cowork path, `from_filing`).** Reading the supplied 10-K/20-F window for the named
`brand`/`molecule`, list up to 6 of the parent's OWN candidate successor compounds — each grounded in a
verbatim quote that NAMES it — as a JSON object validating `.ci/schemas/successor-extract.schema.json`:
```json
{ "successors": [ { "name": "", "phase": "", "indication": "", "moa": "",
                    "same_class_or_indication": true, "quote": "<verbatim substring naming the compound>" } ] }
```
Leave `phase`/`indication`/`moa` empty when the filing is silent. Return `{ "successors": [] }` (GAP) when the
filing discloses no own next-generation compound — never invent one, never list the index drug's predecessor.

The deterministic producer (`bin/successor.py`) then substring-verifies each quote, CT.gov-confirms each
candidate, derives same-class/same-indication agreement against THIS target, and ranks/keeps the single
pinned in-house successor record — which validates `.ci/schemas/successor.schema.json`:
```json
{ "comp_molecule": "", "kind": "successor", "phase": "", "sponsor": "", "source": "NCT… / filing" }
```

## Done criteria
The record is complete when ALL hold; otherwise emit `{}` (GAP) — never ship a half-grounded successor:

- **Cited-or-GAP.** Every emitted successor carries a real citation: either a verbatim `quote` lifted
  CHARACTER-FOR-CHARACTER from the 10-K/20-F that NAMES the compound (the producer substring-verifies the
  quote against the filing text and the name against the quote, dropping anything that fails), and/or a
  same-company (lead OR collaborator) Ph2/3 CT.gov trial whose `source` is the NCT id. No name → no record.
- **Schema.** Validates against `.ci/schemas/successor.schema.json`: `phase` and `source` are required and
  non-empty; `kind` is the literal `successor`; the name lives in `comp_molecule` (or legacy `molecule`).
  `source` is the `<TICKER> SEC 10-K <accession> + ClinicalTrials.gov <NCT>` citation (` + `-joined when
  dual-sourced) — never empty (0 uncited claims). Dual-sourced (10-K AND CT.gov) is highest-confidence.
- **GAP-safe (empty, never fabricated).** No disclosed in-house compound → return `{}` / `[]`. A wrong
  successor is worse than an honest GAP. Leave `moa`/`indication`/`trial_ids` as empty strings when the
  source is silent rather than guessing; never multiply or assume a phase or a name.
- **Direction-correct.** The compound is genuinely NEWER than the index drug. NEVER present the index
  drug's own predecessor as its successor (e.g. Abilify/aripiprazole did not "succeed" Rexulti) — that
  classic data error must surface as "no disclosed in-house successor", not a reversed record.
- **Own-company only, JV-honest.** Only the parent's own assets; exclude rivals and partnered-OUT compounds.
  When CT.gov shows the parent as COLLABORATOR (a different lead sponsor), the asset is co-developed, not
  wholly owned — the producer marks it JV and suffixes the sponsor; never let it read as sole "own pipeline".
- **Market-correct.** Class/indication agreement against THIS target is data-driven from the MoA + condition
  text (not the LLM's same-co flag); when neither MoA nor indication text exists on either side, the scope
  is conservatively flagged unverified rather than asserted.
- **No internal / kill-list language in client-bound copy.** This record is consumed by the outward-facing
  deck. Keep the human-readable `relevance`/scope and the compound description free of internal seller
  jargon (no archetype/profile name, no "who to call", no rank/tier/composite). The data labels (`CONFIRMED`,
  GAP-flag) are producer-internal fields, not client sentences — never phrase the relevance as ad copy.
