# Process: allocate

**Skill:** `/gtm.allocate` · **Goal:** challenge the use of funds — evaluate spend patterns (direct vs
programmatic-partner vs key hires) on the ARR + capital efficiency they actually produce, and recommend the
best split. The diligence-grade answer to "are we spending the raise the right way?"

## Steps
1. `python -m gtm allocate`. The runtime maps each dollar to motion capacity through the **live**
   `forecast.compute()` engine and writes `outputs/gtm/allocation/latest.md`:
   - `$ direct GTM → N heads → key accounts` (capped at the addressable universe),
   - `$ partner → programmatic enablement (fixed)` or `managers (headcount-scaled — the real legacy cost)`,
   - `$ key hires → leadership funded explicitly`, plus fixed platform / G&A / demand-gen lines.
   It sizes each plan's 24-month capital need bottoms-up, **flexes the raise** to it, prices the round off
   that plan's NTM ARR, and reports **capital efficiency = net-new M24 ARR ÷ raise**.
2. Outputs: the **finding** (published partner line vs the motion's real cost), a **spend-pattern table**
   (the configured archetypes + the optimizer pick), the **use-of-funds reallocation** (published vs
   bottoms-up), **model impact vs the current plan**, and the **efficiency frontier** (direct-head sweep,
   universe-saturation point marked).
3. The report is a `*latest.md` under `outputs/gtm/`; per-scenario raises are kept in **table cells** so the
   `/gtm.validate` headline/superseded lint never false-positives — and `validate` exempts the exploratory
   `allocation` practice from those checks anyway.

## Output
- `outputs/gtm/allocation/{allocation-DATE,latest}.md`.

## Rules
- **Report-only.** The harness never mutates `use_of_funds` or `raise.canonical`. To adopt a recommendation,
  set `use_of_funds.allocations` (explicit bottoms-up lines) + `raise.canonical`, then re-run + `/gtm.validate`.
- Inputs live in `config.yaml: capital_planning` (role costs, partner-programmatic budget, key-hire loaded
  costs, fixed lines, buffer, optimizer bounds, archetypes) — all ASSUMPTION, tunable.
- **Funding-only model:** direct heads conflate role types at one loaded rate; per-role rates are a future
  extension. Direct ARR is bounded by the addressable universe — the efficiency ceiling is a feature,
  surfaced in the frontier.
