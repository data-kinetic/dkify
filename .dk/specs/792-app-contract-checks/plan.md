# Implementation plan: `792-app-contract-checks`

**Feature**: `792-app-contract-checks`   **Issue**: data-kinetic/dkify#792   **Budget**: CORE_LINES 15,350 (owner, D-20261020-core-budget-15350)

## Inputs (dkav3 007, pre-release, branch 007-pull-based-apps)

- Ratified `dkav3.app.v1` schema (T006): vendored at `src/dkify/share/contracts/dkav3.app.v1.schema.json`; its sha256
  is the one constant `app.SCHEMA_SHA256` — re-vendoring at the published `platform-v1.0.0` is a one-line change.
- Conformance corpus (T009, `platform/conformance/`): copied to `tests/fixtures/dkav3-conformance/`; dkify must accept
  every `valid/`, and refuse every `invalid/` with exactly its `.expect` rule and pointer.

## Design

- `src/dkify/app.py` (core): a stdlib evaluator for the agreed keyword subset (type, required, properties,
  additionalProperties, items, enum, const, pattern, minLength, minItems, minProperties, `$defs`/`$ref`) with RFC 6901
  pointers (a missing required property is its own path; the root is `""`), and dkav3's stages in order, stopping at
  the first with findings: toml-parse → schema-major → schema (a secret holding `=` is deferred to secret-names-only)
  → semantic (overlay-per-environment, unique-images, port-range, secret-names-only) → pin-published. No message ever
  repeats a secret entry's text.
- `dkify app check [--json] [--file .dk/app.toml] [--releases FILE] [--only pin]`: the schema is the app repo's
  committed `.dk/platform/dkav3.app.v1.schema.json` (written by the pin updater), else dkify's vendored copy. The
  release index is `--releases` (the corpus's `releases.json` format), else the committed `.dk/platform/` assets
  (`RELEASE` tag file, `SHA256SUMS`). Exit 0 valid, 1 findings, 2 no app.toml / cannot evaluate.
- `PLATFORM-PIN` packaged tag (data only): `command = "dkify app check --only pin"`, self-test control/violation.
- Later, once `platform.json` is published (dkav3 T007): the `platform-compat` CI template job and the pin-updater job.

## Tests

- `tests/unit/test_app_check.py`: the whole conformance corpus; the subset evaluator's pointers; a secret value never
  echoed; `--only pin` against committed assets.
- `tag check --self-test` covers PLATFORM-PIN.
