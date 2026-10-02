# Finance figures — validation vs bank

**{{COMPANY}} · generated {{DATE}} · as-of {{AS_OF}} · confidential**

> Built by `/cf-validate`. Checks the numbers the finance story rests on against bank
> actuals. Severity = how far actual drifts from the claimed figure (OK ≤2%, LOW ≤10%,
> MEDIUM ≤25%, HIGH >25%). Fix anything above OK before quoting it to investors.

## Headline

- Cash position (bank): **{{CASH}}**
- Runway (from actual burn): **{{RUNWAY}}**

## Checks

{{CHECKS_TABLE}}

## Findings & actions

{{FINDINGS}}

## Notes

- Claimed figures trace to `.dk/packs/cf/config.yaml: financing`.
- Actuals trace to the Plaid feed in the local store (run `/cf-sync` first).
- This report flags drift; it does not rewrite the upstream source-of-truth docs.
