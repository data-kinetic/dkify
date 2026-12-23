# Schema Contract: `dk.telemetry-digest.v1` — the anonymized telemetry digest

> Owned by dkify (005 FR-031, T020). DK-OS (dk-os 018, Track B) vendors `schemas/dk.telemetry-digest.v1.json`
> and `tests/fixtures/contracts/digest.v1.json` at the commit posted on dkify#738, and redacts against this
> document (`apps/api/src/runs/redact.ts`).

## Purpose

One digest per `dk.run.v3` record, so a community member who opted in can contribute to benchmark baselines
without sending anything that identifies their code. It keeps the counts and enums of the run and nothing else.
dkify never sends it: `dkify --json usage digest` prints it, and dkify-ops sends it only when the user opted in
(`.dk/runs/ops/community.json` `telemetry`).

## Producer

`dkify.usage.digest(run, key, *, lane, stack, root, occurrences)` builds one digest from one validated
`dk.run.v3` record:

- `run`: the record `dkify usage export` would print.
- `key`: the local salt (below).
- `lane`: the attempt's lane.
- `stack`: the project's effective stack.
- `root`: the project's connection root (in a git worktree, the main checkout), as an absolute path.
- `occurrences`: `(time, fp)` of each line of `~/.dk/feedback/occurrences.jsonl`.

`dkify usage digest` passes each record that `export` prints (the same scope, order, `--since` and
`--feature`) through it. A record `export` withholds has no digest.

## The salt

`~/.dk/salt` (`paths.dk_home() / "salt"`, so `$DKIFY_HOME/salt` when that is set) holds 64 random lowercase hex
characters. The first digest creates it, from `secrets.token_hex(32)`, with mode `0600`. It is written to a
temp file and hard-linked into place, so it is never half-written and never replaced. It never leaves the machine.

The HMAC key is the file's 64 ASCII characters, not the 32 bytes they encode. A hashed field is
`"hmac-sha256:" + hex(HMAC-SHA256(key, UTF-8 value))`.

Because the salt is per machine, the same repository on two machines hashes differently. A receiver can
count contributors and runs, but cannot join a digest to a `dk.run.v3` it received from a connected
project, or to anything else.

## Fields

Every field is required, and no other field is allowed (`additionalProperties: false`, here and in `tokens`).

| Field | Type | From | Rule |
|---|---|---|---|
| `schema` | const `dk.telemetry-digest.v1` | | |
| `digest_id` | `hmac-sha256:<64hex>` | `run_id` + `#` + `revision` | hashed. The idempotent replay key: the same record always gives the same id on that machine |
| `workspace` | `hmac-sha256:<64hex>` \| null | the connection root's absolute path | hashed; null when not known |
| `repository` | `hmac-sha256:<64hex>` \| null | the connection root's directory name | hashed; null when not known |
| `dkify_version` | semver string | the dkify that printed it | as is |
| `stack` | `uv-workspace` \| `python` \| `node` \| `go` \| `rust` \| `none` \| null | `stack.effective()` | enum; anything else is null |
| `lane` | token \| null | the attempt's `lane` | a token (below), else null |
| `model` | token \| null | `model_id`, else `model_alias`, after its last `/` | a token, else null |
| `outcome` | the `dk.run.v3` outcome enum | `outcome` | as is |
| `duration_ms` | integer ≥ 0 \| null | `ended_at − started_at` | null when either is null |
| `tokens` | object of exactly `prompt`, `completion`, `thinking`, `cache_read`, `cache_write`, each integer ≥ 0 \| null | `tokens` | as is; unknown is null, never 0 |
| `compactions` | integer ≥ 0 \| null | `len(compactions)` | null when `compactions` is null (unknown) |
| `rereads_after` | integer ≥ 0 \| null | the sum of `compactions[].rereads_after` that are counts | null when none is |
| `failed_gate` | `lint` \| `typecheck` \| `test` \| `other` \| null | the first gate with `passed` not true | its category, never its name or command (below); null when every gate passed |
| `signatures` | array of `dkfp<16hex>` \| `dk-sig-<16hex>` | incident occurrences in `[started_at, ended_at]` | sorted and unique. The machine's dkify tool-incident fingerprints seen during the run; heal signatures (`dk-sig-…`) are reserved for `dkify heal` (T016). Signatures only |

A **token** matches `^[A-Za-z0-9][A-Za-z0-9._:@\[\]-]{0,127}$` (it cannot hold a `/`, `\`, `~` or space).
It must also not match any pattern in `share/data/secret-patterns.json` (`validate.is_secret`).

The **gate category** comes from the preset gate names: `ruff`, `lint` and `go-vet` are `lint`; `mypy`, `tsc`
and `cargo-check` are `typecheck`; `pytest`, `test`, `go-test` and `cargo-test` are `test`. Any other name
(after a `:` suffix such as `test:changed` is dropped) is `other`.

## Redaction rule (what DK-OS checks against)

Nothing of the following is on the wire, by construction. The projection copies none of the source fields
that could hold them:

- **paths** (absolute, relative or `~`), file names and `files_touched`;
- **commands**: gate commands, shell text and the dkify command line;
- **prompts**, transcript text, gate output, error messages and source content;
- **names**: feature, task id, branch, session id, commit sha, agent profile and extension names. The
  repository and workspace are present only as salted HMACs.

Only these strings remain:

- `schema`;
- the three HMACs;
- `dkify_version`;
- `stack`, `outcome` and `failed_gate` (enums);
- `lane` and `model` (tokens, never secret-shaped);
- `signatures` (patterned).

So a receiver can refuse a digest that does either of these:

- carries a string matching a credential shape, or one that starts with `/`, `~` or a drive letter;
- carries a field outside this table.

The schema already rejects the second case, and a valid digest can never be the first.
`tests/fixtures/contracts/digest.v1.json` vector `redaction` proves it. Its source carries a secret-shaped model
alias, the same key in a gate command, and an absolute path in the root, the feature and the gate command. Its
digest has `model: null`, `failed_gate: "test"`, the root hashed, and no `/` anywhere.

## Changing it

A changed byte of the schema is a new contract version (`dk.telemetry-digest.v2`), never an edit.
`tests/unit/test_contracts.py` pins the schema, this document and the vectors by sha256.
