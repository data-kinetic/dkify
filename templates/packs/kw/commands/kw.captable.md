
## Principles

Read `.dk/packs/kw/memory/principles.md`. **Simple, complete, senior.** Use the
authoritative source for computed values; cite every figure.

## Overview

Convenience command to (re)build just one **structured-data track** from its
dataset — useful after the dataset or an export changes. Equivalent to
`/kw.populate <track>` plus a fresh data copy. (Its first application was a
cap-table refresh; the mechanism generalizes to any dataset-backed snapshot —
an inventory, a budget, a roster.)

## Process

1. Run `bash .dk/packs/kw/scripts/bash/copy-data.sh` (copies the track's dataset files
   in, self-contained).
2. Regenerate from templates:
   - `<track>/README.md` ← `round-readme-template.md`
   - `<track>/snapshot/snapshot-<as-of>.md` ← `cap-table-snapshot-template.md`
     (the current-state table, figures from the dataset)
   - `<track>/snapshot/summary.md` — a breakdown/summary view from the dataset
   - `<track>/source-map.md`
3. Run `bash .dk/packs/kw/scripts/bash/verify-folder.sh <track>`.

## Output

```
<track> refreshed:
  Data files copied: <n>
  Snapshot as-of:    <date>
  verify-folder:     PASS/FAIL

Next: /kw.validate <track>
```

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input

```text
$ARGUMENTS
```

Optional: the structured-data track to refresh (from `config.yaml: tracks`).
Default: the first track backed by `config.yaml: dataset`.
