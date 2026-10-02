# .dk/packs/kw — Knowledge-Work Harness Bootstrap

> Read this first. This harness turns the source documents scattered across
> your connected systems (Gmail, Google Drive, on-disk datasets) into a set of
> consistent, validated document folders ("tracks"), each rendered with a
> brand from a small multi-brand design system.

## What this is

`.dk/packs/kw` is a small agentic harness modeled on the project's `.dk` (dkify)
spec-driven tooling. It is **document-centric**, not code-centric: instead of
specify → plan → tasks → implement, the pipeline is:

```
discover  →  populate  →  validate
   │            │            │
 find the    fill the     check every
 sources     tracks       doc vs its template
```

Each stage is a slash-command (`/kw-discover`, `/kw-populate`, `/kw-validate`)
backed by the process docs, templates, and design system here. `/kw-swarm` runs
populate across all tracks in parallel; `/kw-captable` is a convenience wrapper
that refreshes a single structured-data track.

> **Worked example.** This pack ships configured for a generic two-track setup
> (a `handbook` track and a `dataset-report` track). Its first real application
> was a fundraising document set — the same machinery (discover → design →
> populate → validate, plus a contacts/comms relationship layer) generalizes to
> any knowledge-work corpus: a research dossier, a policy library, a sales
> kit, an onboarding handbook. Replace the example tracks/brands/contacts in
> `config.yaml` with your own.

## Layout

```
.dk/packs/kw/
  config.yaml      org facts, tracks, source systems, canonical figures, design block, contacts
  bootstrap.md     this file
  memory/          principles, discovered sources, decisions, lessons
  design/          brands/<brand>.DESIGN.md + FACTS.md (figures ledger) + SPEC.md + dist/
  templates/       the document/report templates every populated file is built from
  processes/       discover.md, design.md, populate.md, validate.md, swarm.md, contacts.md, comms.md
  scripts/bash/    harness helpers (copy-data, verify-folder, lint-design, export-design) — author per project
```

The `design/` folder uses the [DESIGN.md format](https://github.com/google-labs-code/design.md)
(one file = YAML tokens + markdown rationale). It is **multi-brand**:
`brands/<brand>.DESIGN.md` is one visual system per brand, and each track in
`config.yaml` picks one via `tracks[].brand`. `FACTS.md` is the
**canonical-figures ledger** every track shares, reconciled against `config.yaml`
by the design lint's `drift` rule. Build it with `/kw-design`.

## How to drive it

1. **`/kw-discover`** — search each enabled source system for the artifacts your
   tracks need, record findings (message/file IDs) in `memory/sources.md` and
   each track's `discovery-log.md`, and flag anything missing.
2. **`/kw-design`** — build/lint/export `design/brands/<brand>.DESIGN.md` (one
   per brand) and `design/FACTS.md` (canonical figures). The ledger is the single
   source of truth the tracks reference; its `drift` lint reconciles it with
   `config.yaml`. Runs before populate (populate calls it if stale).
3. **`/kw-populate [track]`** — fill a track folder from `templates/` using the
   discovered data. With no track, populates all of them. Idempotent.
4. **`/kw-validate [track]`** — check every populated doc against its template +
   `templates/validation-checklist-template.md`. The consistency gate (also
   lints the design files).

Or run the whole thing: `/kw-swarm` (parallel populate) then `/kw-validate`.

A relationship layer rides alongside the document tracks:

- **`/kw-contacts`** — build a master contact list from `config.yaml: contacts`.
- **`/kw-comms [slug]`** — review a contact's correspondence in Gmail
  (read-only) and maintain a comms log of commitments and action items.

## Principles

Everything here honors `.dk/packs/kw/memory/principles.md` (which extends the project
bar — **simple, complete, senior** — with data-integrity rules). The most
important: **never invent a fact.** Every figure traces to a source dataset or a
discovered source document, or it is marked `[NEEDS SOURCE]`.

## Source of truth

- **Shared figures** (numbers that recur across tracks): `design/FACTS.md`,
  reconciled against `config.yaml: figures` by the `drift` lint.
- **Structured data** for a data track: the on-disk dataset (`config.yaml:
  dataset`), copied in (self-contained), never linked at runtime.
- **Narrative facts & details:** the discovered source documents in Gmail/Drive.

When two sources disagree, record the discrepancy and which one governs in
`memory/decisions.md`.
