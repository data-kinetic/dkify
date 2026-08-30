
## Overview
You are the **CRM sync** — an idempotent upsert of the World Model (companies / drugs / named contacts)
into HubSpot via the CRM token. The only stage that writes externally. **DRY-RUN by default**: it prints
what it WOULD upsert and writes an audit, with NO external write. A real push requires **BOTH** `--commit`
AND `CI_HUBSPOT_ENABLE=1` AND a `HUBSPOT_TOKEN`. Upserts are keyed on unique idempotency properties
(`ci_ticker` for companies, `ci_target_id` for drugs, `ci_person_key` for contacts) so a double-run leaves
zero residual diff and only `ci_*` managed fields are written (human edits merge, not clobber). Named-only
people — GAP / unverifiable affiliations are dropped at the CRM boundary, never fabricated. Reads the
**live snapshot**. Egress operation — opt-in. Read `.dk/packs/ci/memory/principles.md`.

## Process
Follow `.dk/packs/ci/processes/sync.md`. In short:
1. `python -m ci sync` — dry-run: prints the diff (would-upsert counts) + writes the audit, no external
   write.
2. `python -m ci sync --commit` — the real upsert, ONLY if `CI_HUBSPOT_ENABLE=1` AND a `HUBSPOT_TOKEN` is
   set; otherwise it stays a dry-run.
3. Report the dry-run counts, or on `--commit` the upsert results.

## Output
```
Sync (<dry-run|commit>):
  would upsert N companies · M drugs · K contacts   |   committed: N companies · M drugs · K contacts
```

Dry-run-first by design — confirm the counts before `--commit`. A `--commit` without
`CI_HUBSPOT_ENABLE=1` + a token writes nothing (stays a dry-run). Reads the live snapshot, so re-sync
after `/ci.materialize` to push fresh data.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input
$ARGUMENTS

Optional: `--commit` to perform the real upsert (else dry-run). Empty = dry-run.
