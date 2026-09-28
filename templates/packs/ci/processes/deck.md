# Process — `/ci-deck` (per-drug client decks)

Generate, gate, and store the outward-facing client deck(s) — the single sanctioned agentic deck path. The
deck is about THEIR drug + OUR value: cited-or-omit, zero internal language, no fabricated proof. Read
`.dk/packs/ci/memory/principles.md` + `.dk/packs/ci/templates/deck-contract.md` + `archetype-rubric.md` +
`kill-list.md` first.

## Prerequisites
- The `claude` CLI on PATH (the per-lens analyses + red-team + synthesis shell out to it). Run on the
  host, not inside the DB-only app container.
- A live snapshot to store into (`/ci-materialize`). The deck reads the materialized dossier; if the
  analysis artifacts are stale, the deck is stale — materialize first.

## How it works
For each target `python -m ci deck` runs the pipeline:
1. **Build dossier** — assemble the target's facts; drop mis-sourced "branded rivals" before the analysts
   see them (so the count and the rendered cards agree). A "successor" must be NEWER than the index drug.
2. **Synthesis** — WOW-led, archetype-tilted per-lens analyses (the deck-synthesizer contract). Biologics
   say "aBLA (Purple Book)" / "biosimilar", never "Para IV".
3. **Red-team** — the adversarial 9-axis `ci-deck-reviewer` (contract at `.dk/packs/ci/runtime/ci/agents/`).
4. **008 deck gate** — render → `check_deck`: kill-list strip (the KILL_LIST is enforced at three layers —
   generation forbids the tokens, the renderer strips them, the gate FAILS on any survivor incl. a
   fabricated dollar proof) + anti-fabrication + deck-schema. On fail it **regenerates exactly once** then
   re-gates; a deck that still fails is **REFUSED** (not stored), and the failures print verbatim.
5. **Store** — write the HTML into the latest `is_live` snapshot.

## Steps
1. `python -m ci deck $ARGUMENTS` (`<target_id>` or `--top N`).
2. A REFUSED deck prints its gate failures — fix the root cause (a leaking lens brief, a bad competitor
   row via `/ci-acquire`/`/ci-materialize`), don't blind-retry. Two clean re-renders are not retried.
3. Open the gated deck at `.dk/packs/ci/outputs/decks/<id>.html` to review it (it's the shareable deliverable).
4. To judge deck QUALITY (WOW strength, archetype fit, drug-specificity) beyond the mechanical gate, run
   `/ci-verify`.

## Config keys
- `.dk/packs/ci/templates/deck-contract.md` / `archetype-rubric.md` / `kill-list.md` — the deck rubric.
- `.dk/packs/ci/runtime/ci/agents/ci-deck-reviewer.md` — the red-team contract.
- `config.yaml: db` — where the live snapshot is stored.

## Failure handling
- **REFUSED after one re-render.** A surviving KILL_LIST token, a fabricated prior-engagement proof, or a
  contract/anti-generic violation refuses the deck — `store()` returns false and prints the fails. Fix the
  generator/contract, not by re-running.
- **No slides ⇒ no deck (by design).** If synthesis returns no slides, generation aborts rather than emit
  a fabricated deck. A transient empty `claude` reply can cause this — re-run.
- **No fabricated proof.** A deck with no real citable engagement ships with an EMPTY `proof_points` (the
  renderer falls back to the methodology proof) — never a fabricated case study.
- **Needs a live snapshot + DB up to store.** A fresh DB with no `is_live` row can generate + gate a deck
  but cannot store it — `/ci-materialize` first.
- **Dishonest competitive data is caught twice.** If the gate or `/ci-verify` flags an invented rival, fix
  it upstream (`/ci-acquire`/`/ci-materialize`), never by hand-editing the deck.
