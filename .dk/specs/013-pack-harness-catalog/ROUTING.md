# Routing provenance

Copied verbatim from `hydrogen/.dk/specs/001-pack-harness-catalog` on 2026-09-19.

## Why it moved

`memory/blockers.md` B001 records that every task T000–T097 names a path in **this**
repo, not hydrogen, and that hydrogen has no git (B002) so `/dk-implement`'s
commit-and-rollback gate cannot run there. B001's stated workaround is exactly this
copy: the task IDs were kept stable so the kit could be moved here and run.

Numbered `013` because `001` here is `001-phase7-telemetry`; `amendments.md` A002
anticipated this.

## Do not start yet

`amendments.md` A002 sequences this kit **third**:

1. `009-config-state-authority` — one typed config layer, one task-state authority
2. `010-runtime-split` — one runner, execution image, the generated allow-list I-002 needs
3. this kit, with A001 applied

A001 retargets `contracts/runs-api.md` onto `/executions/{internalRunId}/{attempt}` and
**drops `/v1/runs`**. A001 is marked *proposed*, not accepted; its superseding decision is
D206 in `010-runtime-split/memory/decisions.md`. Resolve that before implementing.

## The carbon slice was split out

Three tasks name carbon, not dkify: T000 (doc comments), T060 (ingest regression guard),
T094 (`apps/api/src/plugins/` — org-scoped registry, RLS). Those are extracted into
`carbon-handoff.md` in this directory and routed to the carbon repo separately. The record
schema `schemas/dk.plugin.registration.v1.json` is shared by both stores and must not
diverge between them.
