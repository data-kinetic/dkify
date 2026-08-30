# Decisions

> Durable architectural choices that shape the customer-intelligence harness — the WHY behind how
> it is built. Newest first. Only decisions a future operator or agent needs to know about.
> Ported from the source harness's ADR log (`.dk/memory/decisions.md`); pure-tooling/packaging
> decisions about the old standalone repo were dropped.

<!-- Next ID: D022 -->

## D021 — `ci.target`: one-instruction add-a-target workstream (2026-06-23)
**Context**: Adding a target should be a single skill call ("add a target and it does everything
e2e") at both drug and company grain, not a hand-edit of a seed list chained through run/acquire/
materialize by hand.
**Decision**: One skill **`ci.target`** (verbs `add|stage|build|promote|list`) composes existing
mechanics (discover, run, stages, validate, materialize, cowork) + existing cowork agents; the only
new agent is **`company-resolver`** (freeform → grain + SEC-validated identity / company set). E2e
chain: resolve+verify (live, cited-or-GAP) → idempotent append to the universe → full deterministic
re-rank (`network=none`; scores absolute, only ordinal rank shifts) → targeted enrichment of the new
molecule(s) (cowork, deep within `deep_enrich_top`) → materialize draft → adversarial verify on new
targets + global invariants → auto-promote to live (or `--review` draft → promote). Four named
workstreams: discovery / enrichment / deck / verify.
**Rationale**: Thin composition over a rewrite; admission stays cited-or-GAP (the bias/lying layer);
Max-plan cowork only (no metered API); append-only + idempotent keep re-runs convergent.
**Tags**: ci-target, add-target, workstreams, cwork, cited-or-gap, idempotent

## D017 — Mirror the house harness standard: declarative stages/gates/agents + a cowork runner (2026-06-15)
**Context**: The system's judgment lived in Python f-strings (dozens of scripts + six hand-rolled
`claude -p` enrichments crammed in `bin/`) instead of reviewable, agent-readable contracts.
**Decision**: Declarative `stages/NN.md` + `gates/gate-NN.md` + `agents/<name>.md` contracts + shared
`reference/*.md` rubrics; one hardened `cowork.py` runner that loads an agent's contract + rubrics and
unifies the six enrichments (drug-revenue/epi/buyer/kol/classify/deck). The `ci.*` skill surface
(run/acquire/deck/gaps/verify/materialize) + `ci-deck-reviewer` + `ci-data-verifier` critic agents.
**Consequences**: `bin/` thins toward deterministic mechanics; central SEC/concurrency policy. The
harness is operable by reading contracts, not 57 scripts. Behavior-preserving (the cowork migration
is the only behavior-touching step, guarded by a materialized-snapshot diff).
**Tags**: house-standard, cowork-runner, behavior-preserving, stages/gates/agents

## D-007 — Lifecycle decision intelligence (2026-06-12)
**Context**: The 12-stage drug lifecycle detects each drug's stage but the product only pitched
cliff-defense; need stage-appropriate capability targeting + a coverage view of where BL serves the
lifecycle and what to build next.
**Decision**: Make the lifecycle the spine — per-stage analysis on the drug page (canon, ATTRIBUTED),
a capability×12-stage matrix, a SCORED matching algorithm (fit = 0.5·stage + 0.35·situation +
0.15·avail), engagement-category situation detection (8 cited playbooks), a data-generated coverage
map + future-capability roadmap, company-consolidated decks, and the BL 10-dimension fit score.
**Consequences**: New stages capmatch/coverage/blfit + gates; expanded `capabilities.yaml` catalog with
status live|coming|roadmap so the coverage map is complete (roadmap capabilities flagged, never read
as live). Honors cited-or-GAP; reproducible.
**Tags**: lifecycle, capability-match, coverage, blfit

## D-006 — Commercial-intelligence depth + a data-lineage layer (2026-06-12)
**Context**: The drug dossiers were commercially shallow (single composition-patent LOE, single
revenue point, no erosion/concentration/triggers/lineage). A pharma commercial analyst needs cliff
economics, competitive dynamics, company profile, engagement triggers — every claim traced to a real
free source.
**Decision**: Add eight deterministic stages (effective-LOE stacking, revenue trajectory + erosion
projection, threat maturity, franchise profile, company financial profile, pipeline-to-replace,
capability-gap depth, engagement triggers) + a first-class data-lineage layer enforced by a
`check_lineage` gate. Tier-1 only from free citeable sources (Orange Book, FDA PIV list, openFDA/
Drugs@FDA, EPO, SEC EDGAR, CT.gov, RxClass, published erosion benchmarks); all paid depth surfaced as
a labelled GAP with the named unlock — never fabricated. Erosion is the only modelled value:
ESTIMATED, cited benchmark, disclosed assumption, reproducible — the gate forbids labelling it
CONFIRMED.
**Consequences**: Extends the contract from "two-cell rule" to "every displayed number has a lineage
record". UI is additive on the routed drug page.
**Tags**: commercial-depth, data-lineage, erosion, cited-or-GAP

## D016 — Market sizing is anchor + funnel (revises D005) (2026-06-12)
**Context**: The owner requires TAM/SAM/SOM per molecule; D005 was anchor-only (no funnel).
**Decision**: Keep revenue-at-risk as the anchor AND compute a cited funnel — TAM = addressable_
population × net_price; SAM = TAM × dx × tx × indication; SOM = the revenue anchor (the molecule's
obtained share). Inputs are CITED (epi population, 10-K revenue) or DISCLOSED-ESTIMATED (manifest
rates + TA price bracket), six-label provenance; missing population → TAM/SAM GAP (never fabricated);
SOM reconciles to SAM and flags the mismatch.
**Consequences**: Supersedes the D005 "no multiplied funnel" stance — the funnel is now built but
every modelled number is labelled ESTIMATED (not presented as fact), so the contract holds.
Comprehensive TAM/SAM coverage still needs a curated/paid epi source (the honest unlock).
**Tags**: market-sizing, TAM-SAM-SOM, ESTIMATED, supersedes-D005

## D015 — Buyer engagement intelligence from public statements, not psychometrics (2026-06-12)
**Context**: Profile the BUYERS (CEO/CCO/CMO/regional GMs) to tune the approach; and whether to
analyze a company archetype.
**Decision**: Profile executives ONLY from public, on-the-record statements (SEC proxy incentive
metrics = revealed priorities; 10-K MD&A + 8-K earnings quotes = communication style; proxy bios =
background) — every trait a cited substring or GAP. NO psychometric/Big-Five inference, NO social-
media scraping (low-validity, ethically fraught, un-citeable). Add a company archetype
(Innovator/Acquirer/Defender/Specialist/Diversified) from public signals (R&D-intensity, M&A, cliff
exposure, TA concentration) that tunes the pitch narrative + entry buyer-tier. Mappings live in
`capabilities.yaml`.
**Consequences**: Defensible, anti-hallucination-preserving, manifest-tunable. Binding constraint:
named-exec recall → company-level fallback + a recall lift (exec-officers table + 8-K 5.02).
**Tags**: buyer-intelligence, archetypes, public-statements, cited-or-GAP

## D014 — Manifest pattern extended to scoring domains + a source registry (2026-06-12)
**Context**: Follow-through on D013 — the two natural next manifest entries.
**Decision**: (1) The scoring domain SET is config-driven — `config.yaml scoring.domains` selects
which domains (over a `stages.DOMAINS` points-fn registry) are enabled + their max; ranking, per-
factor provenance, and `/weights` all iterate the enabled set, so enabling the epidemiology 5th
domain is a config flip (GAP-safe, 0 pts where uncited). (2) The acquisition path is a source
registry — `capabilities.yaml sources` declares each source + what it `provides`; discovery iterates
enrichers keyed by source id and skips any disabled source.
**Consequences**: Composites reproduce byte-identically with the 4 default domains. Adding a scoring
domain or a data source is a registry entry + a manifest line, never a rewrite of ranking()/
discover(). Supersedes the "left as obvious extension" note in D013.
**Tags**: manifest, scoring-domains, source-registry, config-driven

## D013 — Platform capabilities are a manifest, not code (2026-06-12)
**Context**: Support future expansions without code changes.
**Decision**: `capabilities.yaml` — a declarative platform manifest with three families: `services`
(the BL catalog, each with a `fit` rule + priority + buyer_tier + status), `modalities` (LOE/
exclusivity rules; biologic `exclusivity_years` now config), and `geo` (markets in scope). A tiny
rule engine evaluates each service's `fit` over a target's facts; the stages read the manifest;
`GET /capabilities` serves it. A `capabilities` gate + selftest validate it (fail-closed).
**Consequences**: Launching/adding a BL service, adding a drug modality (orphan 7y, NCE 5y), or
changing market scope is a YAML edit — verified live with no code change. service_fit output is
unchanged for the existing catalog (reproducible). Pattern generalizes to any future platform knob.
**Tags**: capabilities, manifest, services, modalities, geo

## D012 — Honest disposition of cred-blocked sources (2026-06-12)
**Context**: Driving the remaining open data-source items.
**Decision / disposition (no faked completion)**: EU/EPO is needs-human (EPO OPS OAuth = 401
"ClientId is Invalid" — the EPO registration must be reactivated); HubSpot egress needs the portal;
worldwide-revenue aggregation (US-vs-WW split, 20-F formats) was deliberately NOT guessed — a wrong
sum is worse than an honest GAP.
**Rationale**: The driveable-without-external-state work is exhausted; the rest is genuinely blocked
on creds/portal/legal. Honest GAP over a fabricated number.
**Tags**: honest-disposition, needs-human, EPO-key, cited-or-GAP

## D011 — Discovery is DRUG-FIRST (scan Orange Book), not a hardcoded company list (2026-06-12)
**Context**: No hardcoded results; the pipeline must run for ~200. Identify top-200 companies or
top-200 drugs?
**Decision**: DRUG-FIRST. Discovery scans the whole Orange Book for branded molecules whose Drug-
Substance (composition) patent expires in the cliff window, counts ANDA generic threats, and rolls
up to companies → the real universe (the most-imminent N). Companies surface from their at-risk
drugs, not a curated list. The read model is keyed by `target_id` (a company has many at-risk
molecules), not ticker.
**Rationale**: A patent-cliff tool's natural unit is a molecule at LOE; company-first would include
no-cliff companies and miss the signal. Revenue stays GAP for most → those rank on LOE-timing +
generic-threat, honestly.
**Tags**: discovery, drug-first, orange-book, target_id, no-hardcoding

## D010 — LOE discovery sources: SEC/FDA + EPO + USPTO (2026-06-11)
**Context**: A discovery workflow for the ~200 companies + their LOE drugs; which patent sources?
**Decision**: Discovery = seed/scan → openFDA/DrugBank portfolios → Orange/Purple Book + USPTO
(US LOE: PTA + Paragraph-IV litigation) → EPO OPS/SPC + 20-F cross-check (EU LOE: no Orange Book
equivalent) → SEC revenue → filter ±window. Added the hosts to `config.yaml read_allowlist`.
**Rationale**: EU LOE genuinely needs EPO/SPC; the EU half of the in-scope geography has no Orange
Book equivalent.
**Tags**: discovery, EPO, USPTO, orange-book, SPC, LOE

## D005 — Market sizing is anchor-first, not a multiplied funnel (2026-06-11)
**Context**: How to size markets when dx-rate × tx-rate × net-price aren't published.
**Decision**: Do NOT build TAM by multiplying the 6-factor patient funnel (compounds ±30% errors →
hallucination). **Anchor to real dollars**: for marketed/LOE molecules, market = reported molecule
revenue (SEC 10-K/20-F, `[CONFIRMED]`, substring-verified) — which is exactly the "revenue at risk
at LOE" the targeting needs. Market share = molecule rev ÷ cited class rev. The bottom-up funnel
runs only for pre-revenue molecules, calibrated against an analog drug's revenue, with bracketed
soft inputs and six-label provenance.
**Rationale**: Multiplying unpublished estimates is the core hallucination risk; reported revenue is
primary and is the number the LOE use case actually needs. (Later revised by D016 to add a labelled-
ESTIMATED funnel alongside the anchor.)
**Tags**: market-sizing, anti-hallucination, TAM, anchor-first

## D004 — v1 is a Dockerized app, not an HTML mock (2026-06-11) — SUPERSEDED by D004a
**Context**: The product must be a fully functioning app (db + backend + frontend), driveable from
Claude via the harness.
**Decision**: A stack of `db` (Postgres read model), `api` (FastAPI: data API + harness run-control),
`web` (Vite/React dashboard), and the `.ci` harness runner that materializes a pinned snapshot into
Postgres. FastAPI chosen to share Python with the harness.
**Rationale**: The real product needs a running, extensible, CRM-connectable app from the start, not
an HTML-first mock.
**Tags**: deployment, fastapi, react, postgres

## D004a — Drop the bespoke api+web; align to the skills + Metabase harness model (2026-06-24)
**Context**: Packaged as the `dkify` `ci` pack, the bespoke FastAPI + React stack (D004) diverged from
the sibling packs (`gtm`/`cf`/`kw`), which are operated by the agent through skills with **Metabase**
as the human dashboard. The web SPA's home views (call list / cliff map / companies) are already
reproduced as Metabase boards, and the bespoke read-API existed only to feed that SPA.
**Decision**: Remove `runtime/api`, `runtime/web`, `runtime/compose.yaml`, `serve.py`, and the orphaned
host helpers (`deckworker.py`, `askbl_bridge.py`) + the `ci.serve` command. The harness is **agent-driven
via the `ci.*` skills**; the human view is **Metabase** (`/ci.dashboard`); client decks are written to
`outputs/decks/<id>.html` (+ the live snapshot). Ask-BL is retired — the agent answers from the cited data.
**Rationale**: One consistent pack shape; far less surface to maintain; and it eliminates the api's
CORS/SSRF/stored-XSS attack surface entirely. No data is lost — decks are files + DB artifacts, dashboards
are Metabase. Only the bespoke per-drug HTML page is gone (its data remains agent-readable + chartable).
**Tags**: deployment, skills, metabase, agentic-harness, supersedes-D004

## D002 — Harness architecture: deterministic core + net-new acquisition/[WCIT]/judgment seams (2026-06-11)
**Context**: Architecture-class core (new runtime + schema + a security-boundary inversion).
**Decision**: A deterministic gated-DAG core + net-new subsystems: an acquisition fetch-cache-hash
layer, a `[WCIT]` web-citation substrate, judgment stages (cowork agents), a two-store materialize
seam (artifacts → Postgres read model), and an **enforced per-stage network grant**. **Reproducibility
redefined** as reproducible-given-a-pinned-`[WCIT]`-snapshot (the ranking re-derives from the
committed ledger; a refresh = an explicit diffed version). Assemble the universe from public sources.
**Rationale**: End-to-end reproducibility is false on drifting web inputs; pinning the snapshot makes
it true. The differentiated half (acquisition / `[WCIT]` / CRM) is net-new and must be first-class.
**Tags**: architecture, reproducibility, network-grant, two-store-materialize, [WCIT]
