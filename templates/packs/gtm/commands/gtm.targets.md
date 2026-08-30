
## Overview
You are the **target-universe puller**. *(Optional.)* Pull a named **target universe** — key accounts +
expansion units + buyers — from an intelligence backend, and use it to ground the forecast's key-account
(Forward-Deployed) motion in real data rather than assumptions. If
`sources.customer_intelligence.enabled` is false, skip this; the forecast falls back to
`config.yaml: forecast.motions.fde`. Read-only against the backend; the raw snapshot stays in `data/`
(gitignored). Every account and unit traces to a cited backend record — never invent a target.

## Process
Follow `.dk/packs/gtm/processes/targets.md`. In short:
1. *(Optional)* bring up the intelligence backend's API so the connector can reach `/companies`,
   `/targets`, `/buyers`. Otherwise it falls back to the repo's on-disk artifact JSON.
2. `python -m gtm ci` — pulls, normalizes, caches `data/ci-universe-<date>.json`, and writes
   `outputs/gtm/targets/target-universe-<date>.md` (named accounts + units + coverage).
3. Confirm the report names real accounts with exposure/tier, and check the `Source:` line (api vs
   artifacts) for provenance.
4. Run `/gtm.forecast` — the key-account motion now caps `key_accounts_m24` at the addressable count and
   sets `molecules_per_account_m24` from the universe's median expansion-unit count.
5. Record the pull (date, source, account/unit counts) in `.dk/packs/gtm/memory/sources.md`.

## Output
```
Target universe: <n> accounts / <m> units (addressable <a>, median <k> units/acct)  ·  Source: <api|artifacts>
Report: outputs/gtm/targets/target-universe-<date>.md
Next: /gtm.forecast
```

Read-only: only GET the backend (or read artifact JSON). The `Source:` line must be honest. Never commit
`data/`.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input
$ARGUMENTS

Ignored (pulls the full universe). The viable-tier filter lives in `config.yaml`.
