# Process: dataroom

**Skill:** `/gtm.dataroom` · **Goal:** generate the model-grounded half of the data room so diligence
figures can never drift from the figures of record.

## Steps
1. `python -m gtm dataroom`. The runtime assembles three artifacts under `outputs/gtm/data-room/`, every
   figure driven by `validate.canonical_facts()` (the same ledger `/gtm.validate` enforces):
   - **`metrics-latest.md`** — a one-page KPI fact sheet (ARR, win rate, M24/NTM ARR, gross margin,
     LTV:CAC, NRR, key-account $/account), each with its basis.
   - **`round-terms-latest.md`** — the recommended round (raise/post/dilution/founder %, NTM/M24 multiple),
     the financing-options table, and the 24-month use-of-funds split.
   - **`index-latest.md`** — a diligence index: figures of record, the named opportunity universe (when a
     target backend is grounded), and links to every generated gtm artifact with a status mark.
2. Each file is a `*latest.md` under `outputs/gtm/`, so **`/gtm.validate` scans it automatically** — the
   pack reconciles to the ledger like any other output. Run validate after to prove it.

## Output
- `outputs/gtm/data-room/{metrics,round-terms,index}-latest.md` (+ dated copies), committed.

## Rules
- The pack is **generated** — never hand-edit it; change `config.yaml` / the model and re-run, then
  `/gtm.validate`. This is the data-room analogue of the FACTS ledger discipline.
- Refresh order after any modeling change: `/gtm.forecast` → `/gtm.valuation` → `/gtm.round` →
  `/gtm.memo` → `/gtm.dataroom` → `/gtm.validate`.
- Thesis figures (revenue-at-risk) come from the configured target backend; the label adapts (estimate
  vs cited) to what the backend actually carries.
