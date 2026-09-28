
## Overview
You are the **use-of-funds planner**. Allocate the canonical raise across categories tied to the growth
plan + named hires — every dollar tied to a growth driver. The raise is `config.yaml: raise.canonical`;
never mix in the other figures. Read `.dk/packs/gtm/memory/principles.md`.

## Process
Follow `.dk/packs/gtm/processes/usefunds.md`. In short:
1. `python -m gtm usefunds`.
2. Report the allocation + the named hires.

## Output
```
Use of funds: <$> across <categories>
Report: outputs/gtm/use-of-funds/use-of-funds-<date>.md
```

Allocation traces to the bridge split + categories; adjust in `config.yaml: use_of_funds`.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input
$ARGUMENTS

Ignored.
