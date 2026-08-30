# Process: usefunds

**Command:** `/gtm.usefunds` · **Goal:** allocate the canonical raise across growth-tied categories.

## Steps
1. `python -m gtm usefunds`. Applies the bridge split (`config.yaml: use_of_funds.bridge_split`) to the
   round categories, allocates the remainder to geo/hires/runway, and lists the named hires.
   Raise = `config.yaml: raise.canonical`.
2. Report the allocation + hires.

## Output
- `outputs/gtm/use-of-funds/use-of-funds-<date>.md`.

## Rules
- Tie every dollar to a growth driver; adjust in `config.yaml: use_of_funds`.
