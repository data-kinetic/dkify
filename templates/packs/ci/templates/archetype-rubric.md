# Reference — Archetype rubric (assignment + per-archetype deck adaptation)

Each target is assigned ONE strategic archetype from cited, full-portfolio facts; it tunes the deck's
emphasis and the buyer tier. Assignment is `archetype.assign` over `capabilities.yaml` ordered rules;
the deck reads the **materialised `target.archetype`** (never the stale `pitch.archetype`).

## Assignment facts (cited, full-portfolio)
`rd_intensity` (R&D ÷ revenue, 10-K) · `ma_events` (M&A 8-Ks) · `cliff_exposure` (# at-risk molecules) ·
`ta_concentration` (top-TA share of the portfolio) · `portfolio_breadth` (marketed molecules) ·
`distinct_tas` · `pipeline_depth`. Missing structural facts → `assign` raises (fail-loud, no silent default).

## Ordered rules (order is load-bearing)
1. **Single-Asset Biotech** — `portfolio_breadth ≤ 1`. The asset IS the company.
2. **Defender** — `cliff_exposure ≥ 3` and `distinct_tas ≥ 2` (before Innovator).
3. **Diversified Major** — `distinct_tas ≥ 4` (refine: also enough at-risk cliffs to have a portfolio).
4. **Innovator** — `rd_intensity ≥ 0.20`.
5. **Specialist** — `ta_concentration ≥ 0.70` and `portfolio_breadth ≥ 2` (depth in one arena, never a single asset).
6. **Acquirer** — `ma_events ≥ 1` (per-deal/BD posture).
7. catch-all → Diversified Major.

## Per-archetype deck adaptation (lead order · WOW preference · must / must-not)
| Archetype | Lead | WOW prefer | Must | Must not |
|-----------|------|------------|------|----------|
| Defender | economics → decision | two_dates, cross_signal, comparable_cliff | cliff as a SLOPE; $ per retained point (HONEST 1%-of-base economics); if biosimilars already on market, frame as defending the REMAINING base | "cliff is coming" / "before the first generic ships" for a past-LOE asset; a faux synthetic-panel number |
| Innovator | two-dates → decision | two_dates, cross_signal, comparable_cliff | migrate-the-franchise-faster-than-biosimilars; war-game the successor vs the dated entry | 10-K read-back; bare LOE date; `Para IV` for a biologic |
| Acquirer | competitive → decision | comparable_cliff, two_dates, cross_signal | defensibility diligence on THEIR asset, then BD targets | defend-OUR-franchise framing; guaranteed ROI |
| Specialist | decision → economics | cross_signal, two_dates, comparable_cliff | the company IS the asset; depth in one arena; filer-count capture window | portfolio framing; "plateaued" if still ramping |
| Single-Asset Biotech | decision → economics | cross_signal, two_dates, comparable_cliff | one molecule carries the firm; the capture window | a fallback asset that doesn't exist |
| Diversified Major | economics → decision | cross_signal, two_dates, comparable_cliff | position the asset in the portfolio cliff sequence (use `portfolio_context`) by payback | a payback ranking without the numbers to show it; exposing the internal label |

Rules: the archetype NAME is internal — never printed in client copy (see `kill-list.md`). A "successor"
must be NEWER than the index drug (a predecessor mislabelled as successor is a data error to call out,
not to present). For an already-eroding asset, honesty over urgency. See `deck-contract.md`.
