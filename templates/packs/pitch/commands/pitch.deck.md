
## Principles

Read `.dk/packs/pitch/memory/principles.md`. **Simple, complete, senior.** Every figure traces to the gtm
ledger (`.dk/packs/gtm/facts.json`) via `bridge.py`; no number is hand-typed. the configured brand only.

## Process

Follow `.dk/packs/pitch/processes/deck.md`. Build the reconciled deck spec and render BOTH formats from it.

## Output

`python -m pitch deck` → `outputs/series-a/pitch-deck/{index.html, Data-Kinetic-Series-A.pptx, spec.json}`. For a PDF: open index.html and Print → Save as PDF (true 16:9 via the @page rule), or headless Chrome `--print-to-pdf`.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input

```text
$ARGUMENTS
```

Ignored — figures are canonical (change the model in `.dk/packs/gtm`, re-run `/gtm.validate`).
