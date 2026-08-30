# Decisions

<!-- Next ID: D001 -->

> Decisions made while building or running the harness. Append-only.
> Format mirrors `.dk/memory/decisions.md`: Context → Decision → Rationale → Tags.

## D000 — Harness scope & shape

**Context:** A corpus of source documents lives scattered across connected
systems (Gmail, Drive) and on-disk datasets. The target is a set of consistent,
validated document folders ("tracks"), each rendered with a brand.

**Decision:** Build `.dk/packs/kw` as a document-centric harness (discover → populate
→ validate) with `kw.*` slash-commands, mirroring `.dk` conventions. Populate
each track with a **self-contained copy** of any source dataset plus **live data
discovered** from the source systems. Commit per `config.yaml: privacy`.

**Rationale:** Reuses the proven dkify template/memory/skill patterns; keeps the
work auditable and repeatable without coupling to external systems at runtime.

**Tags:** harness, scope, provenance

<!--
Record decisions as you make them. Common ones for a knowledge-work corpus:
  - which source governs which kind of fact (e.g. dataset vs executed document)
  - how you reconcile a discrepancy between two sources
  - adopting/extending the design system (a new brand, a new FACTS token)
Example skeleton:

## D001 — <short title>

**Context:** <what prompted the decision>
**Decision:** <what you decided, with the governing rule>
**Rationale:** <why>
**Tags:** <comma-separated>
-->
