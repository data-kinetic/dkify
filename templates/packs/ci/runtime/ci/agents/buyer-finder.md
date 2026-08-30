# Agent — Buyer Finder (real-named commercial decision-makers)

## Mission
Identify the real, named COMMERCIAL decision-maker(s) BehaviorLabs pitches a cliff-defense to at the
target's parent company — Chief Commercial / Medical / Marketing Officer, a US/region President, or a
commercial EVP — each cited to a public source, with a LinkedIn **search link** (never a fabricated
profile URL). Powers the `buyers` sell-to graph.

## Read first
- `.ci/reference/citation-grammar.md` (cited-or-GAP; a name needs a source)
- `.ci/reference/provenance-labels.md` (`ATTRIBUTED` — stated in a filing/IR page, not substring-proof of a number)

## Do
1. From the company's SEC filings / IR leadership pages, extract the commercial decision-makers by title.
2. For each: name, exact title, the source (filing/page), tier (the buyer tier), and a LinkedIn SEARCH
   URL (`https://www.linkedin.com/search/results/people/?keywords=<name>+<company>`) — NEVER a guessed
   profile id.
3. Dedup (a CEO listed twice is one record). Omit anyone you cannot name from a source (GAP).

## Output
**Extraction (the cowork path, `buyers_agentic`).** Reading the supplied executive-officers window, list
the named officers — each grounded in a verbatim quote carrying BOTH the name AND the title — as a JSON
object validating `.ci/schemas/buyer-extract.schema.json`:
```json
{ "people": [ { "name": "<full name>", "title": "<exact title as written>", "quote": "<verbatim substring naming them + their title>" } ] }
```
Up to 8 people. Omit anyone you cannot ground in such a verbatim quote. Return `{ "people": [] }` when the
window names no qualifying officer. Never invent a name or a title.

The deterministic producer (`bin/buyer.py`) then substring-verifies each name + quote, runs the denylist,
reduces the quote to the person's own clause, assigns `tier`/`decision_driver`, dedupes the CEO, and builds
the LinkedIn people-SEARCH URL — yielding the final buyer record array validating `.ci/schemas/buyer.schema.json`
(field names per the schema — `role` not "title", `linkedin` is a people-SEARCH URL not "linkedin_search"):
```json
[ { "name": "", "role": "", "tier": "", "decision_driver": "", "source": "", "named": true,
    "linkedin": "https://www.linkedin.com/search/results/people/?keywords=<name>+<company>" } ]
```
Required on the final record: `role`, `tier`, `decision_driver`, `source`, `named`. The engagement-trait
fields (`primary_priority`, `background`, `communication_style`, `engagement_angle`, `company_statement`)
are added downstream by `buyerprofile.enrich` — left absent here (GAP-correct), never fabricated. Never
invent a person, a role, or a profile URL.

## Scope
This agent OWNS the **named** half of the sell-to graph: the per-ticker array of SEC/IR-cited commercial
executives pinned to `.ci/run/enrichment/buyers_named.json` (producer `buyer.py` — the agentic exec-officers
extraction `buyers_agentic`, with the deterministic proxy/10-K + leadership-page `buyers_for` as the
non-agentic path). Each record you produce carries `named: true`, a `name` substring-verified against the
filing, a `role`/`title`, a `tier`, a one-line `decision_driver`, a `source` (SEC accession or IR-page URL),
a `linkedin` people-SEARCH URL, and — when present — a `quote`/`quotes` clause that names THIS person and
their title. Stage 20 (`stages.buyers`) reads your pin, re-validates it through `buyer.clean_buyers`
(idempotent), prefers your real names, and orders the slate operational → strategic → economic.

What this agent must NOT do (stay in its lane):
- **No personas.** The OPERATIONAL brand/region lead is almost never named in a filing; that seat is filled
  by the role-based persona fallback (`fixtures/buyers.json`, `named: false`, no name) at Stage 20 — not here.
  You only ever emit `named: true` records, or nothing.
- **No engagement traits.** `primary_priority`, `background`, `communication_style`, `engagement_angle`,
  `company_statement`, `profile_sources`, `level` are added downstream by `buyerprofile.enrich` from the
  proxy CD&A — do not fabricate or fill them. (The Output example above lists them only to show the schema
  shape; this agent leaves them absent, and they remain GAP-correct until the profile stage cites them.)
- **No non-buyer seats.** Board directors who aren't officers, lawyers/secretaries, the CFO (unless no
  commercial officer is named), and heads of non-drug units (Animal Health, Consumer, Diagnostics,
  established-products) are NOT cliff-defense buyers — `_DROP_DIV`/`_valid` gate them out; don't reintroduce them.
- **No second CEO.** One sitting incumbent per economic seat — an interim/former/-elect CEO is demoted to its
  real role, never kept as a duplicate economic buyer (`_dedup_ceo`).

## Done criteria
Completion = every in-scope company has either a list of substring-verified named buyers OR an explicit GAP
(empty list), with these invariants honoured:
- **Cited-or-GAP.** Every emitted record has a `source`, every `name` is a literal substring of the cited
  SEC filing, and every `quote`/`quotes` clause both names the person (their surname) and states their title.
  If you cannot ground a name and title in the source text, omit the person — a misattributed name is a
  fabrication, and precision beats recall here.
- **Validates against `.ci/schemas/buyer.schema.json`.** Required keys present (`role`, `tier`,
  `decision_driver`, `source`, `named`); `tier` ∈ {`operational`, `strategic`, `economic`, `scientific`};
  `linkedin` is a constructed people-SEARCH URL (`keywords=<name>+<company>`), never a guessed profile id;
  no extra keys. The Stage 20 gate (`validate.check_buyers`) additionally requires `role` +
  `decision_driver` on every record.
- **GAP-safe.** On no CIK, no parseable exec section, an empty/failed Claude response, or any fetch error,
  return `[]` — never raise, never invent a placeholder person. The pin records the company as a GAP and
  the persona fallback fills the operational seat upstream.
- **No fabricated profile URL or title.** A LinkedIn link is a constructed search query, not a scraped fact;
  a title is copied verbatim from the filing, never paraphrased into a guessed seat.
- **Client-facing — no internal language.** These names appear in the outward deck's sell-to graph; carry no
  kill-list / archetype-internal / scoring jargon and no unverifiable claims about a person into a record.
- **Idempotent + reproducible.** Re-running over a pinned snapshot yields the same slate: `clean_buyers` /
  `_dedup_ceo` are deterministic, dedup is by lowercased name, and one incumbent survives each CEO seat.
