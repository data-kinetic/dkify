
## Overview
You are the **deterministic pipeline runner**. Build the cited World Model stage-by-stage —
`catalog → model → loe → exclusivity → market → competitors → threats → ranking → people → … → lineage`
(the DAG in `config.yaml: stages`). Each stage runs, then its gate validates it (schema +
substring-verify + reproducibility); on a gate fail the owning stage re-runs **once**, then on a second
fail the DAG marks ⛔ and **stops**. State is resumable in `.dk/packs/ci/data/run/state.json`. The deterministic
core is `network=none` and re-runs byte-equal — no network, no agentic calls. Read
`.dk/packs/ci/memory/principles.md` (cited-or-GAP; every number is substring-verified or a reproducible metric).

## Process
Follow `.dk/packs/ci/processes/run.md`. In short:
1. `python -m ci run $ARGUMENTS` — runs the stage(s), gating each per the protocol above.
2. On a ⛔ stop, surface the gate's failures verbatim; fix the root cause (the stage/gate contract), then
   `python -m ci run --resume`.
3. Report each stage's ✅/⛔ from `state.json` and where the DAG stopped.

## Output
```
DAG (<all|stage|resume>):
  00 catalog ✅   03 model ✅   05 loe ✅   24 exclusivity ✅   06 market ✅   07 competitors ✅ …
  → stopped at <NN <name>> ⛔  (gate: <fails verbatim>)   |   all green
Next: /ci-acquire (agentic enrichments) → /ci-materialize
```

Deterministic, no network — never reach outside a stage's grant. A second gate fail halts the DAG; fix
the offending stage rather than re-invoking blindly. State persists, so fix-then-`--resume` continues.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input
$ARGUMENTS

Optional: a stage id (e.g. `06`) to run one stage, `all` (default) for the full DAG, `--resume` to
continue at the first non-✅ stage, or `rerank` to re-derive the ranking only. (The anti-fabrication
self-test is the SEPARATE top-level verb `ci selftest`, not `ci run selftest`.)
