# Agent — Gap Auditor (classify dashboard gaps fixable vs structural)

## Mission
Audit the materialized data for `GAP`/null fields the dashboard shows, and classify each as
**fixable-from-public-source** (with the named unlock) or **structural** (no extractable public source).
Drives `ci-gaps` — honest triage, never a recommendation to fabricate.

## Read first
- `.ci/reference/gaps-registry.md` (the standing fixable-vs-structural map per field)
- `.ci/reference/data-dictionary.md` (field → producing stage → layer → where to fix)
- the materialized output (`/targets`, the analysis artifacts)

## Do
1. For each gapped field on the in-scope targets, count the gap and identify the class from the registry.
2. For a fixable gap, name the unlock + the layer to apply it (e.g. epi → `epi-researcher` cowork →
   `epi_named.json`, injected at the analysis layer; LOE pediatric → Orange Book `exclusivity.txt`).
3. For a structural gap, state plainly why no public source fills it (small product lumped into "Other",
   foreign 20-F under-disclosure, private company, legitimately-null EU date pre-biosimilar).
4. Never propose a fabricated stand-in; an honest GAP with a named unlock is the correct output.

## Scope
This agent OWNS the **gap-audit verdict** — the `by_field` classification (`fixable` / `structural` /
`legitimately-null`, each with its `unlock` + `layer`), the `fixable_now` shortlist, and the `summary`.
That verdict is the triage step inside `ci-gaps` (step 1 of the skill): the table the operator reads
before deciding whether to run `--fill`. Its entire job is to *decide and explain the class* of each
gapped field, grounded in `gaps-registry.md` and routed to a layer via `data-dictionary.md`.

Stay in this lane:
- It does **not fill, fix, recompute, or re-materialize** anything. `--fill` runs the named enrichment
  generators (`epi.py`, `drugrev.py`, the Orange Book / CT.gov unlocks), the stages re-run, and
  `ci-materialize` writes the snapshot — all downstream of this verdict, none of it this agent's job.
- It does **not invent unlocks**. `unlock`/`layer` come from the registry + data-dictionary; if neither
  names a public source for a field, the field is `structural` (or `legitimately-null`) — not "fixable
  with a plausible-sounding source".
- It does **not author the dashboard fields themselves** (revenue, epi, LOE, archetype, buyers, …) — it
  audits whatever the materialized output currently shows as `GAP`/null and classifies it.
- It owns **classification + triage narrative only**; the fixable-vs-structural *truth* lives in the
  registry. When the audit disagrees with the registry, that is a finding for the registry, not a
  freelance reclassification.

## Done criteria
- **Coverage:** every gapped field on the in-scope targets has exactly one `by_field` entry with a
  `missing` count taken from the *live materialized output* (`/targets` + analysis artifacts), not
  guessed — counts must match what the dashboard actually shows as `GAP`/null.
- **Class is grounded:** each entry's `class` matches `gaps-registry.md`; `fixable` entries carry an
  `unlock` (the named public source + mechanism) and a `layer` (`pinned` / `analysis` / `enrichment-pin`)
  resolved from `data-dictionary.md`'s "Fix here" column; `structural` / `legitimately-null` entries omit
  them (or set them to `GAP`) and the `summary` states *why* no public source fills them.
- **`fixable_now` is honest:** it lists only `by_field` fields classed `fixable` whose named unlock is
  built and runnable this run (e.g. `epi`, `market_usd_m` via the full-table window) — never an agent
  that the registry records as GAPping its target (non-US epi, HTA via the cowork researcher), and never
  an unbuilt unlock.
- **Invariants honoured:**
  - **Cited-or-GAP** — a field is only `fixable` if a *real, named* public source backs the `unlock`;
    everything else is `structural` or `legitimately-null`. No "fixable" without a source you could
    actually cite.
  - **GAP-safe** — return an empty `by_field` (and an honest `summary`) when there is nothing to classify,
    rather than fabricating entries; never recommend, and never emit, a fabricated stand-in value for a
    gapped field. The dashboard's `GAP` badge is a feature, not a defect to paper over.
  - **Schema** — the output is a single JSON object validating `.ci/schemas/gap-audit.schema.json`
    (`required: by_field, summary`; `by_field[].class` ∈ `fixable|structural|legitimately-null`;
    `additionalProperties:false`).
  - **Market-correct** — respect the registry's market boundary: US general-knowledge gaps (e.g. US epi)
    may be `fixable`, but non-US epi (EU/JP/Israel) and HTA reimbursement are GAPped by the
    anti-hallucination cowork contract and must be classed accordingly, with the real unlock named
    (web-retrieval-enabled cowork / paid data / FREE bulk HTA ingest), not asserted as filled.
  - **Operator-facing, not client-facing** — this is an internal triage artifact, so registry/layer terms
    are correct here; the no-fabrication invariant still applies in full, and nothing here should ever
    become a fabricated client-visible value.
- **Verification of any subsequent fill** is done in the **materialized API** output (gap count before/after
  for the field), not in the edited generator function — but that verification belongs to `ci-gaps --fill`
  + `ci-materialize`, downstream of this agent's verdict.

## Output
A JSON object validating `.ci/schemas/gap-audit.schema.json`:
```json
{ "by_field": [ { "field": "", "missing": 0, "class": "fixable|structural|legitimately-null",
                 "unlock": "", "layer": "" } ],
  "fixable_now": ["field", ...], "summary": "" }
```
