# Schema Contract: `dk.app-harness.v1` (harness.yaml)

## Purpose

This contract is the declaration an app repository commits at `harness/<name>/harness.yaml`. dkify reads it and never writes it (FR-014). It is published as `schemas/dk.app-harness.v1.json`, built by `dkify.schemas.app_harness_schema()` from the constants in `app_harness/validate.py`.

## Storage

The declaration is a YAML file in the app repository, one per harness directory. It is discovered by the rule "a direct child of `harness/` at the repository root that contains `harness.yaml`" (FR-003). No `.dk/config.yaml` key is involved.

## Fields

| Key | Type | Required | Rule |
|---|---|---|---|
| `$schema` | string | no | Ignored. It is allowed so that editors can validate the file. |
| `name` | string | yes | Must match `^[a-z][a-z0-9]*(-[a-z0-9]+)*$`, equal the directory name, and not be reserved (see below). |
| `version` | string | yes | Must be valid semver, for example `0.1.0`. |
| `requires` | object | yes | Its keys are `dkify` and `plugins`, and no other key is allowed. |
| `requires.dkify` | string | yes | A PEP 440 specifier set, for example `>=3.1.0rc1,<4`. |
| `requires.plugins` | string[] | no | Accepted, but not resolved in 3.1. |
| `cli` | object | no | Its keys are `command` and `contract`, and no other key is allowed. |
| `cli.command` | string[] | yes if `cli` | A non-empty argv. It is run by subprocess only. |
| `cli.contract` | string | yes if `cli` | Must be the constant `dk.app-harness-cli.v1`. |
| `skills` | object[] | yes | Must contain at least one item. |
| `skills[].verb` | string | yes | The same grammar as `name`, and unique within the harness. |
| `skills[].source` | string | yes | A relative path that resolves inside the harness and names an existing file. |
| `skills[].lane` | any | no | **Reserved** (#431): accepted and ignored. |
| `rules` | string | no | A relative path that resolves inside the harness and names an existing file. |
| `gates` | string[] | no | Accepted, but not executed in 3.1. |
| `worktree_setup` | string[] | no | **Reserved** (#424): accepted and ignored. |

Any other key, at any level, is a validation error (`additionalProperties: false`).

### Skill source requirements (FR-005 and FR-011)

The file named by `source` must begin with YAML frontmatter containing a non-empty string `description`. Every other frontmatter key is ignored. Only the body after the frontmatter is rendered.

### Reserved names (FR-007)

A harness name is refused if it is:

- `dk`;
- any name starting with `dk-`;
- the verb of any core command (`plan`, `specify`, `tasks`, … — every `<verb>` of a `dk-<verb>` in the catalog), so the bare alias `plan` keeps meaning `dk-plan`;
- one of `plane`, `hubspot`, `google`, `slack` or `plaid`.

A name with a dot cannot occur, because the grammar has no dot. Each command ID `<name>-<verb>` must also be at most 64 characters, must not equal a core verb, and must not equal another registered owner's ID (FR-006, FR-008).

## Invariants

- Paths must be relative and contain no `..` component. After `resolve()`, each path must lie under the harness directory, so a symlink escape makes the harness invalid (FR-004).
- Every error found is reported. Validation never stops at the first error.
- An invalid harness blocks `init`, `upgrade` and `upgrade --check` before any write (FR-020).

## Migration notes

This is a new contract. Any later incompatible change becomes `dk.app-harness.v2`. The v1 file is then frozen, like the other wire contracts.

## Tags

`[VERSN]` `[ZVAL]`
