# Schema Contract: `dk.heal.patch.v1` — a validated local self-heal

> Owned by dkify (005 FR-031, T020). Fields from the DK-OS intent sync, Capability 3. DK-OS vendors it with
> the other dkify schemas, and leaves it unused until its post-launch `/v1/heals` (dk-os 018 D-US6).

## Purpose

`dkify heal <run_id>` (005 FR-030, T016) repairs a failed attempt in an isolated worktree. Only when the task's
full `dkify task verify` then exits 0 does it write `.dk/runs/<run_id>/heal.json`, which is this document.
dkify-ops uploads it. dkify never does.

**No producer exists yet.** `tests/fixtures/contracts/heal-patch.v1.json` is hand-written, and T016 must write
documents that validate against `schemas/dk.heal.patch.v1.json`.

## Fields

`redacted_patch` is optional. Every other field is required, and no other field is allowed (here and in
`validation_proof`).

| Field | Type | Rule |
|---|---|---|
| `schema` | const `dk.heal.patch.v1` | |
| `run_id` | string 1–200 | the heal's own run |
| `healed_from_run_id` | string 1–200 | the failed attempt's run |
| `task` | `^T[0-9]+[A-Za-z]?$` | the task id |
| `signature` | `dk-sig-<16hex>` \| `dkfp<16hex>` | the failure's signature, or the dkify incident fingerprint the heal answers |
| `category` | `tag_violation` \| `test_failure` \| `typecheck_failure` \| `lint_failure` \| `harness_failure` \| `dkify_incident` | |
| `failed_gate` | `^[A-Za-z0-9][A-Za-z0-9:._-]{0,63}$` | the gate's name (`pytest`, `mypy`) or `tag:<ID>` (`tag:MEMHY`); never its command |
| `normalised_error` | string 1–1000 | the failure normalised and redacted (secret patterns, paths): no path, value or source text |
| `remediation_summary` | one line, 1–500 | a redacted one-line explanation of the change |
| `redacted_patch` | string ≤ 65536 \| null, optional | the redacted diff (repository-relative names only); present only when the privacy mode allows it |
| `validation_proof.exit_code` | const `0` | `dkify task verify`'s exit, which is always 0 here: a red heal writes nothing |
| `validation_proof.gates_passed` | array of gate names | as `failed_gate` |
| `validation_proof.duration_ms` | integer ≥ 0 | the verify run |
| `validation_proof.dkify_version` | semver string | |

## Redaction rule

The producer redacts `normalised_error`, `remediation_summary` and `redacted_patch` with the shared
secret-pattern list. It also replaces absolute and `~` paths. A receiver must refuse a document with a
credential-shaped string or an absolute path in any field.

## Changing it

A changed byte of the schema is a new version. `tests/unit/test_contracts.py` pins it by sha256.
