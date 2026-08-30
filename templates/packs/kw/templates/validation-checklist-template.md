# Validation Checklist — [TRACK]

**Run [DATE] · `/kw.validate`**

> The consistency gate. A track is "done" only when every box is checked.

## Structure

- [ ] CHK01 — All expected files present (per `verify-folder.sh [track]`)
- [ ] CHK02 — Folder matches the layout in `bootstrap.md`

## Template conformance

- [ ] CHK03 — Every doc built from a `.dk/packs/kw/templates/*` template
- [ ] CHK04 — No unresolved placeholders (`[...]`, `[NEEDS SOURCE]`) except
  intentional, recorded open items
- [ ] CHK05 — Required sections present in each doc

## Data integrity

- [ ] CHK06 — Every figure traces to the dataset or a discovered source
- [ ] CHK07 — Each doc has a `Source` line / source-map row
- [ ] CHK08 — Shared figures reconcile with `design/FACTS.md`
  (`lint-design.sh --facts` drift PASS)
- [ ] CHK09 — Provisional vs final clearly labeled

## Provenance & gaps

- [ ] CHK10 — Every source-map row has a status (`FOUND`/`PARTIAL`/`NOT FOUND`/`LOCAL`)
- [ ] CHK11 — Known gaps recorded, not dropped or guessed

## Result

**Status:** [ PASS / FAIL ]
**Unresolved items:** [list or "none"]
