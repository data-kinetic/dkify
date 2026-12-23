# Run-record contracts (R0, DKDEVOPS-418)

These are the prose contracts behind `schemas/dk.run.v3.json` and `schemas/dk.run.sync.v3.json`.
They are copied byte for byte, for provenance, and are not edited here, except to correct a
sentence that stopped being true; the Sources table names each correction. They were written on the
3.0 line, so they name 3.0 code that main does not have: `run_projection_schema`, `_WIRE[3]`,
`EXPORTS`, `check-frozen-schemas.py` `PINNED`, `fixtures/contracts/` and `release/3.0`. On main:

- the schema files are static, and nothing generates them;
- `tests/unit/test_run_v3_contract.py` pins every file listed below by sha256;
- the golden vectors are `tests/fixtures/dk-run-v3/v1.json`.

Any other changed byte in any of them is a new contract version, never an edit. A correction moves
no field, type or semantics.

## Sources

| File on main | Source (data-kinetic/dkify unless stated) | sha256 |
|---|---|---|
| `schemas/dk.run.v3.json` | `058858bbefdeaf179373f56e6a39f2f8c94810f9:schemas/dk.run.v3.json` (017 T020, #612) | `27421396688d0a532d1b7a00ed3d7cc8f0b9b22e7624846a8b673dfa8383467d` |
| `tests/fixtures/dk-run-v3/v1.json` | `feat/dkdevops-418-context-mode-pilot` @ `aba75c9292ca4ef5b84ea755d9550f5977999955`, `fixtures/contracts/dk-run-v3/v1.json`, unchanged since `5fa730dc378b5dfa987647f9fbf4703b473c2d28` (017 T043, #612) | `655ddb1a35558f6c548c6eb33b5f68c55a6032c47952b18d4791dbc66fc46565` |
| `schemas/contracts/dk.run.v3.md` | the same branch and commit, `.dk/specs/017-run-v3-context-mode/contracts/dk.run.v3.md`, last changed in `624d28eea7bad88d8530e2e09c59b557647ad510` (sha256 `83540ab4763269f5c1a5914a5f7b2c9191ad996e629241a137bd94eb2fdf087e`). Corrected on main on 2026-10-08: the source said dkify#530 "delivers the `completion`/`thinking` split"; #530 was closed unported that day, so the sentence now says no producer of the Codex mapping exists | `8483031f67e6552e3cfaed8ed054e0e653c3b5b26c8474604ab25cd88d1a2747` |
| `schemas/contracts/dk.run.sync.v3.md` | `docs/030-spec-kit` @ `f9dcd680f48bfe9f25fc741e47abe9735a8c2980`, `.dk/specs/030-dkv3-fortnight/contracts/dk.run.sync.v3.md` (#505, Stage 7) | `f60b681709216ab881b6dd9495a7c639bc28becc5fde048b43fd42a9cc5f4719` |
| `schemas/dk.run.sync.v3.json` | composed; see below | `40e8cf2c36b5c57f14315fba70fa47cb91538e36c82b01a9e0a95b077f4d94b0` |

`tests/fixtures/dk-run-v3/README.md` is rewritten for main, so it is not pinned.

## How `dk.run.sync.v3.json` is composed

This applies the Fields table of `dk.run.sync.v3.md` to three input files.

1. Start from `dk.run.sync.v2.json` as DK-OS pins it: data-kinetic/dk-os
   `packages/contracts/dkify/schemas/dk.run.sync.v2.json`. dk-os's `dkify-pin.json` pins it to
   dkify ref `a035f2d919687be14dd7950931d3d33205819935`. Its file sha256 is
   `22e717b7c93a5dde73fd169ee3956f4e15ef70acfef3755e48b4c3214fc789ae`, the same bytes as
   dkify `release/3.0`'s copy.
2. Set `schema` to const `dk.run.sync.v3`. Keep `mutation_id` and `content_hash` unchanged.
3. Set `run` to `schemas/dk.run.v3.json` minus `$schema` and `$id`. It is embedded by value,
   with no `$ref`, the same way v2 embeds `dk.run.v2`.
4. Keep `feature` optional, and keep its `graph` (`dk.graph.v1`) unchanged. Set its
   `stage_status` to `dk.stage-status.v2` minus `$schema` and `$id`, and change that field's
   description from v1 to v2. The `dk.stage-status.v2` source is
   `d211f676e8b1b8a1354a556439dce30d0d546656:schemas/dk.stage-status.v2.json` (#507,
   `feat/030-s2-stage-evidence`, unchanged at its head), with sha256
   `23910ac13111437e248c7314196f8eda4a235ebcf1a1f57b0811ac12830686cf`. It is the file that
   030's `contracts/dk.stage-status.v2.md` specifies. It is embedded only: no
   `schemas/dk.stage-status.*.json` is added to main, because D005 withdrew those from core.
5. At the top level, take v2's `$schema`, `type`, `additionalProperties` and `required`. Set
   `$id` to `…/dk.run.sync.v3.json`, and put a `description` last. The file is written the way
   every dkify schema file is: `json.dumps(indent=2, ensure_ascii=False)` plus a newline.

### Compared with dk-os #108's copy

dk-os #108 (`feat/014-s5-run-sync` @ `942f671a5b434e3e3cba74d0f48eabd2bde7c0dc`) vendors a
provisional `python/dkify-ops/src/dkify_ops/contracts/dk.run.sync.v3.json`, sha256
`959a2435c91128064d8244b10417542052783b61a9630fc5e009584d22d58172`. It is composed from the same
v2 and `dk.run.v3` files, and its `run` is identical to this file's.

The two files differ in exactly two places:

- dk-os's has no `feature` property;
- dk-os's `description` marks it provisional.

Remove `feature` from this file and restore dk-os's description, and the bytes are identical.

The `feature` difference comes from the contract. 030 lists `feature` as an optional v3 field.
Because the envelope sets `additionalProperties: false`, a schema without `feature` rejects
every v3 envelope that carries one. dkify-ops sends no `feature`, so its copy left it out.

## The contracts dkify produces for DK-OS (005 FR-031)

These are authored on main, not carried over: dkify writes what it produces, and dk-os vendors the files at
the commit posted on dkify#738.

| Contract | Schema | Producer | Golden vectors |
|---|---|---|---|
| `dk.telemetry-digest.v1.md` | `schemas/dk.telemetry-digest.v1.json` | `dkify.usage.digest`, `dkify usage digest` | `tests/fixtures/contracts/digest.v1.json` |
| `dk.incident.v1.md` | `schemas/dk.incident.v1.json` | `dkify.feedback.incident`, `dkify feedback incidents` | `tests/fixtures/contracts/incident.v1.json` |
| `dk.heal.patch.v1.md` | `schemas/dk.heal.patch.v1.json` | none yet (`dkify heal`, T016) | `tests/fixtures/contracts/heal-patch.v1.json` (hand-written) |
| `dkify-ops-pull.md` | the three above, plus `dk.run.v3` | `usage export`, `usage digest`, `feedback incidents` | `tests/fixtures/contracts/pull-*.v1.json` |

`tests/unit/test_contracts.py` pins each of these files by sha256. It checks the schemas with dkify's own
validator (`dkify.usage.problems`), which raises on any keyword it does not implement. It also rebuilds every
produced vector byte for byte. The schema files are written as every dkify schema is:
`json.dumps(indent=2, ensure_ascii=False)` plus a newline.

## Opt-in attributed incident export

`dkify feedback incidents --schema dk.incident.v2` adds fixed per-agent occurrence counts. See
[`dk.incident.v2.md`](dk.incident.v2.md) and [`../dk.incident.v2.json`](../dk.incident.v2.json).
Default `feedback incidents` and the existing DK-OS pull remain v1 unchanged.
