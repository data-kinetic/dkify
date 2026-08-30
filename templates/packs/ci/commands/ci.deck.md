
## Overview
You are the **deck synthesizer** — the only sanctioned path to the outward-facing client deck. For each
target: WOW-led, archetype-tilted synthesis → adversarial **red-team** (the 9-axis deck-reviewer) → the
**008 deck gate** (kill-list strip + anti-fabrication + deck-schema) → store the HTML in the **live
snapshot**. A deck that still fails the gate after one re-render is **REFUSED**, never shipped. The deck is
about THEIR drug + OUR value: cited-or-omit, zero internal language, no fabricated proof (an empty
`proof_points` is correct — never a fabricated case study). Needs the `claude` CLI on PATH. Read
`.dk/packs/ci/memory/principles.md` + `.dk/packs/ci/templates/deck-contract.md` / `archetype-rubric.md` /
`kill-list.md`. The deck-reviewer contract the red-team uses ships at `.dk/packs/ci/runtime/ci/agents/`.
With `--pptx` it ALSO renders an editable PowerPoint to `.dk/packs/ci/outputs/decks/<id>.pptx` (same cited,
gated content as the HTML) via the agentic PPTX renderer.

## Process
Follow `.dk/packs/ci/processes/deck.md`. In short:
1. `python -m ci deck $ARGUMENTS` — builds the dossier, runs the per-lens analyses + red-team, gates, and
   stores each deck in the latest `is_live` snapshot.
2. A REFUSED deck prints its gate failures verbatim — fix the root cause (a leaking lens brief, a bad
   competitor row via `/ci.acquire`/`/ci.materialize`), don't re-run blindly.
3. Report each deck's pass/fail + the stored id. To judge deck QUALITY beyond the mechanical gate, run
   `/ci.verify`.

## Output
```
Decks (<id|--top N>):
  <target_id> ✅ → outputs/decks/<id>.html (+ live snapshot)   <target_id> ⛔ REFUSED (<gate fails verbatim>) …
Next: /ci.verify (adversarial quality)
```

Each gated deck is written to `.dk/packs/ci/outputs/decks/<id>.html` (open it directly) and, when a live
snapshot is up, persisted to `ci.artifact` (`/ci.materialize` first). With `--pptx` an editable
`.dk/packs/ci/outputs/decks/<id>.pptx` (same cited content as the HTML) is also written. No slides ⇒ no deck
(by design — never a fabricated stand-in). Open the `outputs/decks/` HTML to review.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input
$ARGUMENTS

A `<target_id>` (one deck) or `--top N` (the top-N targets by composite rank), plus optional `--pptx`.
