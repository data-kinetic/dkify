# Schema Contract: `dk.incident.v1` — a dkify tool incident, for DK-OS

> Owned by dkify (005 FR-031, T020). DK-OS vendors `schemas/dk.incident.v1.json` and
> `tests/fixtures/contracts/incident.v1.json` at the commit posted on dkify#738. It answers with its own
> `dk.incident.advisory.v1`, keyed by `fingerprint`, which dkify-ops writes to `.dk/runs/ops/advisories.json`.

## Purpose

dkify records its own crashes, hook errors, slow hooks and agent-reported friction in `~/.dk/feedback/<fp>.json`
(`dk.dkify-incident.v1`, `dkify/feedback.py`, #552). That record is for the machine: it holds a summary, the
last traceback, the projects it was seen in and occurrence detail. `dk.incident.v1` is the part of it that may
leave the machine, so DK-OS can count an incident across versions and answer with a `fixed_in` advisory.

## Producer

`dkify.feedback.incident(record)`. `dkify --json feedback incidents` prints one per record in `~/.dk/feedback/`,
newest `last` first.

## Fields

Every field is required, and no other field is allowed (`additionalProperties: false`).

| Field | Type | From `dk.dkify-incident.v1` | Rule |
|---|---|---|---|
| `schema` | const `dk.incident.v1` | | |
| `fingerprint` | `dkfp<16hex>` | `fp` | `dkfp` + the 16-hex fingerprint (version major.minor, kind, command, exception type, dkify frame) |
| `kind` | `exception` \| `hook_error` \| `hook_slow` \| `friction` | `kind` | |
| `command` | string ≤ 200, no `/` or `\` | `command` | credentials redacted (`[REDACTED]`, the shared secret-pattern list), the home directory made `~`, then any absolute or `~` path replaced by `<path>` |
| `exc_type` | identifier \| null | `exc_type` | null when empty (friction, slow hooks) |
| `dkify_version` | semver string | `version` (the last occurrence's) | |
| `os` | lowercase word | this machine's `sys.platform` (`darwin`, `linux`, `win32`) | |
| `python` | `<major>.<minor>` | this machine's Python | |
| `count` | integer ≥ 1 | `count` | occurrences on this machine |
| `first_seen`, `last_seen` | RFC 3339 \| null | `first`, `last` | |
| `status` | `open` \| `fixed` \| `wontfix` | `status` | |
| `fixed_in` | `^[0-9a-f]{7,40}$` \| null | `fixed_in` (`dkify feedback fix --sha`) | anything that is not a commit sha is null |

## Redaction rule

These are never projected: `summary`, `traceback`, `detail`, `frame`, `projects`, `sha` (the build), `issue`,
`filed_count`, `seen_after_fix` and every occurrence line. Of what is projected, only `command` is free text.
It is redacted as above, and the schema then rejects any `/` or `\` left in it.

Vector `redaction` in `tests/fixtures/contracts/incident.v1.json` proves it. It is a friction record whose
command carries a secret-shaped token and an absolute path, and whose summary and detail carry both. It
projects to `deploy --token [REDACTED] <path>`.

## Changing it

A changed byte of the schema is a new version (`dk.incident.v2`). `tests/unit/test_contracts.py` pins the
schema, this document and the vectors by sha256.
