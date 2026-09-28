# Process: deck

**Skill:** `/pitch-deck` · **Goal:** Generate the Series A pitch deck — a self-contained Data-Kinetic-branded HTML deck (board-ready 16:9, print to PDF) plus an editable PowerPoint (.pptx) with native charts, both rendered from one reconciled spec. Every figure traces to the gtm canonical ledger. Run after /gtm-validate.

## Steps
1. Ensure the upstream feed is current: `/gtm-validate` writes `.dk/packs/gtm/facts.json`.
2. Run `python -m pitch deck` → `outputs/series-a/pitch-deck/{index.html, Data-Kinetic-Series-A.pptx, spec.json}`. For a PDF: open index.html and Print → Save as PDF (true 16:9 via the @page rule), or headless Chrome `--print-to-pdf`.
3. Reconcile: `/pitch-validate` (figures), `/pitch-validate --export` (external-send readiness).

## Rules
- Numbers come only from the ledger feed; to change one, change `.dk/packs/gtm` and re-run `/gtm-validate`.
- Illustrative != executed — keep the document chrome honest. Logos stay gated until permission clears.
