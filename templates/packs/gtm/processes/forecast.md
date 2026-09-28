# Process — `/gtm-forecast` (realistic Base case)

Bottoms-up, motion-driven revenue forecast — the **realistic Base case**. Grounded in CRM actuals + the
go-forward `pricing` matrix + (optionally) the configured target universe.

## Two motions (net-new ARR on the confirmed base)
- **Partner-led (Tier-2 SaaS):** partners × logos/quarter × use-cases/logo × Tier-2 price. Drivers in
  `config.yaml: forecast.motions.partner`.
- **Key accounts / Forward-Deployed (Tier-1 private):** key accounts × expansion units × use-cases/unit ×
  Tier-1 price; land-and-expand (depth ramps, bounded by team capacity). When `ci_grounded` and a target
  universe snapshot exists, `key_accounts_m24` is capped at the addressable account count and
  `molecules_per_account_m24` is the universe's median expansion-unit count.

The motion series are **net-new on top of the confirmed base** (the q0 level is subtracted so the base's
current production isn't double-counted).

## Steps
1. Refresh inputs: `/gtm-crm` (CRM actuals → win rate, motion split, confirmed base) and (optionally)
   `/gtm-targets` (universe → key accounts + units).
2. `python -m gtm forecast` → `outputs/gtm/growth/forecast-<date>.md`.
3. Read the headline M24 ARR and the grounding line. Sanity-check it lands **between** Conservative and
   Aggressive — that's the "realistic" band. If it exceeds Aggressive, the motion drivers are too hot;
   calibrate `config.yaml: forecast.motions` down.
4. The report decomposes each scenario into the partner logos + key accounts × units it requires, and
   flags feasibility vs the current win rate / velocity.

## Calibration levers (`config.yaml: forecast`)
- `base_arr_usd`, `win_rate` — from CRM actuals (don't invent).
- `motions.partner`: `partners_m24`, `logos_per_partner_per_quarter`, `use_cases_per_logo`, `ramp_win_rate`.
- `motions.fde`: `key_accounts_m24`, `use_cases_per_molecule`, `fde_capacity_accounts` — `key_accounts_m24`
  and `molecules_per_account_m24` are overridden by the target universe when present.

## Guardrails
- Pricing comes from the `pricing` matrix (go-forward), never historical services deal sizes.
- The confirmed base is kept separate from the modeled net-new — never blend them.
- Every driver is sourced (CRM / universe / sourced config) or flagged `[ASSUMPTION]`.
