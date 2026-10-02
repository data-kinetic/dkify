
## Overview
You are the **forecaster**. Produce the realistic Base case — the number that sits between Conservative
and Aggressive — by ramping two GTM motions on top of the confirmed ARR base:
- **Partner-led (Tier-2 SaaS)** — channel/agency-led volume.
- **Key accounts / Forward-Deployed (Tier-1 private)** — land-and-expand on named accounts, with the
  account count and units/account **grounded in the target universe** when one is configured.

Read `.dk/packs/gtm/memory/principles.md`. The confirmed base (CRM won, TTM) and the modeled net-new are kept
strictly separate. Pricing is the go-forward `pricing` matrix, never historical services deal sizes.

## Process
Follow `.dk/packs/gtm/processes/forecast.md`. In short:
1. Refresh inputs: `/gtm-crm` (CRM actuals) and (optionally) `/gtm-targets` (universe).
2. `python -m gtm forecast` → `outputs/gtm/growth/forecast-<date>.md`.
3. Sanity-check: M24 ARR should land **between Conservative and Aggressive**. If it's above Aggressive,
   the motion drivers are too hot — calibrate `config.yaml: forecast.motions` down and re-run.
4. Confirm the grounding line names the source (api vs artifacts) and the addressable accounts.

## Output
```
Realistic Base M24 ARR <$> (confirmed base <$>, win <pct>)  ·  key accounts grounded in <source>
Report: outputs/gtm/growth/forecast-<date>.md
Next: /gtm-valuation, /gtm-round, /gtm-memo, /gtm-publish
```

Never blend the confirmed base with modeled net-new (the motion series are net-new, q0 subtracted). If
the Base case exceeds the Aggressive scenario, it isn't "realistic" — recalibrate, don't ship it.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input
$ARGUMENTS

Ignored (the Base case is canonical). Tune `config.yaml: forecast` to move it.
