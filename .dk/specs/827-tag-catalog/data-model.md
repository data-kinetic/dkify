# Data model: 827-tag-catalog

Every entity in the spec, where its exact shape is defined, how it is validated and what its lifecycle is.

| Entity | Shape | Validation | Lifecycle |
|---|---|---|---|
| Catalog entry | `contracts/catalog-v1.md` §1; packaged `share/data/tags.toml` | the existing `tags.validate()` rules, plus: `major` a positive integer; `params` a list of distinct names `[a-z][a-z0-9_]{0,31}`; every declared param used, every placeholder declared or built-in | fixed by the dkify build; a meaning change ships a new major beside the old; never edited by a layer or a consumer |
| Reference | `[tags.<ID>]` with `use`, `params`, optional `scope`, `severity`, `active`, `fix`, `also` (`catalog-v1.md` §2) | the resolution table in `catalog-v1.md` §2; the resolved tag then passes `tags.validate()` | written by `tag add`/`constitution apply` or by hand; resolved on every load; kept until the consumer edits `use` |
| Override | a local tag under a catalog id with `override = "<reason>"` | non-empty reason; no `use` beside it; then validated as a local tag | the consumer's; listed with its reason |
| Collision | a local tag under a catalog id with neither key | a warning in 3.11 (`tag.collision` event); refused from 3.12 if N1 is accepted | ends when the consumer adds `use` or `override` |
| Resolved tag | the dict `tags.validate()` returns, plus `ref` (`dk/<ID>@<major>` or None) and `overrides` | — | per process; cached catalog, not cached resolution |
| Fixture set | `share/data/tag-tests/<ID>/{control,violation}/` and, for a param entry, `<ID>/params.toml` | the self-test: control exit 0, violation exit 1 | shipped with the entry |
| Proof envelope `dk.proof.v1` | `contracts/proof-envelope.md`; schema `schemas/dk.proof.v1.json` | the verifier's binding table; any field unequal → real command | written atomically by `proof run` in CI into `$RUNNER_TEMP/dkify-proof/`; read in the same job; discarded with the job's temp directory |
| Proof decision | a rule result's `detail` + the `tag.proof` event (`outcome`, `reason` code) | reason codes are the closed list in `proof-envelope.md` | per rule run |
| Check mode | `{mode, reason, changed}` in the `dkify check` result (`contracts/cli.md`) | `mode` ∈ full, docs, affected; full on any doubt | per `dkify check` run |
| Timing | `seconds` per leg and per tag in results | non-negative floats | per run; reporting only |
