# Process: scenarios

**Command:** `/gtm.scenarios` · **Goal:** the Conservative / Base / Aggressive ladder + quarterly ramps.

## Steps
1. `python -m gtm scenarios`. Emits the three scenarios with ARR, customers, gross profit, and the
   per-quarter ARR ramp. Each is the **same forecast engine** run at a different raise-funded expansion
   level (driver sets in `config.yaml: scenarios.list[*].drivers`) — ARR is computed, not hardcoded.
2. Report the three; flag Base as recommended (anchor).

## Output
- `outputs/gtm/scenarios/scenarios-<date>.md`.

## Rules
- Don't invent a scenario — edit the drivers in `config.yaml: scenarios` and re-run.
