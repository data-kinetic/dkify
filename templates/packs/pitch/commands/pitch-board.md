
## Principles

Read `.dk/packs/pitch/memory/principles.md`. **Simple, complete, senior.** Every figure traces to the gtm
ledger (`.dk/packs/gtm/facts.json`) via `bridge.py`; no number is hand-typed. the configured brand only.

## Process

Follow `.dk/packs/pitch/processes/board.md`. Render both board documents from the ledger.

## Output

`python -m pitch board` → `outputs/series-a/board/{board-pack.md, two-scenario-one-pager.md}`.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input

```text
$ARGUMENTS
```

Ignored — figures are canonical (change the model in `.dk/packs/gtm`, re-run `/gtm-validate`).
