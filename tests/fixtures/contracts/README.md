# Golden vectors for the contracts dkify produces for DK-OS (005 FR-031)

The contracts are in `schemas/contracts/` (README there) and the schemas in `schemas/`.
`tests/unit/test_contracts.py` pins every file here by sha256, except this README.

## Document vectors (`schema: dk.contract-vectors.v1`)

There are three files: `digest.v1.json` (`dk.telemetry-digest.v1`), `incident.v1.json` (`dk.incident.v1`)
and `heal-patch.v1.json` (`dk.heal.patch.v1`). Each has:

- `contract`: the schema the documents validate against.
- `producer`: the dkify function that built them (`null` for the heal patch, which is hand-written until T016),
  the canonicalization (RFC 8785) and the digest (`sha256:` followed by the hex SHA-256 of the canonical bytes).
- `valid[]`: each with a `name` and `about`, the producer's input as `source`, the `document`, its `canonical`
  RFC 8785 text, and that text's `sha256`.
- `invalid[]`: each with a `name`, the `reason` and a `document` the schema rejects.

`digest.v1.json` also carries the `salt` (the 64 hex characters of a `~/.dk/salt`) and the `dkify_version` it
was built with. `incident.v1.json` carries the `host` (`[os, python]`).

A consumer without dkify checks three things:

- every `valid[].document` validates and canonicalizes to `canonical`, whose SHA-256 is `sha256`;
- every `invalid[].document` fails;
- for the digest, each HMAC can be recomputed from `source` and `salt`.

The test also rebuilds each document from its `source` with dkify's producer, byte for byte.

### Redaction vectors [PRIVY] [NOLOG]

The source of `digest.v1.json` `redaction` carries a secret-shaped string in two places: the model alias, and
the gate command (`ANTHROPIC_API_KEY=sk-ant-FAKE-…`). The `sk-` shape is the one in
`share/data/secret-patterns.json`, and the key is not a real one. The source also carries an absolute path,
`/home/dev/acme`, in the root, the feature and the gate command. The digest keeps none of it.

`incident.v1.json` `redaction` is a friction record carrying the same key and path. Its command projects to
`deploy --token [REDACTED] <path>`.

The test fails if any string in any produced document is secret-shaped or path-shaped.

## Pull vectors (`schema: dk.pull-vector.v1`)

`pull-usage-export.v1.json`, `pull-usage-digest.v1.json` and `pull-feedback-incidents.v1.json` each freeze
one command dkify-ops runs: its files, its argv, and its exact stdout, stderr and exit code. The format is
in `schemas/contracts/dkify-ops-pull.md`.

## Changing them

Don't. A changed byte is a wire break. Write `v2` files beside these, pin them, and say why in the contract.
The vectors were recorded with the producers in dkify at T020 (`uv run python` over `tests/fixtures/run-v3/`
inputs). The test, not a script, is what keeps them true.
