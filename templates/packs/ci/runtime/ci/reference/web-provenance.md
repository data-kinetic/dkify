# Reference — Web provenance (`[WCIT]` discipline)

A web-sourced fact is only shippable as a `[WCIT]` cell when it carries, and survives, the following:

- `url` — the exact page the figure came from (the canonical/authoritative source, not a blog re-quote).
- `retrieved_at` — when it was fetched (epi/web facts stale; recency informs the confidence band).
- `quote` — the verbatim source sentence containing the figure, verified against a **content-hashed
  cached payload** (`netcache`) so the claim is reproducible even if the page later changes.
- `source` — a human-readable name (e.g. "CDC, Heart Disease — Atrial Fibrillation").

Rules:
- Prefer a primary authority (CDC, SEER/NCI, ACS, NIH, EMA, a national registry, a named peer-reviewed
  study) over secondary aggregators.
- The figure must appear in the `quote`; a paraphrase is not a citation.
- A web fact that can't be cached/quoted is a `GAP`, not a soft claim.
- Label: web epidemiology/established public fact → `CONSENSUS`; a company's own web statement →
  `ATTRIBUTED`. See `provenance-labels.md`.
- Be polite to free APIs (OpenAlex `mailto`, SEC `User-Agent`, EMA) and stay under the central
  concurrency cap (`cowork.run_many` / `bin/cowork.py` `_SEM`) — bursts get rate-limited.
