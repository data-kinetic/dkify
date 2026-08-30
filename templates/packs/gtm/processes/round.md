# Process — `/gtm.round` (financing options)

Model the financing structures against the re-based scenario ladder. The raise **size** funds expansion
(key-account + partner headcount → key accounts → ARR); this shows what each structure buys and costs.

## Inputs
- `forecast.scenarios()` — the re-based ladder (Conservative/Base/Aggressive) + their headcount.
- `config.yaml: round` — `founder_pct_pre` (from your pro-forma cap table), `costs` (loaded key-account
  hire / partner-manager / non-GTM 24-mo base), and the `options` list (each: raise, post-money, which
  scenario it funds).

## What it computes
- **Capital need per scenario** = 24-mo GTM team (key-account hires × loaded cost + partner managers ×
  loaded cost, one manager per `partners_per_manager`) + the scenario-independent `non_gtm_24mo_usd` base.
- **Per financing option**: dilution = raise ÷ post; founder-after = `founder_pct_pre` × (1 − dilution);
  entry multiple = post ÷ NTM ARR (M12) and post ÷ M24 ARR; whether the raise covers the funded scenario.

## Steps
1. `/gtm.forecast` first (the ladder feeds this).
2. `python -m gtm round` → `outputs/gtm/valuation/round-options-<date>.md`.
3. Check the **Hold** option reproduces your canonical raise/post and founder-after (matches the pro-forma).
4. Note any option flagged **short** (raise < scenario capital need) — e.g. a bridge that needs a follow-on.

## Guardrails
- Round terms are the founder's decision — model + recommend, never set them unilaterally.
- Keep `round.founder_pct_pre` in sync with the cap-table pro-forma.
