# Sources — the data-source allowlist + the citation grammar

> Every figure in the World Model traces back to one of these public sources, or it is `GAP`.
> The allowlist below is the `read_allowlist` enforced in `config.yaml` (acquisition stages may
> reach ONLY these hosts; `network=none` stages cannot fetch at all — `[NETAL]`). The citation
> grammar that binds a figure to a source is in
> [`templates/citation-grammar.md`](../templates/citation-grammar.md) and
> [`templates/provenance-labels.md`](../templates/provenance-labels.md).

## Citation grammar (the cited-or-GAP contract)

Every number is ONE of two cell types — anything else is `UNCITED — DO NOT SHIP`:

1. **Cited external fact** — `[CIT]` (a LOCAL source; the `quote` is a literal substring of the
   source text and the figure appears verbatim in it) or `[WCIT]` (a WEB source; carries `url` +
   `retrieved_at` + a `quote`, verified against a content-hashed cached payload).
2. **Formula over cited cells** — a metric whose `query_ref == metric_id`, re-derivable byte-equal
   at the gate from its cited inputs.

Six provenance labels: `CONFIRMED` (substring-verified primary source) · `CONSENSUS` (named
authoritative public source, e.g. CDC/SEER/NIH) · `ATTRIBUTED` (stated by the source, not
independently verified) · `ESTIMATED` (a modelled value over cited inputs, assumption disclosed —
the only label allowed for a non-fact, e.g. the erosion curve) · `UNVERIFIED` · `GAP` (the honest
absence; the field names the unlock). Never inflate; `GAP` is a first-class outcome.

## Source registry

| Source | Hosts (allowlisted) | Provides | Credential |
|---|---|---|---|
| **SEC EDGAR** | `data.sec.gov`, `www.sec.gov`, `efts.sec.gov` | Filings + XBRL: molecule/segment revenue (10-K/20-F), MD&A, 8-K earnings + 5.02 exec changes, proxy incentive metrics + bios — the revenue-at-risk anchor and buyer-intel substrate. | `SEC_USER_AGENT` |
| **Orange Book** | `www.accessdata.fda.gov`, `www.fda.gov` | Branded drug ↔ patent ↔ exclusivity rows: the Drug-Substance (composition) patent expiry that drives the LOE cliff; ANDA generic-threat counts. | none (public) |
| **openFDA (Drugs@FDA / NDC / labels)** | `api.fda.gov` | Approvals, NDCs, labels, biosimilar/Purple Book signals; modality + indication facts. | `OPENFDA_API_KEY` |
| **FDA Purple Book** | `www.fda.gov` | Biologic ↔ biosimilar exclusivity (the biologic LOE half). | none (public) |
| **USPTO (PatentsView / PEDS / PTAB)** | `api.patentsview.org`, `developer.uspto.gov` | US patent term adjustment (PTA) + Paragraph-IV / PTAB litigation — complements Orange Book for the US LOE. | `USPTO_API_KEY` |
| **EPO Open Patent Services** | `ops.epo.org` | EU patents + SPC (Supplementary Protection Certificate) — the EU LOE (no Orange Book equivalent). | `EPO_CONSUMER_KEY` / `EPO_CONSUMER_SECRET` |
| **DrugBank** | `go.drugbank.com` | Drug ↔ company ↔ target portfolios for discovery rollups. | `DRUGBANK_API_KEY` |
| **OpenAlex** | `api.openalex.org` | Scholarly works for KOL discovery. | `OPENALEX_API_KEY` (optional) |
| **PubMed (NCBI E-utilities)** | `eutils.ncbi.nlm.nih.gov` | Epidemiology / prevalence literature + KOL author discovery. | `NCBI_API_KEY` |
| **ClinicalTrials.gov** | `clinicaltrials.gov` | Pipeline-to-replace trials, competitive successors, trial-stage signals. | none (public) |
| **NIH RxClass** | `rxnav.nlm.nih.gov` | ATC drug-class lookup → competitor relevance. | none (public) |

Notes:
- Egress is **deny-by-default**; only the hosts above are reachable, and only from acquisition stages.
- Modelled values (the erosion curve, a pre-revenue funnel) are `ESTIMATED` over cited inputs with
  the assumption disclosed — they are never presented as primary facts.
- Paid / curated epidemiology is the named honest unlock for comprehensive TAM/SAM coverage; until
  then, missing population → TAM/SAM `GAP`.

## Pull log

<!-- One line per acquisition pull: date · source · what was pulled (counts) · snapshot/pin path. -->
