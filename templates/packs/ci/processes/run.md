# Process — `/ci-run` (the gated deterministic DAG)

Build the cited World Model stage-by-stage, gating each stage before advancing. The deterministic core is
`network=none` and re-runs byte-equal — no network, no agentic calls. Read `.dk/packs/ci/memory/principles.md`
first.

## The DAG (`config.yaml: stages`)
```
00 catalog → 03 model → 05 loe → 24 exclusivity → 06 market → 07 competitors → 25 threats
   → 08 ranking → 09 people → 11 pitch → 19 signals → 20 buyers → 21 risk → 22 swot → 23 companies
   → 26 company → 27 revtrend → 28 erosion → 29 franchise → 30 replace → 31 triggers
   → 33 lifecycle → 34 capmatch → 35 coverage → 36 blfit → 37 earnings → 32 lineage (LAST, aggregates all)
```
Each stage declares its `network` grant (the deterministic core is `none`; egress is denied otherwise —
`[NETAL]`). `08 ranking` ranks deterministically over the pinned snapshot; `32 lineage` runs last and
aggregates the data-lineage layer.

## Modes (`$ARGUMENTS`)
- empty / `all` → `python -m ci run all` — the full DAG.
- `<NN>` (a stage id, e.g. `06`) → `python -m ci run 06` — one stage + its gate.
- `--resume` → `python -m ci run --resume` — continue at the first non-✅ stage.
- `selftest` → `python -m ci selftest` — the anti-fabrication self-test (proves a fabricated figure fails
  the substring gate and a tampered metric fails the reproducibility gate).

## The gate-pass protocol (fixed)
After a stage runs, its gate validates it: **schema** (the artifact matches its JSON-Schema) +
**substring-verify** (every cited number is a literal substring of its named source) + **reproducibility**
(the `network=none` stage re-runs byte-equal). On failure:
1. Re-run the **owning stage once** and re-gate.
2. On pass → write `✅` to `.dk/packs/ci/data/run/state.json` and advance.
3. On second fail → write `⛔` and **stop the whole DAG** (non-zero exit).

`--resume` continues at the first non-✅ stage, so fix-the-root-cause-then-`--resume` picks up where it
stopped.

## Steps
1. `python -m ci run $ARGUMENTS`.
2. On a ⛔ stop, read the gate's printed failures verbatim. Fix the root cause — the stage function or its
   gate/citation contract — not by re-invoking blindly.
3. `python -m ci run --resume` to continue. Report the ✅/⛔ ladder from `state.json` and where it stopped.

## Config keys
- `config.yaml: stages` — the stage DAG (id · name · func · kind · network · gate). Add a stage by adding
  a row here plus its schema and gate contract.
- `config.yaml: discovery` — the cliff window + universe cap.
- `config.yaml: paths.analysis_out` (`.dk/packs/ci/data/run/analysis`) — where stage artifacts land.

## Failure handling
- **Gate fails twice → ⛔ and stop.** The data or its citation is wrong; fix the offending stage/gate, then
  `--resume`. Don't keep re-running a stage that failed twice.
- **A stage reaching outside its `network` grant** is denied pre-request (`[NETAL]`) — a hard stop.
- **Any `UNCITED` number reaching a materialized output** is a hard stop by design.
- This is deterministic only — it does NOT run the agentic enrichments (`/ci-acquire`), fill gaps
  (`/ci-gaps`), build decks (`/ci-deck`), or publish (`/ci-materialize`). It is the front door; the other
  `ci.*` commands are the specialized stages.
