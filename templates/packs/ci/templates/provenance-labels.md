# Reference — Provenance labels (the badge on every displayed number)

Each cited/modelled value carries exactly one label; the dashboard colors it (App.tsx `PROVCOL`).

| Label | Meaning | When an agent uses it |
|-------|---------|------------------------|
| `CONFIRMED` | Substring-verified against a primary source (a filing, Orange/Purple Book). | The quote literally contains the figure. |
| `CONSENSUS` | Cited to a named authoritative public source that states it (CDC, SEER/NCI, ACS, NIH, a named study). | Epidemiology/prevalence that isn't in the filing but is established public fact. |
| `ATTRIBUTED` | Stated by the company/source but not independently substring-verified (e.g. an analysis read-out). | Management commentary, a derived stage label. |
| `ESTIMATED` | A modelled value over cited inputs, assumption disclosed. | The erosion curve, a benchmark projection. NEVER use for a raw fact. |
| `GAP` | Not in the snapshot; not grounded. The field names the unlock. | The honest absence — never a fabricated stand-in. |

Rules:
- Prefer the strongest label the evidence supports; do not inflate (`CONSENSUS` is not `CONFIRMED`).
- `GAP` is a first-class outcome — emit it whenever a cited value is unavailable.
- The deck/client surface never shows the raw label tokens (see `kill-list.md`); they are internal
  provenance, surfaced as a colored badge on the dashboard, not as words in client copy.
