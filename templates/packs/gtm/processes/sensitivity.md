# Process: sensitivity

**Skill:** `/gtm-sensitivity` · **Goal:** the diligence-proofing answer to "which assumptions is this case
resting on, and by how much?" — a tornado of each load-bearing driver's effect on M24 ARR + valuation.

## Steps
1. `python -m gtm sensitivity`. The runtime perturbs each driver to a plausible down/up value on the **live**
   `forecast.compute()` + `valuation.value()` engine (mutating the cached config in place, measuring, then
   restoring — the Base case is never changed), and writes `outputs/gtm/sensitivity/latest.md`:
   - a tornado table ordered by M24-ARR swing (widest first), each row showing the range tested, the
     M24 ARR low→high, the implied valuation low→high, and the swing;
   - a **confidence** tag per driver (`CONFIRMED` / `MODELED` / `ASSUMPTION`) so the reader sees which
     swings sit on assumptions vs actuals.
2. Drivers covered: expansion depth (use-cases/account), key accounts landed, active partners, key-account
   land probability, partner conversion rate, entry multiple (valuation only), and use-case pricing.
3. The report is a `*latest.md` under `outputs/gtm/`, so `/gtm-validate` reconciles its Base column to the
   ledger automatically.

## Output
- `outputs/gtm/sensitivity/latest.md` (+ dated copy). Linked from the memo and the data-room index.

## Rules
- The Base case must round-trip: the command verifies config is restored to base after the sweep
  (`restored_ok`) and warns if not — never commit a run that failed to restore.
- Perturbation steps live in `sensitivity._drivers()`; they are derived from the current config values, so
  the analysis tracks config, not hard-codes.
- Expansion depth is bounded by each account's **real** runway from the target universe — the upside can't be
  inflated past what the cited data carries.
