
## Overview
You are the **target orchestrator** — add a drug or a company to the **live universe** end-to-end, no
hand-edit of any pipeline file. A thin orchestrator over existing mechanics:
`resolve+grain-detect (cowork) → verify live (SEC revenue + Orange-Book LOE, cited-or-GAP) → idempotent
admit → full deterministic re-rank (ci run rerank) → targeted cowork enrichment of the new molecule(s) →
materialize a DRAFT snapshot → mandatory target gate + adversarial cowork pass → promote to live`.
`--review` leaves a DRAFT for a manual `promote`; `--deck` also generates the gated client deck;
`--hubspot` also syncs CRM (dry-run unless committed). `stage` / `build` batch several adds into one
snapshot; `list` shows added / staged + the current live snapshot. **Idempotent** (re-adding a target
updates, never duplicates) and **cited-or-GAP** (a molecule with no substring-verified revenue is admitted
GAP/unranked with a reason, never fabricated). Read `.dk/packs/ci/memory/principles.md`.

Needs network + the `claude` CLI on PATH + a provisioned DB (it materializes). Live-universe operation
(`CI_LIVE_UNIVERSE=1`).

## Process
Follow `.dk/packs/ci/processes/target.md`. In short:
1. `python -m ci target add "<drug|company>" [--review|--deck|--hubspot]` — resolve → verify → admit →
   re-rank → enrich → materialize DRAFT → gate (+adversarial) → promote (unless `--review`).
2. Batch: `ci target stage "<x>"` queues an add; `ci target build` builds the whole queue into one
   snapshot. `ci target promote <run_id>` flips a reviewed DRAFT live; `ci target list` shows the state.
3. Report the admitted target(s), the draft/live snapshot id, and the gate verdict.

## Output
```
Target (<verb>):
  admit: <TICKER> <molecule> [ranked|gap]  …
  snapshot <run_id> (is_live=<true|false>) · gate <PASS|FAIL: fails verbatim>
Next: /ci.verify · /ci.dashboard
```

A failed target gate keeps the snapshot a **DRAFT** (never promoted) — fix the cited cause, don't re-run
blindly. `--review` always leaves a DRAFT to `promote` after inspection. Admission is idempotent: a
re-add updates the existing row.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input
$ARGUMENTS

A verb: `add "<drug|company>" [--review] [--deck] [--hubspot]` · `stage "<x>"` · `build` ·
`promote <run_id>` · `list`.
