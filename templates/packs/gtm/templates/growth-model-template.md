# Growth / ARR model — [SCENARIO]

**[COMPANY] · [DATE] · confidential · scenario `[id]`**

> Shape reference for `gtm model` output (rendered by the runtime). Bottoms-up ARR from segment mix ×
> pricing, phased to M24; feeds the cap-table engine's `arrRampQuarterly`.

## Headline
- Total ARR (M24): [$] across [n] customers · gross profit [$] ([%] margin)

## Segment build
| Segment | Customers | Avg ARR | ARR |
|---|---|---|---|

## ARR ramp (quarterly → cap-table forecast.arrRampQuarterly)
| Q0 | Q1 | … | M24 |

## Pipeline reconciliation
[open / won-ttm / deal count / coverage × — from the CRM snapshot, or "unsourced"]

## Source
`config.yaml: scenarios/pricing`; CRM snapshot; cap-table engine.
