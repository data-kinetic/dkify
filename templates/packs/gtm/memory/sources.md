# Sources

> Provenance for the growth model. Written/updated by the `gtm.*` commands. Every modeled figure should
> point back to one of these. Fill in the right column as you pull each source.

| Source | Via | What it provides |
|---|---|---|
| CRM | the CRM's CLI or `claude_ai_HubSpot` MCP (read-only) | pipeline, deals (stage/amount/close date), win rate, motion split |
| Bank actuals | a spend/burn store (e.g. `.dk/packs/cf/data/store.db`) | spend/burn for CAC + burn; cash for runway |
| Pricing model | `config.yaml: pricing` | use-case ARR by tier, infra cost, margins |
| Scenarios | `config.yaml: scenarios.list[*].drivers` | the growth levers each scenario funds |
| Cap-table / forecast / valuation | your cap-table engine | runway, ARR×multiple valuation, reconcile |
| Target universe (optional) | the intelligence backend (`/companies` `/targets` `/buyers`, or artifact JSON) | named key accounts + expansion units → key-account motion grounding |
| Traction / use of funds | your deck / Key Outcomes doc | clients, billed-to-date, hires, geo, partner plan |
| TAM / market | your market-research sources | TAM, CAGR, catalyst, positioning |

## Pull log

<!-- One line per pull: date · source · what was pulled (counts) · snapshot path. -->
