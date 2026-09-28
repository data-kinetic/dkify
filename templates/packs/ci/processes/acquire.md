# Process — `/ci-acquire` (live external acquisition)

Fetch facts from the real external sources and pin them for the pipeline. `ci acquire` is the raw
data-acquisition verb — SEC EDGAR, FDA Orange Book, openFDA Drugs@FDA, PubMed — all routed through the
deny-by-default `net.py` (content-hashed cache → `[WCIT]` reproducible). It is **LIVE only when
`CI_LIVE_ACQUIRE=1` AND a UA (`SEC_USER_AGENT`/`CI_USER_AGENT`) is set**; otherwise it is a no-op and the
pipeline uses the cited fixtures, so a run is always safe. Read `.dk/packs/ci/memory/principles.md` +
`.dk/packs/ci/templates/citation-grammar.md` first.

The agentic enrichment pins (`drug-revenue`, `epi`, `buyers`, `successors`, …) are produced by the DAG /
cowork stages and consume what `acquire` fetches — they are NOT subcommands of this verb.

## Subcommands
- `discover <TICKER>` (default) — portfolio → US LOE (Orange Book + USPTO) → EU LOE (EPO/SPC) → revenue →
  filter, each fact a substring-verified `[WCIT]` line, snapshot-pinned.
- `edgar <TICKER>` — the company's latest 10-K/20-F (per-drug revenue + LOE risk factors) via SEC EDGAR.
- `portfolio <TICKER>` — the US drug portfolio for a sponsor via openFDA Drugs@FDA.
- `orangebook` — the FDA Orange Book monthly bulk (US small-molecule patent + exclusivity dates).

## Prerequisites
- **Off by default.** Without `CI_LIVE_ACQUIRE=1` the verb prints fixture-mode status and exits 0 — no
  network, no secrets. The deterministic DAG + selftest never need this verb.
- To go live: `CI_LIVE_ACQUIRE=1` AND a declared UA (`SEC_USER_AGENT` or `CI_USER_AGENT` — SEC EDGAR
  rejects unidentified clients), plus the source keys you use (`OPENFDA_API_KEY`, `NCBI_API_KEY`,
  `USPTO_API_KEY`, `EPO_CONSUMER_KEY`/`SECRET`). Inject via your secrets manager; never hard-code.
- Network egress (acquisition is `read-allowlist`, not `none`).

## Steps
1. `python -m ci acquire [discover|edgar|portfolio|orangebook] <TICKER>`.
2. In fixture mode it reports which keys are present and stops. Live, it fetches the named source and pins
   each fact as a `[WCIT]` line.
3. Re-run the consuming stages + `/ci-materialize`; verify the new values in the materialized output. A
   pin changes nothing the dashboard serves until then.

Report: source · ticker · what was fetched, and any GAP (a source that returned nothing + why).

## Config keys
- `config.yaml: read_allowlist` — the allow-listed hosts for acquisition egress (deny-by-default).
- `CI_COWORK_CONCURRENCY` (default 2) — the single SEC-safe external fan-out cap.

## Failure handling
- **Fixture mode is the safe default.** A run without `CI_LIVE_ACQUIRE=1` does nothing external — confirm
  you actually wanted live before chasing an "empty" acquisition.
- **GAP is a valid outcome.** A source that returns nothing (non-US epi, EU LOE behind a paid key) GAPs by
  design; the unlock is the named key/source, not "run it again".
- **Never widen concurrency per-script.** SEC/EDGAR rate-limits bursts; the cap is central. Tune via
  `CI_COWORK_CONCURRENCY`, not by adding threads.
- **A UA is mandatory live.** SEC rejects unidentified clients — set `SEC_USER_AGENT`/`CI_USER_AGENT` or
  every fetch 403s.
