
## Principles

Read `.dk/packs/pitch/memory/principles.md`. **Simple, complete, senior.** Every figure traces to the gtm
ledger (`.dk/packs/gtm/facts.json`) via `bridge.py`; no number is hand-typed. the configured brand only.

## Process

Follow `.dk/packs/pitch/processes/all.md`. Run every builder, then gate.

## Output

`python -m pitch all` writes the full set under `outputs/series-a/`. Follow with `/pitch.validate`.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input

```text
$ARGUMENTS
```

Ignored — figures are canonical (change the model in `.dk/packs/gtm`, re-run `/gtm.validate`).
