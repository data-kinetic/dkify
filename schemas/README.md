# Exported contracts

These shapes leave this repository and are consumed elsewhere:

| Schema | What it describes | Written by | Read by |
|---|---|---|---|
| `dk.pack.v1.json` | `pack.yaml`, a pack manifest | a pack author | `dkify pack`, `dkify doctor` (DK018/DK019) |
| `dk.run.v1.json` | `.dk/runs/<run_id>/run.json` | `dkify auto`, `implement`, `swarm` | the ledger, phase-7 telemetry, carbon's `HarnessRun` |
| `dk.mesh.v1.json` | the five mesh record types | `dkify mesh …` | the local, git and HTTP backends; carbon's mesh routes |
| `dk.findings.v1.json` | one analyser's findings document; its items are also dk-analyze's `payload.findings` | dk-analyze, external analysers (Jev/TypeSafe) at `.dk/specs/<feature>/findings/<tool>.json` | `dkify auto`'s `loop_until: no_high` (`src/dkify/pipeline/findings.py`); findings block, never approve |
| `dk.run.sync.v2.json` | the run-sync envelope; optional `feature` section (#400) embeds the two below | `dkify.operational_sync` for an enrolled checkout | Carbon `runs/sync`; DK-OS `POST /v1/run-sync` (T078) |
| `dk.graph.v1.json` | one feature's task graph: nodes, `needs` edges, waves, critical path, counts | `dkify.feature_sync.feature_graph` | DK-OS's Feature upsert |
| `dk.stage-status.v1.json` | one feature's `stage-status.md`: stages, gates, pointer | `dkify.feature_sync.stage_status_document` | DK-OS's Feature upsert |
| `dk.routing.v1.json` | `.dk/routing.yaml`, the routing policy (also the document DK-OS serves an enrolled checkout) | the project, or DK-OS for an enrolled org (FR-055) | `dkify.routing.project_decision`; DK-OS's contract drift gate |

## These are generated, not authored

The Python definitions are the source of truth:

- `src/dkify/packs/validate.py` — hand-rolled, and deliberately so. Its docstring
  explains the trade: a JSON Schema pass would need a runtime `jsonschema`
  dependency and gives generic messages, and message quality is the point of that
  module. It also set the condition for these files — *"if the shape ever needs to
  be consumed by something outside this codebase, export it"*.
- `src/dkify/ledger/schema.py` — the `Run` dataclass.
- `src/dkify/mesh/records.py` — the five frozen record dataclasses.

Regenerate after changing any of them:

```
python -m dkify.schemas            # rewrite this directory
python -m dkify.schemas --check    # report drift, write nothing
```

CI runs `--check`, so a field added without a regenerate is a red build rather
than a silent divergence from what consumers hold.

## What validation here does and does not mean

These describe **shape**, not **rules**. `dkify.packs.validate` additionally
enforces that a pack's slug equals its directory name and that every command is
namespaced `<slug>.` — cross-field facts a JSON Schema cannot state. A manifest
that satisfies `dk.pack.v1.json` can still be rejected by `dkify pack validate`,
and that is correct. Use the schema to check a document you are producing; use
dkify to find out why it is wrong.

## Two things a consumer will trip over

**`MeshHandoff` serialises `frm` as `from`.** The attribute cannot be named
`from` — it is a Python keyword — so `to_dict()` renames it on the way out. The
schema describes the wire name. A schema generated from field names rejected
every real handoff, which is why `tests/test_schemas.py` validates real
`to_dict()` output rather than a hand-written example.

**`runtime.tests` takes either form.** Seven shipped packs give it a command
string; `connectors` gives it a mapping of `{command, validate}`. `validate.py`
constrains `runtime`'s keys but not its value types, so both are legal.

## The run-sync `feature` section (#400)

`dk.run.sync.v2` gained an optional `feature` object beside `run`. It is additive: a
v2 envelope without it validates exactly as before. What a receiver needs to know:

- **Hashing is unchanged.** `content_hash` is still the RFC 8785 digest of `run` alone,
  and `mutation_id` still derives from it, so neither covers `feature`. The section
  carries its own `content_hash` — the RFC 8785 digest of the section without that key —
  for deduplicating Feature upserts. A replayed mutation may carry a newer snapshot;
  compare `feature.content_hash`, not the mutation id.
- **Negotiated, not assumed.** A receiver holding the previous v2 file rejects the key
  (`additionalProperties: false`), so dkify sends it only to a destination whose
  `dk.capabilities.v1` lists `dk.run.sync.v2` and sets `capabilities.runSyncFeature:
  true`, captured at `dkify mesh enroll`. Anything else still receives v1.
- **Derived, never written.** `slug`/`number` name `.dk/specs/<slug>/`, from the run's
  own `feature`; no resolvable directory means no section. `hashes` are sha256 of each
  file's raw bytes (null when absent). `graph` is `dk.graph.v1` rebuilt from tasks.md
  (null before tasks.md exists); `stage_status` is `dk.stage-status.v1` (null without
  stage-status.md). Both are embedded in the v2 file, so one pin validates the envelope.
- **Large graphs are summarised.** Above 500 task nodes or 5000 `needs` edges, the graph
  is sent as `form: summary` — counts and critical path, no node/edge/wave lists —
  carrying the `max_nodes`/`max_edges` that were exceeded. `form` is required on both.

`dk.graph.v1` here is the per-feature projection. `.dk/graph/graph.json` stamps the
same id but is dkify's internal, project-wide cache and does **not** validate against
it (it has no `form`); do not read it as this contract.

## Versioning

The `v1` in each name is part of the contract. A backward-compatible addition —
a new optional field — keeps the name. A change that would break a reader gets a
new schema id, and both are published until consumers have moved. The `schema`
discriminator inside `dk.run.v1` records exists so a reader can tell which it
holds without guessing.
