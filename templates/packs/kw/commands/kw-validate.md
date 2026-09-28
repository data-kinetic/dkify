
## Principles

Read `.dk/packs/kw/memory/principles.md`. **Verify before done** — do not check a box
you have not verified. A recorded gap is a PASS; a silently missing value is a FAIL.

## Overview

You are the **consistency gate**. Confirm every populated doc was built from a
template, has no stray placeholders, reconciles with the dataset / `FACTS.md`,
and cites its sources. Produce a checklist per track and report PASS/FAIL.

## Process

Follow `.dk/packs/kw/processes/validate.md`. In short:

0. Lint the design layer (zero errors required): each brand
   `bash .dk/packs/kw/scripts/bash/lint-design.sh .dk/packs/kw/design/brands/<brand>.DESIGN.md`
   and `... lint-design.sh .dk/packs/kw/design/FACTS.md --facts`. The `--facts` `drift`
   rule reconciles the canonical figures against `config.yaml: figures`.
1. Run `bash .dk/packs/kw/scripts/bash/verify-folder.sh <track>`; resolve missing files.
2. Grep each doc for unresolved placeholders (`[NEEDS SOURCE]`, bare `[...]`);
   each must be resolved or a recorded open item.
3. Shared figures are auto-reconciled by step 0. Spot-check what the ledger
   doesn't cover: any locally-computed figure traces to the dataset/a source, and
   any two-source discrepancy is surfaced (both values), not silently merged.
4. Confirm every `.dk/packs/kw/memory/sources.md` row has a status and known gaps are
   present as open items.
5. Write `<track>/validation-checklist.md` from
   `templates/validation-checklist-template.md` with each box checked or the
   failure noted. Re-run until PASS.

## Output

```
Validation:
  <track>: PASS/FAIL   <track>: PASS/FAIL
  Unresolved: <list or none>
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
