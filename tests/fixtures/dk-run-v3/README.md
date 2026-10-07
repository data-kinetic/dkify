# `dk.run.v3` golden vectors

`v1.json` holds what dkify's v3 run projection emitted for four ledger records, byte for byte,
plus documents the v3 schema must reject. The vectors were recorded on the 017 branch
(`feat/dkdevops-418-context-mode-pilot`, commit `5fa730dc`, task T043) by the 3.0 line's
projection. They are carried to main unchanged. DK-OS and Rocksteady vendor them (017, FR-042).

main has no run projection, so nothing on main rebuilds this file. Instead,
`tests/unit/test_run_v3_contract.py` pins its sha256 and checks it the way a consumer does
(see below).

`dk.run.v3` is a RUN projection: `dk.run.v2` plus the five-key `tokens`, `compactions`,
`extensions` and `agent_profile`. The schema is `schemas/dk.run.v3.json` and the contract is
`schemas/contracts/dk.run.v3.md`. The `dk.run.sync.v3` envelope that carries a run is
`schemas/dk.run.sync.v3.json`. This file records runs, not envelopes; the test wraps each
vector in an envelope.

## Format (`schema: dk.run-v3-vectors.v1`)

- `producer`: the function that built the vectors on the 017 branch, the canonicalization
  (RFC 8785) and the digest (`sha256:` followed by the hex SHA-256 of the canonical bytes).
- `runSchema`: `dk.run.v3`.
- `valid[]`: one vector each, in this order.
  - `name`: which case it is.
  - `run`: the projected document.
  - `canonical`: its RFC 8785 bytes, as a UTF-8 string.
  - `sha256`: the digest of those bytes.
- `invalid[]`: documents `schemas/dk.run.v3.json` rejects, each one defect away from the
  `claude-every-field` vector.
  - `name`, `reason`: the defect.
  - `run`: the document.

| valid vector | what it pins |
|---|---|
| `pre-v3` | a record made before 017: `cache_read`/`cache_write` `null`, `compactions: null` (unknown, never `[]`), `extensions: []`, `agent_profile: null` |
| `claude-every-field` | every new field set; two `compactions[]` entries, `rereads_after` `2` on one and `null` on the other; one extension; `agent_profile: "main"` |
| `non-claude-null-cache` | an adapter that cannot see the prompt cache: `cache_read` and `cache_write` `null` |
| `observed-none` | the recorder ran and saw no compaction: `compactions: []` |

| invalid case | rejected because |
|---|---|
| `missing-compactions`, `missing-extensions`, `missing-agent_profile` | all three are required at the top level |
| `sixth-tokens-key` | `tokens` has exactly the five keys |
| `bool-count` | a count is an integer, and a JSON boolean is not one |
| `negative-count` | a count has `minimum: 0` |
| `trigger-outside-enum` | `trigger` is `auto` or `manual` |
| `compaction-without-tokens_before` | a compaction entry requires `tokens_before` (`null` when unknown) |
| `extension-without-patch_sha` | an extension requires `patch_sha` (`null` when unpatched) |

## What a consumer checks

Without dkify: each `valid[].run` validates against `schemas/dk.run.v3.json`, its RFC 8785
form equals `canonical`, the SHA-256 of `canonical` equals `sha256`, and every `invalid[].run`
fails validation. A receiver computing `content_hash` over a `dk.run.v3` it was sent must
arrive at the same digest dkify did.

The test checks the same. main depends on no JSON Schema library, so the test carries a small
validator for exactly the keywords the two schema files use, and it fails if a schema uses any
other keyword. It also plants defects the file does not carry, and checks that each vector
validates inside a `dk.run.sync.v3` envelope, with and without a `feature` section.

On the 017 branch, the recording test also proved that the `pre-v3` vector comes out
byte-identical when the old record lacks the new keys entirely. That needs the projection, so
main does not repeat it.

## Redaction [PRIVY] [NOLOG]

The source records carried an absolute worktree, touched file paths, gate output and a
`result` naming a path. None of it is on the wire: the projection keeps `files_touched_count`
and the gate's name, command, exit code and time. The test fails if any string in `v1.json`
contains `/` or `\`, or starts with `~`.

## Changing it

Don't. A change to an existing vector's bytes is a wire break, and the sha256 pin in the test
fails on any edit. For a deliberate wire change, write `v2.json` beside this file, pin it, and
point the test at it. Leave `v1.json` as it is.
