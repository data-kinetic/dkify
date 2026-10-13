# Feature specification: `plugin exec` leaves what follows `--` to the plugin

**Feature**: `003-plugin-exec-json`   **Branch**: `003-plugin-exec-json`   **Created**: 2026-10-10
**Input**: Found on 2026-10-10 by dk-harnesses' end-to-end test of the plane plugin (its feature
002, Stage 7, T071), run with dkify 3.7.2 and reproduced on `main` (`d7a6205b`).
`dkify plugin exec plane -- stage-ref --json` runs the plugin without `--json`: dkify removes the
flag from anywhere on its command line, also after the `--`, and switches its own output to NDJSON.
The plugin then answers in its human form, and its JSON envelope cannot be had through dkify. The
plugin's README and every one of its skills give exactly that command, and `dkify plugin exec
--help` says the arguments after `--` are "passed to the entry".

## User scenarios

### US1 — A plugin verb run through dkify gets the flags written for it (P1)

An agent follows a plugin's skill: `dkify plugin exec <name> -- <verb> … --json`. The plugin must
receive every argument after the `--` as written, `--json` among them, so it prints the envelope
the skill tells the agent to read.

**Why this priority**: without it a plugin's machine-readable answer (its outcome, its needs, its
error kind) is unreachable through dkify; only the exit code survives.

**Independent test**: run `plugin exec` with `--json` after the `--` and look at what the entry
was started with.

**Acceptance scenarios**:

1. **Given** an installed plugin, **When** `dkify plugin exec <name> -- <verb> --json` runs,
   **Then** the plugin's entry is started with `<verb> --json`.
2. **Given** the same command, **When** it runs, **Then** dkify's own output is not NDJSON: the
   flag after `--` was not dkify's.
3. **Given** `dkify --json plugin exec <name> -- <verb>`, **When** it runs, **Then** dkify's own
   output is NDJSON and the entry is started with `<verb>` alone.
4. **Given** `dkify --json plugin exec <name> -- <verb> --json`, **When** it runs, **Then** both
   hold: dkify emits NDJSON and the entry is started with `<verb> --json`.

### US2 — Every command without a `--` behaves as before (P1)

`--json` stays "accepted anywhere on the line" for dkify's own commands, and for `plugin exec`
written without a `--` (as `/dk-analyze` writes it for jev).

**Why this priority**: the flag's free placement is relied on by every skill and script.

**Independent test**: the existing suite, and `plugin exec <name> <verb> --json` with no `--`.

**Acceptance scenarios**:

1. **Given** `dkify plugin exec <name> <verb> --json` (no `--`), **When** it runs, **Then** dkify
   takes the flag as today: its output is NDJSON and the entry is started with `<verb>`.
2. **Given** any other dkify command with `--json` before, between or after its arguments,
   **When** it runs, **Then** it behaves as today.

### Edge cases

- `--` with nothing after it: the entry is started with no arguments.
- A second `--` after the first: it belongs to the plugin and is passed on.
- A command that takes no `--`: nothing changes, because nothing follows a `--`.

## Requirements

### Functional requirements

- **FR-001**: `dkify plugin exec <name> -- <args>` MUST start the plugin's entry with exactly the
  arguments after the first `--`, in order, `--json` included. *(US1)*
- **FR-002**: A `--json` after the first `--` MUST NOT switch dkify's own output to NDJSON. *(US1)*
- **FR-003**: A `--json` before the first `--`, or on a line with no `--`, MUST keep its meaning:
  dkify's own output is NDJSON, and the flag is not passed on. *(US1, US2)*
- **FR-004**: The core line budget MUST NOT be raised. *(US2)*

### Key entities

- **The separator**: the first literal `--` on dkify's command line. What follows it is written
  for the command dkify starts, not for dkify.

## Success criteria

- **SC-001**: A test that runs `plugin exec … -- … --json` fails on `main` and passes on the branch.
- **SC-002**: dkify's full test suite passes, the timing tests among it.
- **SC-003**: dk-harnesses' end-to-end test of the plane plugin passes with a dkify built from
  the branch, and the plugin answers there with its `dk.cli-result.v1` envelope.

## Assumptions

- The rule is the usual one for a `--`: what follows is not the caller's. It is applied to the
  whole command line, not to `plugin exec` alone, because no dkify command reads a `--json` after
  a `--` on purpose (the passthrough commands `connect`, `disconnect` and `ops` take no `--`).
- No version bump (`AGENTS.md`: only when asked). dk-harnesses pins dkify by tag, so it sees the
  fix when its pin moves; its test reads both answer forms meanwhile.

## Clarifications

### Session 2026-10-10 (answered from the code and its help text)

- Q: Is taking `--json` after `--` deliberate? → A: No (source: `dkify plugin exec --help`:
  "arguments after --, passed to the entry"; the comment in `cli.main` explains the stripping by
  argparse's subparser defaults, not by plugins) — the help text states the contract.
- Q: Does `plugin exec <name> <verb> --json` without `--` change? → A: No (source: assumption) —
  `/dk-analyze` writes it that way for jev, and changing it is a wider decision than this fix.
