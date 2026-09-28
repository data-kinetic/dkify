# API Contract: `dk.app-harness-cli.v1` (the harness CLI)

## Purpose

A harness CLI implements this contract when it lives in the app's own environment. dkify calls the CLI only from `dkify harness verify`, never during rendering (FR-015). The contract is published as `schemas/dk.app-harness-cli.v1.json`, which covers the describe document.

## Authentication & Authorization

There is none. The CLI runs locally as the user who runs verify, with its working directory at the repository root.

## Endpoints

### `<cli.command...> --describe --json`

- **Invocation**: `subprocess.run(argv + ["--describe", "--json"], cwd=<repo root>, stdin=DEVNULL, timeout=60)` (FR-027).
- **Environment**: the caller's environment, minus dkify's own virtualenv. `VIRTUAL_ENV` is removed when it points at `.dk/.venv`, and that venv's `bin` is removed from `PATH`.
- **Stdout** (the only output parsed):

```json
{
  "contract": "dk.app-harness-cli.v1",
  "commands": [
    {"name": "catalog lint", "description": "Lint a dataset's catalog entry"},
    {"name": "onboard"}
  ]
}
```

| Key | Type | Rule |
|---|---|---|
| `contract` | string | Must be the constant `dk.app-harness-cli.v1`. |
| `commands` | object[] | Required. It may be empty. |
| `commands[].name` | string | Space-separated words, each matching `^[a-z][a-z0-9-]*$`. |
| `commands[].description` | string | Optional. |
| any other key | any | Allowed and ignored, at either level. |

- **Exit codes**:

| Code | Meaning |
|---|---|
| 0 | success |
| 1 | the operation failed |
| 2 | usage error |
| 3 | an unmet precondition or an environment problem |

- **Failure handling in verify**: check (d) fails, and the report includes the exit code and the start of stderr (redacted), when any of these happens:
  - the process cannot start;
  - it exceeds the timeout, in which case it is killed;
  - it exits non-zero;
  - it prints output that is not JSON;
  - its output does not match the contract.

## Invariants

- dkify never imports the CLI's code and never runs it with dkify's interpreter.
- Verify is the only caller. `init`, `upgrade` and `upgrade --check` never start the CLI.

## Tags

`[VERSN]` `[NOLOG]`
