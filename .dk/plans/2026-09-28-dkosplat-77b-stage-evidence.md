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

## Exit gate (DKOSPLAT-77b)

- [x] **Exit gate** — run 2026-09-29 by T026 on the Stage 2 branch at `66bb26c` (T014–T022,
  T024, T025 landed), against `origin/main` at `5ca9863`. Every command below ran as
  `env -u VIRTUAL_ENV COLUMNS=80 uv run --quiet --extra dev …` — the gate's install, since
  `.dk/.venv` does not exist in a fresh worktree.

| check | on `origin/main` (`5ca9863`) | after (this branch) |
|---|---|---|
| `pytest tests/test_stage_evidence.py` | red — collection error, exit 2 | green — 68 passed, no `xfail` left |
| `dkify feature verify --strict` | exit 2, `No such command 'verify'.` | the verb exists (dogfood above) |
| v1 byte-identity, `test_feature_sync.py::test_v1_output_is_byte_identical_to_its_pin` (FR-024) | — | green |
| `pytest tests/test_schemas.py -k v2` — `dk.stage-status.v2` dual validation (FR-025) | — | green — 11 passed |
| `pytest tests/test_schemas.py tests/test_feature_sync.py tests/test_feature_cli.py` | — | green — 216 passed |
| `dkify upgrade --check` | drift — `+ .env.example` | `Up to date.`, exit 0 at T026 (see note: the `.env.example` fix moved to dkify #540) |

Red, from a scratch worktree of `origin/main` with this branch's test file copied in:

```
tests/test_stage_evidence.py:53: in <module>
    from dkify.pipeline.stage import StageEvidence, read_stage_status, write_evidence
E   ImportError: cannot import name 'StageEvidence' from 'dkify.pipeline.stage'
1 error in 1.45s
```

The per-case red — each of the eight closure cases failing on the missing `verify` verb under
`--runxfail` — is quoted in the module docstring of `tests/test_stage_evidence.py` (T015).

**`upgrade --check` was not clean on `origin/main` either.** `.env.example` is the committed,
value-free template dkify writes while `jev.mode` is on (`jev.ensure_jev_env_example`), but
this repo's `.gitignore` line `.env.*` ignored it. So no checkout ever had one, and every
fresh worktree reported `+ .env.example` as drift. T026 adds `!.env.example` after `.env.*`
and commits the file (only the `OPENROUTER_API_KEY=` name, no value [NOLOG]). The manifest row
changes only in `version`; its hash was already this content. The `upgrade` run also
tombstoned the gitignored `.dk/debug-sweep-config.json`, the same fresh-worktree artifact as
T022-B002. That tombstone was not kept.

**Note (2026-10-05) — the `.env.example` fix moved to dkify #540.** The `.env.example` file,
the `!.env.example` line in `.gitignore` and the `version`-only change to its manifest row,
all described above, were moved to dkify #540 (DKOSPLAT-97), which carries the same change plus a CI guard; removed here to avoid a duplicate. They were reverted in a later commit on this branch, so
these three files now match `release/3.0`. The record above stays as it was run at T026. Until
#540 merges, `dkify upgrade --check` on this branch reports the known `+ .env.example` drift,
the same as on `release/3.0`. Nothing in Stage 2's code or tests depends on the file.
