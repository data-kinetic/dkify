# Reference — Gaps registry (fixable-from-public-source vs structural, per field)

The honest standing audit of what the dashboard shows as `GAP`, and whether it can be filled. Audited
2026-06-15 over the 431-target universe. "Fixable" = a free authoritative source exists; "structural" =
no extractable public source at scale.

| Field | Missing (of 431) | Class | How it's filled / why it's GAP |
|-------|-------------------|-------|-------------------------------|
| `epi` (addressable pop) | 430 → being filled | **Fixable** | `epi-researcher` cowork → cited CDC/SEER/ACS/NIH prevalence (`enrichment/epi_named.json`, injected at analysis layer). Validated: Keytruda 193K NSCLC, Eliquis 12.1M AFib, Kalydeco 40K CF. |
| `market_usd_m` (revenue) | 312 | **Mostly structural** | Big products ARE broken out in 10-Ks (already extracted); the 312 are the long tail — small/old/discontinued products lumped into "Other" (e.g. Corlanor, Neupogen, discontinued Viekira combos) + foreign 20-F under-disclosure (Roche/AZN/GSK) + private cos (Boehringer). The full-table window catches table-present-but-missed ones; the rest are honest GAP. |
| `revenue_trajectory` (multi-year) | ~312 | **Partly fixable** | Needs a ≥2-year series in `drug_revenue.json`; the single-year `market_usd_m` does not satisfy the multi-year chart. |
| `erosion` (curve) | 338 | **Derived** | Follows from a revenue anchor + a cited filer count; a pre-cliff biologic with no filed biosimilar legitimately has no curve yet (model the modality benchmark instead). |
| `biosimilars_in_development` | 87 biologics | **Built (high-precision)** | `biosim_dev.py` → CT.gov per INN, distinct non-originator biosimilar-developer programs. Fills the big active pipelines confidently (Keytruda 10, Opdivo 4, Tecentriq 3); early/regional pipelines stay GAP because the CT.gov signal is too noisy (comparator-biosimilars create false positives) to count without fabrication — high precision over recall. Injected at the analysis layer (`stages._inject_biosim`). |
| `reimbursement` / market-access (HTA) | **259/431 filled (UK+DE+FR)** | **BUILT + FILLED (free, deterministic, 3 markets)** | `hta_ingest.py` ingests the FREE, drug-indexed HTA bulk datasets (`reference/hta-sources.md`): **NICE (UK)** bulk Excel (molecule-keyed) · **G-BA (DE)** AMNOG bulk XML (POST-accept→S3; reverse-matched on AWG/QGA text + ZN_TEXT verdict) · **HAS (FR)** data.gouv.fr SMR/ASMR CSVs (cp1252, `$`-quoted; matched on Dénomination). 259 targets LIVE — e.g. Keytruda = NICE UK + G-BA DE + HAS FR. The cowork `reimbursement-researcher` correctly GAPs (won't fabricate) — so FILL is deterministic bulk-ingest, NO paid source, NO key. Next markets: PBAC (AU) / ICER (US) are pdf-heavier (scrape). |
| `epi` non-US (EU/JP/Israel) | all | **Agent built; fill needs retrieval** | `epi-researcher` is market-aware (ECIS/Eurostat/IARC, JP registry/MHLW, CBS), but the cowork run **GAPs** non-US epi (tested: EU NSCLC → GAP) — the model fills US epidemiology confidently from general knowledge but won't assert EU/JP/Israel-specific numbers it can't cite. **Same unlock as reimbursement: web-retrieval-enabled cowork or paid epi data.** |

> **Convergent finding (the world-model boundary):** cowork enrichment fills **US general-knowledge** gaps
> (US epi: 365/431 ✓) but honestly **GAPs on non-US epi + HTA reimbursement** — the anti-hallucination
> contract refusing to fabricate specifics. The multi-market "world model + payers" capability is **built**
> (agents/contracts/runner); **filling it needs live web-retrieval cowork or paid data**, not more agents.
| `eu_effective_loe` / `eu_first_biosimilar` | many biologics | **Often legitimately null** | Null is CORRECT when no EU biosimilar exists yet (e.g. Keytruda, LOE ~2028). EMA medicines feed fills the real ones (e.g. Humira EU-2017, Prolia EU-2024). |
| LOE `basis` pediatric / method-of-use | **53 filled** | **BUILT (free, deterministic)** | `ob_exclusivity.py` downloads the free FDA Orange Book EOBZIP (browser-UA), parses exclusivity.txt+products.txt, matches by ingredient → cited pediatric/method-of-use/ODE dates; consumed in `exclusivity.py` to fill the GAP basis entries (e.g. Eliquis pediatric Oct-2028). 135 targets carry the full exclusivity pin; the headline cliff is unchanged (these are shown protections, not the generic-entry driver). |
| `guidance` (earnings) | many | **Partly fixable** | From the 10-K/earnings call via `transcripts`; companies often don't give per-product guidance → GAP. |

Principle: prefer a cited fill; emit an honest GAP with the named unlock otherwise; never fabricate a
stand-in (the dashboard's GAP badge is a feature, not a failure).
