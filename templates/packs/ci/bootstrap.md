# .dk/packs/ci — bootstrap

Read once before running any `ci.*` command.

## What this is

A pharma patent-cliff **customer-intelligence** harness. It builds a cited **World Model** of at-risk
drugs — dated **LOE cliffs**, modeled revenue **erosion**, **named buyers** (CEO/CCO/CMO/regional
GMs), **competitive threats** (generic/biosimilar filer maturity), and archetype-specific
**BehaviorLabs / DataKinetic defense plays**. It is **agent-driven** — operated through the `ci.*`
skills — and surfaces its World Model as **Metabase boards** (cliff map / call list / company rollups)
and per-drug **client decks** (`outputs/decks/<id>.html`), persisted to the shared **Postgres** snapshot.

The core contract is **cited-or-GAP**: every figure is either substring-verified against a named
public source (SEC / FDA / ClinicalTrials.gov / PubMed) or explicitly marked `GAP`. There is no
third option — **zero fabrication**. (Modelled values like the erosion curve are the one exception,
labelled `ESTIMATED` with the benchmark cited and the assumption disclosed.)

## Layout

```
.dk/packs/ci/
├── config.yaml         # CANONICAL per-dataset edit point: discovery window, the stage DAG, the read_allowlist, scoring domains
├── capabilities.yaml   # DATA-not-code manifest: BL service catalog, drug modalities, market funnel, source registry, geo scope
├── memory/             # principles (the cited-or-GAP contract), decisions (D0xx), sources, lessons
├── processes/          # one .md per command
├── templates/          # the rubrics the harness + commands consume (citation grammar, deck contract, archetype rubric, …)
├── runtime/ci/         # PYTHON harness — the gated deterministic DAG + cowork agents (imports the shared dk_runtime base)
├── outputs/decks/      # generated client decks (<id>.html) — the shareable deliverable
└── data/run/           # gated DAG state, catalog, analysis ledgers, enrichment pins — GITIGNORED
```

Copy `config.example.yaml` → `config.yaml` and `capabilities.example.yaml` → `capabilities.yaml`
before your first run. Fill secrets via `cp .env.example .env.local` (the repo-root template lists this
pack's required vars); `.env.local` is gitignored and read by the runtime + `dkify check`.

## Services are machine-global

Postgres and Metabase are **not** per-harness — they are shared services managed by `dkify`:

```
dkify services up metabase            # bring up the shared Postgres + Metabase
dkify services provision <project> ci   # provision a `ci` database + role for this project
```

The runtime resolves the DB connection from env (`CI_DB_*`) → `DK_PG_*` →
`~/.dk/services/services.yaml`, and falls back to a local SQLite file (`.dk/packs/ci/data/ci.db`) if
Postgres is unreachable. There is no per-pack docker-compose for the DB.

## First run

1. `/ci-setup` — install the runtime into the shared `.dk/.venv` + provision the `ci` DB + apply the
   schema; check the `claude` CLI + API keys.
2. `/ci-run` — run the gated deterministic DAG over the vendored fixtures
   (catalog → model → loe → market → competitors → ranking → …), resumable from `data/run/state.json`.
3. `/ci-materialize` — materialize the analysis artifacts into the shared Postgres read model as an
   append-only snapshot (fixture/draft runs never clobber the live snapshot).
4. `/ci-deck` — synthesize per-drug client decks (WOW-led → red-team → gate) → `outputs/decks/<id>.html`
   (add `--pptx` for an editable PowerPoint) + the live snapshot.
5. `/ci-verify` — adversarial cited-or-GAP verification of the data + decks.
6. `/ci-dashboard` — provision the Metabase boards (cliff map, call list, company rollups) — the human view.

**Going live (beyond the fixtures — needs `CI_LIVE_ACQUIRE=1`/`CI_LIVE_UNIVERSE=1` + `SEC_USER_AGENT` + the `claude` CLI):**
- `/ci-discover` — assemble the live drug universe (SEC EDGAR + FDA Orange Book) — the prerequisite to a non-fixture run.
- `/ci-acquire` — the live raw DATA FETCH (SEC/FDA/openFDA pulls).
- `/ci-enrich` — the AGENTIC layer on top: classify → epi/drug-revenue/biologics → buyers/successor → kol, each cowork-driven + pinned (resumable; `--force` to re-run). Then re-`/ci-materialize`.
- `/ci-target add "<drug|company>"` — add one drug/company end-to-end to a new live snapshot.
- `/ci-export <ticker>` — cited structured JSON for client hand-off / audit. `/ci-sync` — push the World Model to HubSpot CRM (dry-run unless `--commit`).

> Agentic stages (`acquire`, `deck`) shell the `claude` CLI for Max-plan work and must run with it on
> PATH (a Max subscription), falling back to `ANTHROPIC_API_KEY`. Any harness that shells `claude`
> strips `ANTHROPIC_API_KEY`/`ANTHROPIC_AUTH_TOKEN`/`ANTHROPIC_BASE_URL` so Max-plan is used
> regardless of ambient secrets — see `memory/lessons.md`. Every call goes through
> `cowork.claude_p`, which loads none of your personal Claude config (no user settings, plugins,
> hooks, MCP servers, `CLAUDE.md` or auto-memory, and no tools) and needs Claude Code 2.1.221 or newer.

## The bar

Read [`memory/principles.md`](./memory/principles.md): **cited-or-GAP** (every displayed number is
substring-verified against a named public source or marked `GAP` — a wrong number is worse than an
honest GAP); **reproducible** on a pinned snapshot (the ranking re-derives from the committed
`[WCIT]`/`[CIT]` cells, never a live re-fetch; a re-rank seeds unchanged facts from the pin);
**append-only snapshots** (fixture/draft runs never clobber live; exactly one snapshot is live); and
**capabilities are data, not code** (the BL catalog, modalities, scoring domains, and source registry
are YAML edits in `capabilities.yaml`, never a rewrite).
