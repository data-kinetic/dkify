# Reference — Markets & services audit (does the data back the "world model" pitch?)

BehaviorLabs is advertised as a **world model for pharma** — "regulators, payers, competitors, clinicians,
patients, market dynamics" (BL_MANIFEST). This audits whether the `.ci` DATA actually knows that, by
market and by dimension, so the deck never claims more than the data supports.

## 1. Geography — the system is US-deep, EU/JP partial, elsewhere thin

| Dimension | US | EU | Japan | Israel / other |
|-----------|----|----|-------|----------------|
| Revenue | ✅ 10-K worldwide **single global number** (not split by market) | ⚠ inside the global number; 20-F geo segments not parsed | ⚠ `jpdrugrev`/EDINET scaffolded | ❌ |
| LOE / cliff | ✅ Orange Book + disclosed settlement | ⚠ `epo`/SPC scaffolded but **EPO key invalid** → mostly GAP | ❌ (re-exam/patent not modeled) | ❌ |
| Biosimilar | ✅ Purple Book | ✅ `ema` medicines feed (e.g. Humira EU-2017) | ❌ | ❌ |
| Epi (addressable pop) | ✅ `epi-researcher` → CDC/SEER/ACS/NIH | ❌ **US-only today** (needs ECIS/Eurostat/IARC) | ❌ (needs JP cancer registry / MHLW) | ❌ (needs CBS/registries) |
| Reimbursement / access | ⚠ CMS public-payer **revenue proxy only** (not a formulary model) | ❌ (NICE / G-BA / HAS / ICER HTA decisions not modeled) | ❌ (Chuikyo / MHLW pricing not modeled) | ❌ |

**Finding:** "worldwide revenue" is one global figure — the dashboard does NOT split US vs EU vs Japan.
Epi + reimbursement are effectively US-only. EU is partial (biosimilar real; LOE blocked on the EPO key).

## 2. Reimbursement / market access — claimed, not built

`capabilities.yaml` lists `payer-access-modeling` (Payer & Formulary Simulation) + `gtn-pricing-ira`
(Pricing, GtN & IRA) as **"coming"**, and `patient-access-hub` + `heor-rwe-label` as **"roadmap"**. The
only reimbursement DATA is `cmsspend` (US CMS spend as a revenue proxy). So the deck's "payers" claim is
aspirational — honest as a *capability we will build*, NOT as data we currently hold per market.

## 3. HCP engagement — identity, not behavior

The harness knows WHO (`kol` = OpenAlex bibliometrics/h-index; `buyer` = commercial decision-makers;
`leadership`). It does NOT model prescriber BEHAVIOR (prescribing patterns, channel/access response) —
that needs claims/Rx data (IQVIA/Symphony, paid) or a clearly-labelled synthetic. The deck's "synthetic
HCPs with real prescribing patterns" (Synthetics Layer) is a capability claim, not a data-backed fact.

## Rule for the deck (honesty)
The `reality` slide already names EU-timing + epidemiology as GAPs — keep that. Do NOT imply per-market
revenue, EU/JP reimbursement, or real prescriber behavior unless the data is present for THAT drug. A
"world model" claim is credible only where the cited data exists; elsewhere it is a roadmap capability.

## THE BOUNDARY (tested 2026-06-15) — cowork fills US general-knowledge, GAPs non-US specifics
US epi filled via cowork (365/431) because US epidemiology is in the model's confident general knowledge.
**EU epi GAP'd** and **reimbursement HTA GAP'd** in the same cowork runs — the model honestly refuses to
assert EU/JP-specific incidence or a specific NICE/G-BA decision it cannot verbatim-cite. So the
multi-market "world model + payers" is **agent-built but not fillable by memory-only cowork**; it needs
**live web-retrieval-enabled cowork OR paid data** (epi databases, an HTA database). This is the single
most important thing to unlock to make the cross-market pitch real — it's a data-retrieval capability, not
more agents. Until then, the deck must NOT imply per-market epi/reimbursement it doesn't hold (the reality
slide's honesty is the guard).

## What's finishable (same agentic-research + public-source pattern as US epi)
- **EU/JP/Israel epi** — agent is market-aware; FILL needs web-retrieval cowork or paid epi data (see boundary).
- **Reimbursement (HTA) signal** — `reimbursement-researcher` agent is BUILT, but the cowork run
  (without robust web retrieval) correctly GAPs rather than assert an HTA decision it can't verbatim-verify
  (an HTA decision is a specific record, unlike general-knowledge epi prevalence). Filling it at scale needs
  **web-retrieval-enabled cowork OR a paid HTA database** — the honest state of the "payers" claim.
- **Per-market revenue split** — parse the 20-F geographic segment note where disclosed.
- **Biosimilar pipeline** (CT.gov), **LOE pediatric/method-of-use** (Orange Book exclusivity.txt).
- **Needs external action:** the EPO key (reactivate) for EU LOE; paid Rx/claims for true HCP behavior.
