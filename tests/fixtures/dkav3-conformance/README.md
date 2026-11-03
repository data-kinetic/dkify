# app.toml conformance corpus (`dkav3.app.v1`)

A cross-repo contract: dkav3 owns the corpus, and dkify's validator vendors it at a published
sha. Every file here is plain data; nothing in it is executed.

## Layout

| Path | Meaning |
|---|---|
| `valid/<name>.toml` | An app.toml a validator MUST accept (`dk-os.toml` is dk-os-shaped; `minimal.toml` has only the required fields; `dk-os-v1.1.toml` pins `platform-v1.1.0` and declares dk-os's existing roles in `role_identifiers`). |
| `invalid/<rule>__<case>.toml` | An app.toml a validator MUST refuse. The file name starts with the rule that refuses it. |
| `invalid/<rule>__<case>.expect` | JSON `{"rule": "<rule>", "pointer": "<RFC 6901 pointer>"}`: the finding the refusal must carry. |
| `releases.stub.json` | A **synthetic fixture, never a release index**: planted `platform-v1.0.0` and `platform-v1.1.0` entries whose `SHA256SUMS` hashes planted bytes, not any published asset. It exists only so the `pin-published` rule has something to resolve the corpus's pins against. Format: `{"releases": [{"tag_name", "draft", "prerelease", "assets": {name: text}}]}`, as `dkav3 app validate --releases` reads it. Every `valid/` pin and every `invalid/` pin other than the pin-published cases resolves against it; a real repo's pin is checked against its committed `.dk/platform/` snapshot, never this file. |

Rules: `toml-parse`, `schema-major`, `schema`, `overlay-per-environment`, `unique-images`,
`port-range`, `secret-names-only`, `pin-published`. Stages run in that order and stop at the first
stage with findings (a later stage never sees a declaration an earlier one refused).

## How a validator uses it

1. Load `releases.stub.json`'s planted entries as the corpus's own index (no network, and not a published
   release). Validate each case against the schema
   of the release it pins (per pin): a `platform-v1.0.0` pin against the published v1.0.0 schema
   (dkav3 retains it as `platform/releases/platform-v1.0.0/dkav3.app.v1.schema.json`, sha256
   `192b87b16b77d1f4f880840b67d4df6ea23f62e8066815b44a50e23ed50a6a18`; the corpus mirrors it at
   `releases/platform-v1.0.0/dkav3.app.v1.schema.json`), any other tag against the source schema (dkify vendors
   `platform-v1.1.0`, so a v1.0.0 pin is the only one judged by an older asset).
2. Every `valid/*.toml` MUST pass with no findings.
3. Every `invalid/*.toml` MUST fail with findings that are exactly its `.expect`: every finding
   has `rule` equal to the expected rule, and the expected `pointer` is among them. The pointer
   for a missing required property is the missing property's own path (`/verdict`); the document
   root is `""`.
4. Every `.toml` in `invalid/` has an `.expect` and every `.expect` has a `.toml`.
5. Each rule above has at least one invalid case.

Secret values appear nowhere: `secret-names-only` cases use obviously fake text.

The cases `toml-parse__*` through `pin-published__*` mirror the planted cases in
`src/dkav3/apps/validate.py`; `schema__missing-verdict`, `schema__wrong-type-name`,
`schema__secret-lowercase` and `schema__bad-pin-tag` are corpus-only schema refusals.

## platform-v1.1.0 cases

`platform-v1.1.0` adds the optional `database.needs[].role_identifiers` (`{runtime, owner}`, each a
lower-case Postgres identifier; see `docs/platform-contract.md`). Every case is refused by `schema`:

| Case | Pin | Pointer |
|---|---|---|
| `schema__role-identifier-hyphen` | v1.1.0 | `/database/needs/0/role_identifiers/owner` |
| `schema__role-identifier-pg-prefix` | v1.1.0 | `/database/needs/0/role_identifiers/owner` |
| `schema__role-identifier-reserved` | v1.1.0 | `/database/needs/0/role_identifiers/runtime` |
| `schema__role-identifier-too-long` | v1.1.0 | `/database/needs/0/role_identifiers/runtime` |
| `schema__role-identifier-unknown-capability` | v1.1.0 | `/database/needs/0/role_identifiers/reader` |
| `schema__role-identifiers-v1-0-0-pin` | v1.0.0 | `/database/needs/0/role_identifiers` |

`schema__role-identifier-hyphen` and `schema__role-identifiers-v1-0-0-pin` mirror planted cases in
`src/dkav3/apps/validate.py`. A validator that checks every case against one schema accepts
`schema__role-identifiers-v1-0-0-pin`; it needs per-pin selection.
