# `/dk-stage` — files it reads, and the skills either side of it

## Reference files

Read as needed:

- `.dk/templates/stage-status-template.md` — the literal skeleton `init` writes. Preserve section order.
- `.dk/templates/example-stage-status.md` — a worked example. Use this when `init` is uncertain about grouping.
- `.dk/templates/gate-vocabulary.md` — the lexicon for emoji, deferral reasons, and gate types. Keep it closed — don't invent new reason tags without adding them here first.

## Integration with sibling skills

`/dk-implement` and `/dk-swarm` are **stage-aware** — when `stage-status.md` exists in the feature dir, they:

1. Default their task range to the current stage's range (if the user input is empty or `stage-current`).
2. Update the matching `⏳` → `✅` line in `stage-status.md` as each task completes.
3. Emit `Next: run /dk-stage close` when the stage's task range is fully `✅`.

If `stage-status.md` does not exist, they behave exactly as they always did. The stage-awareness is opt-in, feature-scoped, and backwards compatible.

