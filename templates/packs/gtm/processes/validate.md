# Process: validate

**Skill:** `/gtm.validate` · **Goal:** the consistency gate — one canonical value per figure, every output
reconciles to it, and the key-account thesis is cited-or-GAP. Built on the shared `dk_runtime.verify` engine.

## Steps
1. `python -m gtm validate`. The runtime:
   - refreshes **`FACTS.md`** (at the pack root) — the **canonical figures ledger** (raise, post, dilution,
     entity, M24/NTM ARR, multiples, margin, win rate, LTV:CAC, key-account ARR, scenario ARRs), each with
     source + runtime field. ONE true value per figure, computed from `config.yaml` + the model.
   - reconciles the valuation (NTM × multiple vs post, ±15% band).
   - **lints every current output** (`outputs/gtm/**/latest.md`) and BLOCKs on:
     - a **superseded** raise/post figure reading as current (derived from `raise.other_figures_seen`),
     - a **non-canonical raise entity** in the use-of-funds headline,
     - a load-bearing **headline** (M24 ARR, raise, post) that disagrees with the ledger,
     - a `latest.md` pointing at the **wrong report family** (e.g. valuation ↔ round-options).
   - runs the **`ci_grounding`** gate — the `ci` pack's **cited-or-GAP** contract applied to the key-account
     motion: BLOCK when the expansion runway is missing/uncited, WARN when LoE / revenue-at-risk is a GAP in
     the universe snapshot. Close it by materializing the cited universe (`/gtm.targets` against a live
     `ci` backend).
   - WARNs on unresolved placeholders (`[CONFIRM]`/`[TODO]`/`TBD`).
2. Exit code is **non-zero on any BLOCK** — wire as a pre-share / pre-commit gate. Run a single gate with
   `python -m gtm validate --gate ledger|ci_grounding`.

## Output
- `FACTS.md` (committed ledger) · console findings (BLOCK / WARN) · exit code.

## Rules
- The ledger is **generated** — never hand-edit; change `config.yaml` / the model and re-run.
- Superseded figures live only in `raise.other_figures_seen` (and an archive), never in a current output.
- The verification engine (`dk_runtime.verify`) is shared with the `ci` pack — same cited-or-GAP discipline.
