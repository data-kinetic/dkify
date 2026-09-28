# Process — `/ci-verify` (single-gate cited-or-GAP verification)

`ci verify <gate>` re-runs ONE named gate from `validate.GATES` against the produced artifacts — the
cited-or-GAP check that catches what a regex can't: a fabricated proof number, an invented competitor, a
mislabelled value, a generic deck. It generates nothing and writes nothing — it only judges what exists,
then hands the fix back to the owning producer command. Read `.dk/packs/ci/memory/principles.md` (the
cited-or-GAP contract) + `.dk/packs/ci/templates/citation-grammar.md` + `provenance-labels.md` first.

## The gate name (required)
`ci verify <gate>` runs exactly one gate. Run `python -m ci verify` with no argument to print the full
list. Representative gates:
- **`market`** — market sizing cited-or-GAP.
- **`ranking`** — the composite target rank is reproducible from its inputs.
- **`lineage`** — provenance lineage is intact (every value traces to a source).
- **`target`** — the add-target admission gate (cited-or-GAP + idempotent admission).
- **`deck`** — the 008 client-deck gate (kill-list strip + anti-fabrication + deck-schema).
Others include `model`, `loe`, `competitors`, `exclusivity`, `revtrend`, `erosion`, `franchise`,
`earnings`, `people`, `swot`, `companies`, `coverage`, `blfit`, `triggers`, `lifecycle`, … (see the list).

## Prerequisites
- The produced artifacts the gate reads exist (`/ci-run` for the deterministic stages; `/ci-deck` for the
  `deck` gate; the materialized/pinned outputs for derived gates). Produce first, then verify.

## Steps
1. `python -m ci verify <gate>` — runs that single gate (e.g. `python -m ci verify market`).
2. On a fail it prints the findings verbatim (field — finding). Fix the ROOT CAUSE in the owning producer
   (a stage, an enrichment, the deck synthesizer), never the value in place; then re-run the producer.
3. Re-run `python -m ci verify <gate>` until clean. Report the verdict + where the fix belonged.

## Config keys
- `validate.GATES` — the registry of valid gate names (the verb's only argument).
- `.dk/packs/ci/templates/citation-grammar.md` / `provenance-labels.md` — the rubrics the gates read.

## Failure handling
- **One gate per invocation.** `ci verify` takes a single gate name; it is not `verify decks`/`verify
  data`. Run it once per gate you want to check.
- **It never edits the fix in.** On a defect it reports the field/finding and you fix the producer:
  a `deck` failure → `/ci-deck`; a dishonest value → `/ci-acquire`/`/ci-gaps` + `/ci-materialize`.
- **Verify the produced output, not the edited function.** If you fixed code but didn't re-produce, the
  gate (correctly) still flags the old value — re-run the producer, then re-verify.
- **A failing gate may not salvage in one pass.** If the same gate keeps failing, the fix is a root-cause
  change in the producer, not another blind re-run.
