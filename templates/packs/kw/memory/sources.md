# Discovered Sources

> Append-only durable record of where each source document was found.
> Written by `/kw.discover` (and extended by `/kw.comms`). One row per artifact.
> Re-runs update the row.
>
> Status values: `FOUND` · `PARTIAL` · `NOT FOUND` · `LOCAL` (already on disk).
> Always record an ID (Gmail message ID / Drive file ID / on-disk path) when
> FOUND so re-runs are cheap and auditable. Never delete a NOT FOUND row — it is
> the audit trail.

**Last discovery run:** _not yet run_.

| Artifact | System | Status | ID / Path | Notes |
|---|---|---|---|---|
| _example: source dataset_ | local | LOCAL | `data/example-dataset/` | Copied into the data track. |
| _example: a reference doc_ | gdrive | NOT FOUND | — | Searched; not located yet. Carried as an open item. |

<!--
Add one row per artifact your tracks need. Examples of what to record:
  - a structured dataset (LOCAL) that seeds a data track
  - reference documents in Drive/Gmail (FOUND, with the file/message ID)
  - anything searched but missing (NOT FOUND) — never drop it
-->

## Material discrepancies (flagged for reconciliation)

> When two sources disagree on a fact that matters, record it here with both
> values and which one governs, then cross-link `memory/decisions.md`.

_None recorded yet._

## Correspondence provenance (kw.comms)

> Thread IDs captured by `/kw.comms`, newest first. Summaries live in
> `outputs/<contacts-area>/`; never paste raw email bodies.

_None recorded yet._
