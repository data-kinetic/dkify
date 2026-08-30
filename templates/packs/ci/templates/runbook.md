# Reference — Runbook (operate the harness)

Env for everything: `CI_LIVE_UNIVERSE=1 doppler run -p dk-data-applications -c dev -- <cmd>`
(bare runs clobber to fixtures; secrets live in Doppler `dk-data-applications/dev`).

## Run the gated DAG
- `python3 .ci/bin/run.py all` — every stage → gate → re-run-once-on-fail → materialize to Postgres.
- `python3 .ci/bin/run.py <NN>` — one stage by id · `--resume` — first non-✅ stage.
- A single stage then manual materialize: `run.py <NN>` then `python3 .ci/bin/materialize.py`.

## Add a target (one instruction, e2e) — `ci.target`
- One drug: `python3 .ci/bin/target_add.py add "Eliquis"` — resolve+grain (cowork `company-resolver`,
  SEC-validated) → verify live (SEC revenue + Orange-Book LOE, cited-or-GAP) → idempotent append → re-rank
  (`run.py all`) → enrich the new molecule → materialize a DRAFT → target gate + adversarial cowork → promote.
- A whole company: `target_add.py add "Vertex"` (grain auto-detected → all VRTX cliff drugs, deep-enrich within
  `deep_enrich_top`).
- Batch + review: `target_add.py stage "Farxiga"` × N → `target_add.py build --review` → eyeball → `promote <run_id>`.
- Inspect: `target_add.py list` (added/staged + the live snapshot). Run host-side with the live env (above).
- Honest by contract: a private company / a drug with no separately-disclosed revenue is admitted
  **GAP / unranked with a reason**, never fabricated; a failed gate keeps the snapshot a DRAFT (fix the cause,
  never hand-edit `run/**`). Deterministic checks: `python3 .ci/bin/selftest.py --quick`.
- Re-rank is SCOPED (`run.py rerank`, set by `target_add`): ranking is pure over the universe rows, so it
  re-runs fast; the whole-universe live re-acquire stage (`replace`/30) is skipped and `_replace_auth` seeds from
  the existing `replace.json` pin (`CI_RERANK=1`) so only the NEW target computes live. A defensive
  `CI_NET_TIMEOUT` (default 45s) means a dead socket GAPs instead of hanging the DAG. **Warm-pin caveat**: the
  re-rank is only fast when a prior full build already produced `replace.json` covering the universe — on a cold
  env run a full `run.py all` once first.

## Agentic enrichments (cowork) — via the runner
- One: `python3 .ci/bin/cowork.py <agent> '<context-json>' [schema]`
- Orchestrated, in dependency order: `python3 .ci/bin/acquire_run.py` (classify → epi/drug-revenue/
  biologics → buyer/kol → triggers), each pinned + gated + resumable.
- Per-enrichment backfills: `drugrev.py --all --workers 2` (SEC-safe), `epi.py --enrich-all --workers 6`.

## Decks
- `python3 .ci/bin/decks_to_db.py <target_id | --top N>` — generate → red-team → 008 gate → store.
- Adversarial verify: `Workflow .ci/workflows/verify_decks.js args=["<id>",…]`.

## Gaps
- Audit by field + classify fixable/structural: see `gaps-registry.md`; fill via the relevant enrichment.

## Materialize / verify
- `materialize.py` writes an append-only snapshot (`v1-live-431-*`) the API serves (`api.artifact_current`).
- Verify a fix in the **materialized API output** (`/targets`, `/deck`, `/risk`, …), not the edited
  function (a pinned/enrichment value won't move until its pin is regenerated — see `data-dictionary.md`).

## Behavior-preservation diff (during the cowork migration)
1. Baseline the affected materialized fields (`.dk/specs/009-ci-harness-pro/baseline/`).
2. Migrate the enrichment onto `cowork.run`.
3. Re-run + materialize; diff — same targets, same cited numbers, same labels. Any diff ⇒ revert.

## Recover a wedged DB (Docker Desktop VM read-only error)
`osascript -e 'quit app "Docker"'` → `open -a Docker` → wait ~90s → `docker compose up -d`. Data is in
the named volume; it survives. Re-check `GET /targets`.
