# Contract: what this feature adds to the command surface

No `dkify` command changes. `dkify ground status` is v3.9's (`ground.py:51-65`): exit 0, or 1 with a stale fact, 2 for an unknown area, 3 with no `.dk/ground/`.

## The guidance (held by `tests/unit/test_ground_guidance.py`)

| Body | Must contain |
|---|---|
| `share/commands/dk-specify.md` | `dkify --json ground status`, what exit 3 means, `.dk/ground/<area>.md`, `dkify path templates/ground.md`, `stale`, `unverifiable` |
| `share/commands/dk-plan.md` | `dkify --json ground status`, `.dk/ground/<area>.md`, `dkify path templates/ground.md`, `stale`, `unverifiable` |
| `share/commands/dk-auto.md` | step 1: `dkify --json ground status`; step 6, the line with `git add .dk/specs/<feature>/`: `.dk/memory/decisions.md` and `.dk/ground/` |
| `share/templates/intent.md` | `.dk/ground/` |
| `share/templates/ground.md` (new) | `[src:`, `[probe:`, `git merge-base`, `dkify ground status` |

`/dk-auto`'s step 6 stages `.dk/ground/` only when the run wrote notes: `git add` refuses a path that matches nothing (`fatal: pathspec '.dk/ground/' did not match any files`, exit 128).

## Codex (`share/hooks/codex-dkify.rules`)

```
prefix_rule(pattern = ["dkify", "ground", "status"], decision = "allow", justification = "dkify: grounding notes report (read-only)")
prefix_rule(pattern = ["dkify", "--json", "ground", "status"], decision = "allow", justification = "dkify: grounding notes report (read-only)")
```

No rule for `dkify model`, because `init` and `render` write.

## `scripts/ground_cost.py`

Repository-only, run from the measured project's root with this checkout's environment:

```
uv run --frozen --project <dkify checkout> python <dkify checkout>/scripts/ground_cost.py \
    --session <agent session id> --feature <NNN-name> [--recompute] [--json]
```

| Exit | Meaning |
|---|---|
| 0 | measured; one `ground.usage` record appended (or already there) |
| 1 | unmeasured; the record is appended with its reason |
| 2 | bad input: no dkify project here, a session id that is not `[A-Za-z0-9_-]+`, an empty feature; nothing written |

- **Window**:
  - **start**: the time of the session main file's first prompt, a `type: user` line whose `message.content` is a string, or a list with a `text` block and no `tool_result`.
  - **end**: the time of the first `tool_use`, in the main file or a subagent file, that writes `.dk/specs/<feature>/spec.md`. That is `Write`, `Edit` or `MultiEdit` whose `input.file_path` ends in that path, or a shell call whose `dkify.hooks.shell_targets()` names it.
- **Tokens**: `dkify.usage.usage()` per file, the main file with `main=True` and subagent files with `main=False`, summed per bucket; a bucket is null when any part is null.
- **Once**: a record already in the run log for the same feature and session is not appended again; `--recompute` appends the next revision.
- **Human output**: `<feature> grounding cost: <total> input (<uncached> uncached), <completion> output` or `<feature> grounding cost: unmeasured (<reason>)`.
- **`--json`**: the record as one JSON line.
- **Privacy**: as `dkify usage` (`usage.py:8`), no path, command or text from a transcript enters the record or the output.
