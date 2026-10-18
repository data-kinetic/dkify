# CLI Contract: what dkify-ops pulls from dkify

> Owned by dkify (005 FR-031, T020), agreed with Track B on dkify#738 (dk-os 018 `contracts/dkify-seam.md`,
> D165). This document fixes the output of three commands. Each has one golden vector,
> `tests/fixtures/contracts/pull-*.v1.json`, which `tests/unit/test_contracts.py` replays byte for byte.

## The seam

The seam is pull, not push:

- dkify never speaks HTTP to DK-OS, and never writes under `<connection root>/.dk/runs/ops/`.
- Its session hooks only read that directory, and launch `dkify ops session-<start|end>` detached when it exists.
- In that detached session-end process, dkify-ops runs these three commands in the project, reads their
  stdout, and uploads what it reads.
- The cursor, the opt-in, staging (`outbound/`), retries and identity all belong to dkify-ops. dkify keeps none
  of them.

| Command | stdout | When dkify-ops runs it |
|---|---|---|
| `dkify --json usage export [--since <cursor>]` | `dk.run.v3` records (`schemas/dk.run.v3.json`) | every session end of a connected repo |
| `dkify --json usage digest [--since <cursor>]` | `dk.telemetry-digest.v1` records (`schemas/dk.telemetry-digest.v1.json`) | only when the user opted in to telemetry |
| `dkify --json feedback incidents` | `dk.incident.v1` records (`schemas/dk.incident.v1.json`) | connected or community repos |

## Output conventions (all three)

1. **stdout is records only.** It holds one JSON object per line, each a document of the command's schema,
   ending in `\n`.
   - Each line is compact (`separators=(",", ":")`), with sorted keys and ASCII only (`ensure_ascii`). For the
     values these schemas allow, that is the RFC 8785 form, so the line's bytes are the document's canonical
     bytes.
   - Zero records is empty stdout.
   - A line is never split, and a record that fails its schema is never printed.
2. **No `{"event": "result", …}` line.** Most dkify commands end `--json` output with one. These three do not:
   nothing of theirs goes through `emit`. `--json` is accepted, and the output is the same with or without it.
   A consumer must not wait for a result line, and must treat every stdout line as a record.
3. **stderr is diagnostics only:** free text for a human, never parsed, and never containing a record.
   - `usage export` and `usage digest` end stderr with one summary line,
     `exported <n>, withheld <m> (cohort-unknown: <a>, invalid: <b>), without usage <c>`. For `digest`, `exported`
     counts digests.
   - Before the summary they may print `warning: …` and `withheld …` lines.
   - `feedback incidents` writes nothing to stderr.
4. **Exit codes:**

   | Exit | Meaning | stdout |
   |---|---|---|
   | `0` | every record in scope was printed | complete |
   | `1` | `usage export` / `usage digest` only: at least one record was withheld (cohort unknown or invalid), and stderr names each one | still valid; upload it |
   | `2` | usage or precondition: not inside a dkify project, a bad `--since`, an unknown command or action (an older dkify) | empty |
   | `70` | a bug in dkify (traceback on stderr; recorded as a `dk.dkify-incident.v1`) | ignore it |

   When dkify-ops gets 2 from an argparse `invalid choice` (an installed dkify that lacks the command), it
   records `dkify_command_unavailable`, sends nothing for that kind, and still exits 0 (dk-os 018).

## `usage export [--since <cursor>] [--feature <slug>]`

This is unchanged from `contracts/run-usage-export.md` (004) and `dkify/usage.py` `export()`. It prints one
validated `dk.run.v3` line per attempt × `task.usage` revision, ordered by attempt time, then `run_id`, then
revision.

`--since` is RFC 3339, or `YYYY-MM-DD` (UTC midnight). It is compared with the attempt's recorded time, so an
attempt at or after the cursor is in scope. dkify-ops advances its cursor only after every line is queued. A
`dk.run.v3` holds no absolute path or credential (`schemas/contracts/dk.run.v3.md`, Redaction).

Vector: `pull-usage-export.v1.json`. It has three attempts, one of them before the cursor, and exports two records.

## `usage digest [--since <cursor>] [--feature <slug>]`

It has the same scope, order, withholding, stderr and exit codes as `usage export`. Each record is printed as
its digest instead (`schemas/contracts/dk.telemetry-digest.v1.md`).

The first run creates `~/.dk/salt` (0600). Nothing else is written. `--out` is not offered.

Vector: `pull-usage-digest.v1.json`. It has the same project as the export vector, a fixed salt,
`connection_root` `/home/dev/acme` and dkify `3.9.0`. Its two digests carry the `dkfp…` incident seen inside
their window.

## `feedback incidents`

It prints one `dk.incident.v1` per record in `~/.dk/feedback/*.json`, newest `last` first
(`schemas/contracts/dk.incident.v1.md`). It runs inside or outside a project, writes nothing, and always exits 0.

Vector: `pull-feedback-incidents.v1.json`. It has two incidents, one a friction record that carries a
secret-shaped token and an absolute path, both redacted.

## Vector format (`schema: dk.pull-vector.v1`)

| Key | Meaning |
|---|---|
| `argv` | the command line, `dkify` first |
| `project_files` | files to write under a fresh project directory, relative to it; the command runs there |
| `home_files` | files to write under a fresh `DKIFY_HOME` |
| `connection_root`, `dkify_version`, `host` | what the run assumes for `paths.connection_root()`, dkify's version and `feedback.HOST` (`[os, python]`); the test pins them so the bytes do not move with the machine or a release |
| `stdout`, `stderr`, `exit_code` | the exact output |

A consumer that has no dkify can still check each `stdout` line against its schema, and can parse the vector's
records as fixtures for a fake dkify CLI.

## Changing it

A different stdout byte for the same vector input is a wire break. Make it a new vector file
(`pull-<command>.v2.json`) and a new section here, and keep the old command working until dkify-ops moves.
`tests/unit/test_contracts.py` pins this document and the vectors by sha256.
