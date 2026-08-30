# kw — principles

> Canonical rules for the knowledge-work harness. Every `kw.*` command reads
> this. Extends the project bar in `.dk/memory/principles.md` — **simple,
> complete, senior** — with data-integrity rules specific to document production.

## The Bar

1. **Simple** — plain, reader-ready documents. No jargon the reader doesn't need.
2. **Complete** — every section filled or explicitly marked; no silent gaps.
3. **Senior** — would the document's most demanding reader trust this as-is?

## Data-integrity rules (non-negotiable)

1. **Never invent a fact.** Every figure, name, date, or claim traces to:
   - a source dataset on disk (`config.yaml: dataset`), or
   - a discovered source document (with a recorded source ID), or
   - it is written verbatim as `[NEEDS SOURCE]`.
2. **Cite the source.** Every populated doc has a `Source` line or `source-map`
   row pointing to where its data came from.
3. **Flag gaps loudly.** Missing data is recorded in `memory/sources.md` and the
   track's `discovery-log.md` as `NOT FOUND` — never dropped, never guessed.
4. **One source governs each kind of fact.** Decide which source is authoritative
   for which kind of value (e.g. the dataset for computed figures, an executed
   document for terms) and apply it consistently. Conflicts are logged in
   `memory/decisions.md`.
5. **Mark provisional vs final.** Drafts, projections, and modeled scenarios are
   labeled *provisional*; settled facts are labeled *final*. Never blur them.
6. **Confidential by default.** Tracks may hold sensitive data. Treat the repo
   per `config.yaml: privacy.commit_data`.

## Process rules

- **Idempotent.** Re-running `kw.populate` overwrites generated files cleanly;
  it never duplicates or appends stray content.
- **Template-driven.** Every output file is built from a `templates/*` file.
  No freehand document shapes — that is what keeps the tracks consistent.
- **Validate before done.** A track is not "done" until `/kw.validate` reports
  zero unresolved placeholders and zero missing source links.
- **One ledger for shared figures.** Canonical numbers live once in
  `design/FACTS.md` (DESIGN.md format); docs reference them as `{group.token}`
  tokens. The design lint's `drift` rule reconciles the ledger with
  `config.yaml: figures` — they may never silently disagree. The brand lives in
  `design/brands/<brand>.DESIGN.md` (one per brand; tracks pick via
  `tracks[].brand`); the design lint is part of the gate.
- **Record surprises** in `memory/lessons.md`.
