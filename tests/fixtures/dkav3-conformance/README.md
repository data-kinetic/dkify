# app.toml conformance corpus (`dkav3.app.v1`)

A cross-repo contract: dkav3 owns the corpus, and dkify's validator vendors it at a published
sha. Every file here is plain data; nothing in it is executed.

## Layout

| Path | Meaning |
|---|---|
| `valid/<name>.toml` | An app.toml a validator MUST accept (`dk-os.toml` is dk-os-shaped; `minimal.toml` has only the required fields). |
| `invalid/<rule>__<case>.toml` | An app.toml a validator MUST refuse. The file name starts with the rule that refuses it. |
| `invalid/<rule>__<case>.expect` | JSON `{"rule": "<rule>", "pointer": "<RFC 6901 pointer>"}`: the finding the refusal must carry. |
| `releases.json` | The recorded release index (`platform-v1.0.0`) the `pin-published` rule reads. Format: `{"releases": [{"tag_name", "draft", "prerelease", "assets": {name: text}}]}`, as `dkav3 app validate --releases` reads it. Every `valid/` pin and every `invalid/` pin other than the pin-published cases resolves against it. |

Rules: `toml-parse`, `schema-major`, `schema`, `overlay-per-environment`, `unique-images`,
`port-range`, `secret-names-only`, `pin-published`. Stages run in that order and stop at the first
stage with findings (a later stage never sees a declaration an earlier one refused).

## How a validator uses it

1. Load `releases.json` as the release index (no network).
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
