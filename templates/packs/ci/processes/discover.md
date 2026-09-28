# Process — `/ci-discover` (live universe assembly)

Assemble / refresh the live at-risk drug universe — the prerequisite to a live (non-fixture) run. Read
`.dk/packs/ci/memory/principles.md` first.

## What it assembles
Real fetches, no fixtures:
- **SEC EDGAR** — CIK + the latest 10-K / 20-F filing → per-drug revenue, each a substring-verified `[WCIT]`
  quote from the live filing.
- **FDA Orange Book** — the composition-of-matter (Drug-Substance) patent → a realistic US LOE date.

`--all` builds the whole universe; `<ticker>` adds one company.

## The live-only gate
**Off by default.** It is live ONLY when `CI_LIVE_ACQUIRE=1` AND `SEC_USER_AGENT` is set (SEC EDGAR rejects
unidentified clients). Without them it prints setup guidance and **no-ops** — the pipeline then runs on the
vendored cited fixtures, so a default run is always safe (no network, no secrets).

## Cited-or-GAP
Revenue is a substring-verified quote from the live filing; a molecule with no verifiable revenue is GAP
and is **NOT ranked** (we never rank an ungrounded number). A GAP is a valid outcome.

## Steps
1. `python -m ci discover [--all | <ticker>]` — assembles the universe from SEC EDGAR + FDA Orange Book,
   each fact a `[WCIT]` line, written to the discovered universe.
2. With the env unset it prints setup guidance and exits 0 — the pipeline uses the cited fixtures.
3. Report # companies / molecules discovered (or the no-op guidance).

## Prerequisites
- Live: `CI_LIVE_ACQUIRE=1` + `SEC_USER_AGENT` (a declared UA), plus network egress (deny-by-default,
  allow-listed to the SEC / FDA hosts). Inject secrets via your secrets manager; never hard-code.

## Config keys
- `config.yaml: discovery` — the cliff window + universe cap.
- `config.yaml: read_allowlist` — the allow-listed acquisition hosts.

## Failure handling
- **Live-only — the default no-ops.** Confirm you set `CI_LIVE_ACQUIRE=1` + `SEC_USER_AGENT` before
  chasing an "empty" discovery; otherwise the fixtures drive the run.
- **GAP is valid** — a molecule with no verifiable revenue is unranked, not fabricated.
- **A UA is mandatory live** — SEC 403s unidentified clients; set `SEC_USER_AGENT`.
- After assembly, `/ci-run` builds the cited World Model → `/ci-materialize` publishes it.
