# Exported contracts

These shapes leave this repository and are consumed elsewhere:

| Schema | What it describes | Written by | Read by |
|---|---|---|---|
| `dk.pack.v1.json` | `pack.yaml`, a pack manifest | a pack author | `dkify pack`, `dkify doctor` (DK018/DK019) |
| `dk.run.v1.json` | `.dk/runs/<run_id>/run.json` | `dkify auto`, `implement`, `swarm` | the ledger, phase-7 telemetry, carbon's `HarnessRun` |
| `dk.mesh.v1.json` | the five mesh record types | `dkify mesh …` | the local, git and HTTP backends; carbon's mesh routes |
| `dk.findings.v1.json` | one analyser's findings document; its items are also dk-analyze's `payload.findings` | dk-analyze, external analysers (Jev/TypeSafe) at `.dk/specs/<feature>/findings/<tool>.json` | `dkify auto`'s `loop_until: no_high` (`src/dkify/pipeline/findings.py`); findings block, never approve |
| `dk.run.sync.v2.json` | the run-sync envelope; optional `feature` section (#400) embeds the two below | `dkify.operational_sync` for an enrolled checkout | DK-OS `POST /v1/run-sync` (#480; `fixtures/contracts/dkos-run-sync/v1.json`) |
| `dk.graph.v1.json` | `.dk/graph/graph.json` (`Graph.to_dict`); on the wire, one feature's build plus optional `form`/`waves`/`critical_path`/`summary`, or the `form: summary` alternative | `dkify graph build`; `dkify.feature_sync.feature_graph` | dkify's planners; DK-OS's Feature upsert |
| `dk.stage-status.v1.json` | one feature's `stage-status.md`: stages, gates, pointer (`StageStatus.to_dict`) | `dkify.pipeline.stage.read_stage_status` | DK-OS's Feature upsert |
| `dk.app-harness.v1.json` | `harness/<name>/harness.yaml`, an app harness declaration (spec 015) | an app repository | `dkify init`, `upgrade`, `harness verify` (`src/dkify/app_harness/validate.py`) |
| `dk.app-harness-cli.v1.json` | the `--describe --json` document a harness CLI prints | the app's own CLI | `dkify harness verify`, check (d) |
| `dk.marketplace.v1.json` | `marketplace.yaml`, a marketplace source's index (spec 016) | a marketplace repository | `dkify plugin`, `marketplace validate` (`src/dkify/marketplace/index.py`) |
| `dk.plugin.v1.json` | `plugin.yaml`, a marketplace plugin's manifest (spec 016) | a marketplace repository | `dkify plugin add/update` (`src/dkify/marketplace/plugin.py`) |
| `dk.lock.v1.json` | `.dk/dkify.lock`, the committed pin per installed entry (spec 016) | `dkify plugin add/update/remove` | `upgrade --check`, `doctor` (`src/dkify/marketplace/lock.py`) |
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

- **Hashing.** `content_hash` is still the RFC 8785 digest of `run` alone. The
  `mutation_id` dkify derives covers `run` AND `feature` (#480): the same run with a
  newer feature snapshot is a new mutation, never a second body under one key (which
  DK-OS refuses as `idempotency_key_reused`). Without a section it is derived from `run`
  alone, as before. The section carries its own `content_hash` — the RFC 8785 digest of
  the section without that key — for deduplicating Feature upserts.
- **Negotiated, not assumed.** A receiver holding the previous v2 file rejects the key
  (`additionalProperties: false`), so dkify sends it only to a destination whose
  `dk.capabilities.v1` lists `dk.run.sync.v2` and sets `capabilities.runSyncFeature:
  true`, captured at `dkify mesh enroll`. Anything else receives a bare v2 envelope:
  DK-OS's `/v1/run-sync` accepts only v2 (#480).
- **Derived, never written.** `slug`/`number` name `.dk/specs/<slug>/`, from the run's
  own `feature`; no resolvable directory means no section. `hashes` are sha256 of each
  file's raw bytes (null when absent). `graph` is `dk.graph.v1` rebuilt from tasks.md
  (null before tasks.md exists); `stage_status` is `dk.stage-status.v1` (null without
  stage-status.md). Both are embedded in the v2 file, so one pin validates the envelope.
- **Large graphs are summarised.** Above 500 nodes or 5000 edges, the graph is sent as
  `form: summary` — counts and critical path, no node/edge/wave lists — carrying the
  `max_nodes`/`max_edges` that were exceeded.

`dk.graph.v1` is one shape: the document `dkify graph build` writes to
`.dk/graph/graph.json`. The wire's `feature.graph` is that document for one feature
(`dkify graph build --feature <slug>`) with four OPTIONAL computed fields the file leaves
out — `form: "full"`, `waves`, `critical_path` (dependent first) and `summary` — because
they depend on live checkbox state and the file is compared byte-for-byte by
`dkify graph build --check`. Node `attrs` is open (it varies by node type); the keys a
task node carries are typed. Likewise `stage_status` is exactly what
`read_stage_status(...).to_dict(slug)` returns.

## Versioning

The `v1` in each name is part of the contract. A backward-compatible addition —
a new optional field — keeps the name. A change that would break a reader gets a
new schema id, and both are published until consumers have moved. The `schema`
discriminator inside `dk.run.v1` records exists so a reader can tell which it
holds without guessing.
