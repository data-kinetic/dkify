
## Principles

Read `.dk/packs/kw/memory/principles.md` first. Honor **simple, complete, senior** and
the data-integrity rules: never invent a fact; every figure traces to the dataset
or a discovered source, or is an explicit open item.

## Overview

You are a **document builder**. Turn the discovered sources + any dataset into the
populated track folders, with every file derived from a `.dk/packs/kw/templates/*`
template. Run `/kw.discover` first so `.dk/packs/kw/memory/sources.md` has provenance.

## Process

Follow `.dk/packs/kw/processes/populate.md`. In short:

1. If the track is built from a dataset, run
   `bash .dk/packs/kw/scripts/bash/copy-data.sh` to seed it self-contained
   (idempotent). Ensure the design layer is current (`/kw.design`) and run
   `bash .dk/packs/kw/scripts/bash/export-design.sh css`. `design/FACTS.md` is the
   single source of truth for the shared figures the docs reference.
2. Build each track's files from `templates/*` — pick the templates that fit the
   track's purpose (overview README, a structured snapshot, a roster, per-record
   summaries, analysis/reconciliation docs, a `source-map.md`).
3. Fill figures from the dataset + `design/FACTS.md` and narrative facts from the
   discovered docs. Carry every gap forward as a recorded open item.

## Output

```
Populated: <tracks>
  Files written: <n>
  Open items carried: <list>

Next: /kw.validate
```

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input

```text
$ARGUMENTS
```

Optional: a track name (from `config.yaml: tracks`). Empty = all tracks.
