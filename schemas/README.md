# Exported contracts

Four shapes leave this repository and are consumed elsewhere:

| Schema | What it describes | Written by | Read by |
|---|---|---|---|
| `dk.pack.v1.json` | `pack.yaml`, a pack manifest | a pack author | `dkify pack`, `dkify doctor` (DK018/DK019) |
| `dk.run.v1.json` | `.dk/runs/<run_id>/run.json` | `dkify auto`, `implement`, `swarm` | the ledger, phase-7 telemetry, carbon's `HarnessRun` |
| `dk.mesh.v1.json` | the five mesh record types | `dkify mesh …` | the local, git and HTTP backends; carbon's mesh routes |
| `dk.findings.v1.json` | one analyser's findings document; its items are also dk-analyze's `payload.findings` | dk-analyze, external analysers (Jev/TypeSafe) at `.dk/specs/<feature>/findings/<tool>.json` | `dkify auto`'s `loop_until: no_high` (`src/dkify/pipeline/findings.py`); findings block, never approve |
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

## Versioning

The `v1` in each name is part of the contract. A backward-compatible addition —
a new optional field — keeps the name. A change that would break a reader gets a
new schema id, and both are published until consumers have moved. The `schema`
discriminator inside `dk.run.v1` records exists so a reader can tell which it
holds without guessing.
