# `dk.run.v3` golden vectors

`v1.json` holds what dkify's v3 run projection (`dkify.run_sync.project_sync_run(run,
version=3)`) emits for four ledger records, byte for byte, plus documents the v3 schema must
reject. It is recorded once here, by `tests/test_dk_run_v3_vectors.py`, and vendored by DK-OS
and Rocksteady (017, FR-042). The test fails if the projection's bytes or digests differ from
this file, so the file changes only when the wire does. It is the sibling of
`../dkos-run-sync/v1.json`.

`dk.run.v3` is a RUN projection: `dk.run.v2` plus the five-key `tokens`, `compactions`,
`extensions` and `agent_profile` (`schemas/dk.run.v3.json`, and
`.dk/specs/017-run-v3-context-mode/contracts/dk.run.v3.md`). The `dk.run.sync.v3` envelope
that carries it is spec 030 S7 and is not recorded here.

## Format (`schema: dk.run-v3-vectors.v1`)

- `producer`: the function that built the vectors, the canonicalization (RFC 8785) and the
  digest (`sha256:` followed by the hex SHA-256 of the canonical bytes, as
  `dkify.run_sync.content_hash` computes it).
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

The test checks the same, with `jsonschema` and with dkify's own validator
(`run_sync._validate`), and also that the `pre-v3` vector comes out byte-identical when the
old record lacks the new keys entirely.

## Redaction [PRIVY] [NOLOG]

The source records carry an absolute worktree, touched file paths, gate output and a `result`
naming a path. None of it is on the wire: the projection keeps `files_touched_count` and the
gate's name, command, exit code and time. The test fails if any string in this file contains
`/`, `\` or starts with `~`.

## Changing it

For a deliberate wire change, regenerate the file and review the diff:

```bash
DKIFY_REGENERATE_CONTRACT_FIXTURES=1 .dk/.venv/bin/pytest tests/test_dk_run_v3_vectors.py
```

`dk.run.v3` is not in `.dk/scripts/check-frozen-schemas.py` `PINNED` until DK-OS pins it.
Once it is, a change to an existing vector's bytes is a wire break: write `v2.json` beside this
file and point the test's `FIXTURE` at it, rather than editing `v1.json`.
