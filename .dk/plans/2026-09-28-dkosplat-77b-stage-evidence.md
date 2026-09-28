# DKOSPLAT-77b — stage closure from recorded evidence (part 1 of 3)

Addendum plan for Stage 2 of `030-dkv3-fortnight`. The feature's `plan.md` (Stage 2, steps
1–10) is the design; this file records what the stage proves about this repo's own specs,
and carries its exit gate. Stage 7 (part 3 of 3) appends its own block here.

A ✅ is a claim. `**Closed by**:` is the proof: a SHA on the default branch and the CI run
that passed on it. `dkify feature verify` derives each stage's closure from the two —
`verified`, `claimed`, `unverifiable`, `contradicted` or `open` (FR-022) — and `--strict`
fails on anything that is ticked but not proven (FR-023).

## Dogfood (SC-005)

Run on 2026-09-29, on the Stage 2 branch at `3cffaf6` (T021 and T022 landed; default branch
`origin/HEAD` → `origin/main`), against every spec in this repo that has a
`stage-status.md`:

```bash
dkify feature verify <feature> --strict
```

`.dk/.venv` does not exist in a fresh worktree (see `.dk/gates.yaml`), so the CLI ran as
`env -u VIRTUAL_ENV uv run --quiet --extra dev dkify …` — the same install the gate uses.

| feature | exit | claimed | open |
|---|---|---|---|
| `001-phase7-telemetry` | 1 | 5 | 0 |
| `015-app-harness` | 1 | 5 | 1 |
| `016-marketplace-plugins` | 0 | 0 | 8 |
| `030-dkv3-fortnight` | 0 | 0 | 7 |

No stage is `verified`, `unverifiable` or `contradicted`: no `stage-status.md` in this repo
carries a `**Closed by**:` line yet.

### Claimed stages

Every ✅ stage in the repo, each reported `claimed [marked ✅ with no **Closed by**: evidence]`:

- `001-phase7-telemetry` Stage 1 — Pure projection core + #27 ride-along
- `001-phase7-telemetry` Stage 2 — Scaffold repairs (dkify#26)
- `001-phase7-telemetry` Stage 3 — Consent gate + credentials
- `001-phase7-telemetry` Stage 4 — Exporter, outbox, journal, audit
- `001-phase7-telemetry` Stage 5 — Harness events (probe-gated) + polish
- `015-app-harness` Stage 1 — Foundation: registry, harness model, render plumbing
- `015-app-harness` Stage 2 — Rendering live in init and upgrade (US-1, US-2)
- `015-app-harness` Stage 3 — Verify, removal, namespaces, requires (US-3..US-6)
- `015-app-harness` Stage 4 — Ledger and invocation with dashed IDs (US-7)
- `015-app-harness` Stage 5 — Pack command IDs migrate to dashes (US-10)

`--strict` output, verbatim:

```
strict: 5 stage(s) not verified — Stage 1 (claimed), Stage 2 (claimed), Stage 3 (claimed), Stage 4 (claimed), Stage 5 (claimed)
```

for both `001-phase7-telemetry` and `015-app-harness`. `015` Stage 6 (Context, pack
deprecation, docs, final gate) is `open`, as is every stage of `016` and `030`.

### Backfill: none

Nothing was backfilled (A-011). None of the ten stages recorded the SHA that closed it, and
naming one now from `git log` would be a guess written in the format of a proof — exactly
what `claimed` exists to tell apart. They stay `claimed`, and `--strict` keeps failing on
`001` and `015`, which is the correct answer.

A stage earns `**Closed by**:` only through `dkify feature evidence F --stage N --pr <n>`
(or `--sha … --ci-url … --ci-conclusion …`) with a merge commit and a CI run that can be
named. Stages of `030` closed before Stage 2 reaches `main` are recorded that way once it
merges; until then `verify` reports them as `claimed`.
