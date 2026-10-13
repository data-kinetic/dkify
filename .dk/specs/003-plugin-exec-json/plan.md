# Implementation plan: `plugin exec` leaves what follows `--` to the plugin

**Feature**: `003-plugin-exec-json`   **Spec**: `spec.md`   **Date**: 2026-10-10

## Summary

`cli.main` computes `json_mode` from, and strips `--json` out of, the whole command line. It will
do both only up to the first literal `--` and leave the rest as written. `plugin exec` already
passes everything after the `--` to the entry, so nothing else changes. One unit test drives
`cli.main` with the entry's start recorded; the black-box proof is dk-harnesses' end-to-end test.

## Technical context

| | |
|---|---|
| Language / version | Python 3.14 (`.python-version`), stdlib only |
| Primary dependencies | none added |
| Storage | N/A |
| Testing | pytest; `tests/unit/test_harness_plugin.py` holds the `plugin exec` tests |
| Target platform | the dkify CLI |
| Performance goals | `dkify --version` < 60 ms and hooks < 80 ms are untouched: both return before this code |
| Constraints | `CORE_LINES` is not raised: the change is net +1 line in `cli.py` |

No unknowns.

## Principles check

- **Plan before code**: this plan; one task.
- **Verify before done**: the test fails on `main` first.
- **Small, reviewable changes**: one task, one commit, one PR.
- **Say what you could not do**: `plugin exec` without a `--` is left as it is, on purpose.
- **Leave the tree clean**: no file moves.

## Project structure

```
src/dkify/cli.py                    main(): --json is dkify's only before the first `--`
tests/unit/test_harness_plugin.py   the four command lines of the spec, through cli.main
capabilities.toml                   the new test in the plugins-harness row
```

## Design

### Components

- **`cli.main`** — today:

  ```python
  json_mode = "--json" in argv
  argv = [a for a in argv if a != "--json"]
  ```

  becomes:

  ```python
  cut = argv.index("--") if "--" in argv else len(argv)  # what follows `--` is the plugin's
  json_mode = "--json" in argv[:cut]
  argv = [a for a in argv[:cut] if a != "--json"] + argv[cut:]
  ```

  `plugin.py` already drops the leading `--` of `args.args` and hands the rest to
  `install.plugin_exec`.

### Data model

N/A.

### Interfaces

`dkify plugin exec <name> -- <args>`: `<args>` reach the entry unchanged. No other interface
changes.

### Error handling

N/A — no new failure mode.

## Testing strategy

| Requirement | Test | Gate |
|---|---|---|
| FR-001, FR-002, FR-003, SC-001 | `tests/unit/test_harness_plugin.py::test_plugin_exec_leaves_what_follows_the_separator_to_the_plugin` (parametrized: after `--`; before `--`; both; no `--`): `cli.main` with `install.plugin_exec` recording its arguments and `emit.JSON` read back | pytest |
| FR-003, SC-002 | the existing suite: every command that takes `--json` anywhere | pytest, CI `test` |
| FR-004 | `tests/acceptance/test_budgets.py::test_core_line_budget` | pytest |
| SC-003 | dk-harnesses `plugins/plane/runtime/tests/stage/test_entry.py`, run by hand with `DKPLANE_E2E_DKIFY` naming this branch's dkify | recorded in the PR |

## Rollout

None. The fix reaches a consumer when its dkify pin moves.

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| D007 | What follows the first `--` on dkify's command line is not dkify's: `--json` there is passed on, and does not switch dkify to NDJSON | `plugin exec --help` already says so; a plugin's envelope was unreachable through dkify | A rule for `plugin exec` alone (a second, special case of the same idea); also passing on a `--json` written without `--` (changes what `/dk-analyze` relies on) |

## Risks

- **A script that wrote `--json` after `--` to get dkify's NDJSON** now gets the plugin's JSON
  instead. No such use is in dkify's commands, tests or docs; `dkify --json plugin exec …` remains.
