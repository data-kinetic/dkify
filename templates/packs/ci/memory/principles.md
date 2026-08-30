# ci — principles: the cited-or-GAP contract + the bar

> Canonical rules for the pharma patent-cliff customer-intelligence harness. Every `ci.*` command
> and every cowork agent reads this. The anti-hallucination contract is the heart — lead with it.

## The anti-hallucination contract (non-negotiable)

Every figure the harness emits is **cited-or-GAP**. There is no third option.

1. **Two cell types only.** Every number is either:
   - a **cited external fact** — `[CIT]` (a LOCAL source: a filing, an Orange/Purple Book row;
     substring-verified against the source text) or `[WCIT]` (a WEB source: `url` +
     `retrieved_at` + `quote`, verified against a content-hashed cached payload); or
   - a **formula over cited cells** — a metric with `query_ref == metric_id`, re-derived
     **byte-equal** at the gate from its cited inputs.
   Anything else is `UNCITED — DO NOT SHIP`.

2. **Substring verification.** A `CONFIRMED` claim's quote MUST be a literal substring of its
   source, and the figure MUST appear verbatim inside the quote. If you cannot quote it, you
   cannot claim it. Fabricated extractions fail the gate (proven in selftest).

3. **GAP, never guess.** If the source does not support a value, emit `GAP` — name the unlock,
   never a fabricated stand-in. **A wrong number is worse than an honest GAP.** A multiplied or
   assumed patient funnel is not a citation.

4. **One disease's number stays with that disease.** A population/figure must sit next to the
   entity it describes (the condition, the brand) — never a stray number lifted from elsewhere
   in the document.

5. **Modelled values are the only exception** and must be labelled `ESTIMATED`, with the
   benchmark cited and the assumption disclosed (e.g. the erosion curve) — never `CONFIRMED`.

6. **Six-label provenance** on every claim: `CONFIRMED · CONSENSUS · ATTRIBUTED · ESTIMATED ·
   UNVERIFIED · GAP`. Mapped onto the 5-dim confidence score (`headline = sum(dims) × 4`).
   Prefer the strongest label the evidence supports; do not inflate. See
   [`templates/provenance-labels.md`](../templates/provenance-labels.md) and
   [`templates/citation-grammar.md`](../templates/citation-grammar.md).

7. **Anchor-first market sizing.** Market = **reported molecule revenue** (the LOE
   revenue-at-risk, `[CONFIRMED]` from SEC 10-K/20-F), not a multiplied patient funnel. The
   funnel runs only for pre-revenue molecules, with cited/`ESTIMATED` soft inputs; missing
   population → TAM/SAM `GAP`, never fabricated.

## The bar

Every output is **simple · complete · senior**.

1. **Simple** — an analyst can follow the math; deterministic where possible, agents only for
   genuine judgment.
2. **Complete** — every displayed number has a lineage record (cited-or-GAP); no silent gaps.
3. **Senior** — would a pharma commercial analyst trust this dossier and stake a call list on it?

## Reproducibility & state

1. **Reproducible on a pinned snapshot.** The ranking re-derives from the committed `[WCIT]`/`[CIT]`
   snapshot `vN`, never a live re-fetch. A refresh is an explicit, diffed new version. The gate
   recomputes every formula byte-equal.
2. **A re-rank ≠ a rebuild.** Re-ranking changes ordering, not unchanged entities' facts — seed
   the expensive per-entity authority from the existing pin; only the changed entity is computed
   live. Re-ranks are pure (`network=none`).
3. **Append-only snapshots.** Materialize writes an append-only snapshot to shared Postgres;
   fixture/draft runs never clobber the live snapshot. Exactly one snapshot is live.

## Security & network

1. **Network is deny-by-default.** A stage may only reach hosts its `network` grant allows
   (`read_allowlist` in `config.yaml`, `[NETAL]`); `network=none` stages cannot fetch at all.
   Always set a defensive socket timeout so a network stage degrades to `GAP`, never hangs.
2. **Secrets never logged** (`[SECRT]`/`[NOLOG]`). DB passwords and the Metabase admin password
   live in `.env.local` / the machine-global services state — never printed or committed.
3. **Max-plan cowork only** (`[CWORK]`). Agentic stages shell the `claude` CLI for Max-plan work
   and MUST strip `ANTHROPIC_API_KEY`/`ANTHROPIC_AUTH_TOKEN`/`ANTHROPIC_BASE_URL` from the
   subprocess env, so Max-plan is used regardless of ambient secrets.

## Capabilities are data, not code

The BL service catalog, drug modalities (LOE/exclusivity rules), scoring domains, the source
registry, and market scope are declared in `capabilities.yaml` — launching/adding a service,
adding a modality, enabling a scoring domain, or changing market scope is a YAML edit, not a
rewrite. See [`capabilities.example.yaml`](../capabilities.example.yaml).

## Gate protocol

Run a stage → `validate.py --gate <id>` → on fail re-run the owning stage once → re-gate → on
pass mark ✅ and advance; on second fail mark ⛔ and stop. State in `data/run/state.json`
(resumable).

## Process rules

- **Record surprises** in [`memory/lessons.md`](./lessons.md); harness decisions in
  [`memory/decisions.md`](./decisions.md) (D0xx).
