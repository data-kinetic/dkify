# Reference — Data dictionary (field → producing stage → provenance → LAYER → where to fix)

The **layer** column is load-bearing: a value fix only propagates on a normal run if applied at the
layer that produces the field (see `.dk/memory` D-notes / `ci-pinned-vs-analysis-layer`). Three layers:
- **pinned** — frozen in `run/discovered/universe.pipeline.json` at discovery; reused as-is on a normal
  `run.py all`. Fix at the analysis layer OR regenerate the pin.
- **analysis** — recomputed every run by a stage reading the universe/artifacts. Fix the stage.
- **enrichment-pin** — a pinned `run/enrichment/*.json` artifact read verbatim by a stage. Fix the
  generator AND regenerate the pin, OR inject at the consuming stage.

| Dashboard field | Producing stage | Provenance | Layer | Fix here |
|-----------------|-----------------|-----------|-------|----------|
| `market_usd_m` (revenue) | `ranking` ← `filing.extraction` (drugrev) | CONFIRMED / GAP | pinned (universe) | `drugrev` writes the universe; re-run `ranking` |
| `revenue_trajectory` (multi-year) | `revtrend` ← `enrichment/drug_revenue.json` | CONFIRMED / GAP | enrichment-pin | regenerate `drug_revenue.json` |
| `erosion` (curve/anchor) | `erosion` ← revenue anchor + filer count | ESTIMATED / GAP | analysis | `erosion.py`; needs anchor + cited filer count |
| `epi` (addressable pop) | `ranking` ← `_inject_epi` ← `enrichment/epi_named.json` | CONSENSUS / GAP | enrichment-pin (analysis-injected) | `epi.enrich_epi` → `epi_named.json`; injected in `load_universe` |
| `effective_loe` (+ basis) | `exclusivity` ← Orange/Purple Book + settlement | CONFIRMED / GAP | analysis (over pinned universe) | `exclusivity.py`; pediatric/method-of-use need the OB exclusivity.txt unlock |
| `eu_effective_loe` / `eu_first_biosimilar` | `biologics` ← EMA medicines + Purple Book | CONFIRMED / GAP | pinned (discovery-baked) | `biologics.py` enrich; legitimately null pre-EU-biosimilar |
| `biosimilars_on_market` | `biologics` ← Purple Book | CONFIRMED / GAP | pinned | `biologics.py` |
| `biosimilars_in_development` | (not yet sourced) | GAP | — | CT.gov biosimilar-trial search per INN (unbuilt) |
| `archetype` (+ signals) | `ranking` ← `archetype.assign` over full-portfolio facts | ATTRIBUTED | analysis | `stages.company_archetypes` / `capabilities.yaml` rules; read `target.archetype` NOT pitch.archetype |
| `competitors` / `successor` | discovery (CT.gov) + `stages.competitors` filter | ATTRIBUTED / GAP | pinned + analysis | `stages.competitors()`; a "successor" must be NEWER than the index drug |
| `buyers` | `buyers` ← `enrichment/buyers_named.json` (`buyer.clean_buyers`) | ATTRIBUTED / GAP | enrichment-pin | `buyer.clean_buyers` at stage time; record repairs there |
| `people` (KOLs) | `people_by_ticker` ← `people.json` + OpenAlex (`kol.py`) | ATTRIBUTED / GAP | enrichment-pin + analysis | `stages.people_by_ticker` (affiliation filter); kol = OpenAlex API |
| `earnings` (quotes/guidance) | `transcripts` (cowork) → `earnings.json` | ATTRIBUTED / GAP | enrichment-pin | `transcripts.py`; guidance often GAP |
| `risk` / `swot` | `risk` / `swot` stages | ATTRIBUTED | analysis | the respective stage; a bad SWOT datum (e.g. wrong "successor") is fixed at the consuming lens |
| client `deck` (HTML/PPTX) | `decks_to_db` ← `agentic_deck` → render → 008 gate | (sanitized) | materialized artifact | regenerate via `decks_to_db`; never hand-edit |

Rule of thumb: **verify a fix in the materialized API output, not the edited function** — a pinned/
enrichment value won't move until its pin is regenerated or it's injected at the analysis layer.
