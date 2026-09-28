# Process — `/gtm-targets` (target universe)

*Optional.* Pull a named **target universe** (key accounts + expansion units) from an intelligence
backend and turn it into the key-account / expansion grounding for the key-account (FDE) motion. If
`sources.customer_intelligence.enabled` is false, skip this — the forecast falls back to
`config.yaml: forecast.motions.fde` and still runs.

## Source precedence (the connector tries these in order)
1. **HTTP API** — `sources.customer_intelligence.api.base_url`: `GET /companies`, `GET /targets`,
   `GET /buyers`. Read-only.
2. **Local artifacts** — `{repo}/{artifacts_dir}/{companies,targets,buyers}.json` (materialized on disk).

The `Source:` line in the report records which answered, so provenance is always honest.

## Steps
1. (Optional) bring up your intelligence backend's API so the connector can reach `/companies` etc.
2. `python -m gtm ci` — pulls, normalizes, writes:
   - `data/ci-universe-<date>.json` (gitignored cache)
   - `outputs/gtm/targets/target-universe-<date>.md` (named accounts + units + coverage)
3. Eyeball the report: accounts ranked by `exposure`, each with expansion-unit count, tier, archetype.
4. Run `/gtm-forecast` to fold the universe into the key-account motion.
5. Log the pull (date, source, account/unit counts) in `memory/sources.md`.

## Mapping into the model
- universe **company** → **key account** (FDE motion); `at_risk_molecules` → expansion surface.
- universe **target** → a **unit** you sell lifecycle use-cases against.
- `best_tier` A/B/C → prioritization; A/B are "addressable" (config `viable_tiers`).
- By default accounts are priced **Tier-1** (private deployment); override per-archetype via
  `sources.customer_intelligence.tier_by_archetype` if a future universe carries Tier-2 accounts.

## Guardrails
- Read-only. Never POST/mutate the backend.
- The universe snapshot stays in `data/` (gitignored); only the `outputs/` report is committed.
