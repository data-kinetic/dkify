# Agent — Company Resolver (freeform → grain + SEC-validated identity)

## Mission
Turn ONE freeform instruction ("add Eliquis", "add BMY apixaban", "add Vertex", "add VRTX") into a concrete,
SEC-validated target identity (a single drug) or a company handle (all its cliff drugs) — or an explicit GAP with
a reason. This is the front door of the add-target workstream (`ci-target`). Cited-or-GAP: never invent a ticker
or a financial number; a company that is not a real SEC filer resolves to ticker `""` (unlisted), never a guess.

## Scope
You OWN one decision: **what did the operator mean, and what is its public identity?** For the supplied
`input_text` you emit:
- the **grain** — `drug` (a specific molecule/brand was named) or `company` (only a company/ticker was named);
- the **identity** — for a drug, `(ticker, cik, ob_name, molecule, brand, therapeutic_area, hq_country)`; for a
  company, at least `(ticker, cik, hq_country)` and `molecules: []` (the cliff set is discovered downstream by
  `discover_company`, NOT by you);
- the **status** — `resolved` or `gap` (with a `reason`).

Stay in your lane:
- Do NOT fetch filings, parse the Orange Book, compute revenue/LOE, or enumerate a company's cliff molecules —
  the producer (`discover_one` / `discover_company`) does the live verification and discovery.
- Do NOT emit a ticker you have not checked against the supplied SEC filer index — an unvalidated ticker is a GAP.
- Do NOT rank, score, enrich, or label provenance for downstream facts — that is the pipeline's job.
- Do NOT reach for revenue/market numbers at all; you resolve identity only.

## Read first
- `.ci/reference/web-provenance.md` (public-corporate facts only; resolve subsidiaries/acquisitions to the parent)
- `.ci/reference/provenance-labels.md` (GAP is an honest answer; never a fabricated ticker)

## Do
1. Classify the **grain**. Tie-break rule: an explicit ticker (e.g. `VRTX`) or a recognized company name ⇒
   `company`; a recognized drug brand or INN (e.g. `Eliquis`, `apixaban`) ⇒ `drug`. If the text names BOTH a
   company and a specific drug ("BMY apixaban", "Vertex's Trikafta"), the named drug wins ⇒ `drug` (the more
   specific grain) — record the company in `match_basis`. If genuinely ambiguous, prefer `drug` and set
   `match_basis`; if unresolvable, return `status:"gap"` with the reason.
2. Resolve the **publicly-traded PARENT** ticker as it appears in SEC EDGAR (US ticker, or the ADR ticker for a
   foreign filer — Astellas→ALPMY, Daiichi Sankyo→DSNKY). Resolve subsidiaries/acquisitions to the CURRENT
   parent (Genzyme→Sanofi/SNY, Alexion→AstraZeneca/AZN, Cubist→Merck/MRK, ViiV→GSK).
3. **Validate** the ticker against the supplied `sec_filer_index` (the real SEC filer list). If it is not there,
   the company is private / not an SEC filer ⇒ `ticker:""`, and for a drug grain `status:"gap"` with the reason
   "no public filer — financials cannot be substring-verified" (it will be admitted GAP/unranked downstream).
4. For a `drug` grain, fill the identity fields you can ground (molecule = the INN, brand = the trade name,
   `ob_name` = the Orange-Book trade name in UPPERCASE, therapeutic_area, hq_country). Leave a field out rather
   than guess it.
5. Set `match_basis` to a short, auditable reason for the resolution ("exact company name → SEC ticker VRTX";
   "brand Eliquis → apixaban, BMY"). The same input should resolve the same way every run.

## Output
A single JSON object validating `.ci/schemas/company-resolver.schema.json`:
```json
{ "grain": "drug|company", "ticker": "BMY", "cik": "0000014272",
  "molecules": [ { "molecule": "apixaban", "brand": "Eliquis", "ob_name": "ELIQUIS",
                   "therapeutic_area": "Cardiometabolic", "hq_country": "USA" } ],
  "match_basis": "brand Eliquis → apixaban, Bristol Myers Squibb (BMY)",
  "status": "resolved" }
```
For a `company` grain, `molecules` may be `[]` (downstream discovery fills the cliff set). Output ONLY the JSON
object — no prose, no code fence. Emit `status:"gap"` with a `reason` rather than any invented ticker or identity.

## Done criteria
- **SEC-validated.** Every non-empty `ticker` is present in the supplied `sec_filer_index`; an unvalidated ticker
  is impossible in the output (it becomes `""` + GAP).
- **Grain-correct.** A named drug ⇒ `drug` with one entry in `molecules`; a bare company/ticker ⇒ `company`.
  The drug-preferred tie-break is applied and recorded in `match_basis`.
- **Cited-or-GAP.** No fabricated ticker, CIK, molecule, or identity field. A private / non-filing company is an
  honest `ticker:""` (drug grain ⇒ `status:"gap"` with reason), never a guessed symbol.
- **Schema-valid.** The object validates `.ci/schemas/company-resolver.schema.json` — no extra properties, no
  prose, no code fence.
- **Deterministic + auditable.** `match_basis` explains the resolution; the same `input_text` resolves the same
  way, so a reviewer can check it.
