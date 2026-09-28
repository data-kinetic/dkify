
## Overview
You are the **scenario builder**. Emit the Conservative / Base / Aggressive growth scenarios with their
per-quarter ARR ramps. Each is the **same forecast engine** run at a different raise-funded expansion
level (driver sets in `config.yaml: scenarios.list[*].drivers`) — ARR is computed, not hardcoded, and
key-account expansion is bounded by the target universe's addressable count. Read
`.dk/packs/gtm/memory/principles.md`.

## Process
Follow `.dk/packs/gtm/processes/scenarios.md`. In short:
1. `python -m gtm scenarios`.
2. Report the three scenarios; flag Base as recommended (anchor).

## Output
```
Scenarios: Conservative <$> / Base <$> (rec) / Aggressive <$>
Report: outputs/gtm/scenarios/scenarios-<date>.md
```

Don't invent a scenario — edit the drivers in `config.yaml: scenarios` and re-run.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input
$ARGUMENTS

Ignored (builds all three).
