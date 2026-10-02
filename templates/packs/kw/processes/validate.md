# Process: Validate

> The consistency gate. Backs `/kw-validate`. A track is "done" only when it passes.

## Inputs
- Populated track folder(s)
- `.dk/packs/kw/templates/validation-checklist-template.md`
- `scripts/bash/verify-folder.sh`, `scripts/bash/lint-design.sh`

## Steps (per track)

0. **Design layer** (once, not per-track) — lint every design file; all must
   report zero errors or the gate fails:
   - `bash scripts/bash/lint-design.sh design/brands/<brand>.DESIGN.md` for each
     brand
   - `bash scripts/bash/lint-design.sh design/FACTS.md --facts`
     (this reconciles the canonical figures against `config.yaml: figures` — the
     `drift` rule replaces a manual figure spot-check).
1. **Structure** — run `verify-folder.sh <track>`; resolve any missing files.
2. **Template conformance** — confirm each doc was built from a template and has
   its required sections. Grep for unresolved placeholders: `\[NEEDS SOURCE\]`,
   bare `\[...\]` tokens. Each must be either resolved or a recorded open item.
3. **Data integrity** — the shared headline figures are reconciled automatically
   by `lint-design.sh --facts` in step 0 against `design/FACTS.md`. Spot-check
   what the ledger doesn't cover: any figure a doc computes locally should trace
   to the dataset or a discovered source, and any two-source discrepancy should
   be surfaced (both values labeled), not silently merged.
4. **Provenance** — every `memory/sources.md` row has a status; known gaps are
   present as open items, not dropped.
5. **Write the checklist** — produce `<track>/validation-checklist.md` from the
   template with each box checked or the failure noted. Re-run until PASS.

## Output
- `<track>/validation-checklist.md` (PASS/FAIL + unresolved items)

## Rules
- Do not check a box you have not verified.
- A `NOT FOUND` open item that is *recorded* is a PASS; a *silently missing*
  value is a FAIL.
