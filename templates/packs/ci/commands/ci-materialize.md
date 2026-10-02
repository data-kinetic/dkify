
## Overview
You are the **publisher**. Read the computed analysis artifacts (`.dk/packs/ci/data/run/analysis/*`) and upsert
the read model into the **shared Postgres** (`ci.company` / `ci.molecule` / `ci.market` / `ci.competitor`
/ `ci.person` / …) as an **append-only snapshot**. A live-sized universe writes `is_live=true` (the
universe the Metabase boards read); a fixture/selftest run writes `is_live=false` so it can never clobber
the live snapshot. A value only propagates if re-derived at the layer that produces it — verify in the
**materialized output**, never the edited function. Read `.dk/packs/ci/memory/principles.md` +
`.dk/packs/ci/templates/data-dictionary.md`.

## Process
Follow `.dk/packs/ci/processes/materialize.md`. In short:
1. If stage ids were given (e.g. after `/ci-acquire` or `/ci-gaps` changed a pin), re-run them first
   (`python -m ci run <NN>`) — `materialize` does NOT re-run stages, it only projects file artifacts.
2. `python -m ci materialize` → a new append-only snapshot in the provisioned `ci` DB.
3. Verify the snapshot recovered: row counts + the changed field(s) in the materialized output.

## Output
```
Snapshot <id> (is_live=<true|false>): company=.. molecule=.. market=.. competitor=.. person=..
DB: <postgres (provisioned) | sqlite fallback>
Next: /ci-deck · /ci-dashboard
```

Append-only — re-materializing an identical universe refreshes that snapshot in place; a different
universe yields a new snapshot. A sub-threshold (fixture) run stays `is_live=false` and the boards
never promote it.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input
$ARGUMENTS

Optional: stage ids to re-run first (e.g. after an enrichment changed a pinned input). Empty = materialize
the current analysis artifacts.
