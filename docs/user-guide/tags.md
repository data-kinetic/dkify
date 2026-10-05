# Principle tags

A tag is a constraint this project enforces **and can prove it enforces**.

`.dk/memory/tags.md` has always opened with: *"One tag per constraint. If you can't write
a test for it, it's not a tag — it's a guideline."* That is now a validator: **a tag that
declares no runnable check is refused at load.** Guidelines go in the constitution.

## Writing one

```yaml
# .dk/tags.yaml
tags:
  - id: NOLOG
    title: No secrets, tokens, or credentials in logs
    severity: error            # error | warn | info
    active: true
    scope:
      include: ["src/**/*.py", "src/**/*.ts"]
      exclude: ["**/tests/**"]
    enforce:
      - kind: grep
        pattern: '(?i)\b(log|logger|logging|console|print)\b\s*[\.\(][^)\n]*(?:(?<!\w)(api_key|apikey|secret|password|token|authorization|bearer)\b\s*[\)\],}\.\[=+]|["''](api_key|apikey|secret|password|token|authorization|bearer)["'']\s*[\]\)])'
        must: absent
        message: "a credential-shaped identifier appears inside a log call"
    guidance: |
      Redact before logging. Log an identifier, never the credential itself.
```

`kind` is `grep`, `command`, `pytest`, `file_exists`, or `manual`.

`manual` is a placeholder carrying prose nobody has turned into a check yet. It reports
**skip**, never pass, so migration debt stays countable.

`grep` patterns are matched **line by line**. A line that is a deliberate exception names
the tag it is excepting itself from, with the reason, on the same line:

```python
print(credential.token)  # dk:allow NOLOG stdout is the output; redirection is the contract
```

The marker names the tag, so an allowance for one constraint never covers another, and a
reviewer reads the reason where the exception is made. Excluding the file from the scope
would drop everything else in it from the check.

Globs span directory boundaries the way the idiom means everywhere else: `src/**/*.py`
matches `src/a.py` *and* `src/deep/b.py`. `fnmatch` gets both of those wrong, and a scope
that silently matches nothing produces a tag whose checks never run and which therefore
always passes.

## Running them

```bash
dkify tag check                       # every active tag, whole tree
dkify tag check --changed             # only what git reports as changed
dkify tag check --lint                # how many checks are still placeholders
dkify tag list                        # the catalogue
```

Bound at four points:

| | |
|---|---|
| **CI** | `dkify tag check --severity error` in the generated workflow |
| **agent hook** | `PostToolUse`, scoped to `--changed` |
| **pre-commit** | `dkify init --hooks` |
| **distributor** | as a gate alongside lint and tests |

The `PostToolUse` hook is a **per-change** gate. `plan-before-edit.sh` passes if *any*
plan file exists anywhere, so it passes forever once `/dk-specify` has run — for every
file, in every feature — and it does not match `Bash`, so `sed -i` walks past it.

## The human view

`.dk/memory/tags.md` is **generated** from `.dk/tags.yaml`:

```bash
dkify tag render        # rewrites tags.md, then refreshes every agent's context file
```

Chained, because the generated context block renders the active-tag table out of
`tags.md` — stopping at `tags.md` would update the file nobody reads and not the five
files every agent reads first.

## Migrating

```bash
dkify tag migrate       # the old markdown table into tags.yaml
dkify tag check --lint  # how much of it is still prose
```

Every migrated check lands as `manual`, carrying the prose that used to sit in the
Enforcement column. Promoting *"Grep log statements for key patterns"* to a passing tag
would be the same lie the column already told, with a green tick beside it.

## Efficiency budgets

A separate namespace, for what the **harness** spends rather than how the code looks.

```yaml
budgets:
  - {id: SPEND,  enforcement: hard,   limits: {usd_per_run: 5.00, usd_per_day: 200.00}}
  - {id: MDLFL,  enforcement: hard,   routing: {docs: {max_tier: cheap}, code: {min_tier: mid}}}
  - {id: PARLL,  enforcement: hard,   limits: {max_workers: 4}}
  - {id: CTXBG,  enforcement: scored, limits: {max_files_read_per_task: 25}}
  - {id: REREAD, enforcement: scored}
```

**`enforcement` is stated per budget, and the split is honest.**

- **hard** — refused at the point of spending. `SPEND` checks accumulated ledger cost
  before a run; `MDLFL` errors on a `[model:]` marker that breaks a tier ceiling; `PARLL`
  is read by the swarm's wave sizing.
- **scored** — measured after the run by `dkify tag score <run-id>` (`--json` for a
  script). The count comes from the agent's own record of its tool calls, because the
  ledger's transcript records the run's lifecycle and not its calls. `CTXBG` counts
  distinct files read. `REREAD` counts reads of a file and range the run had already
  read, so reading a large file in chunks is not a re-read. Only the main conversation
  counts: a subagent has its own context.

  | run | source | result |
  |---|---|---|
  | claude, headless | Claude Code's session log, `$CLAUDE_CONFIG_DIR/projects/*/<session-id>.jsonl` (default `~/.claude`), entries inside the run's start and end | measured |
  | dkd | `.dk/telemetry/runs/<run-id>.transcript.jsonl` | measured |
  | codex | none: it reads through shell commands | unmeasured |
  | goose | its own session database, which dkify does not read | unmeasured |
  | interactive (`dkify implement begin`) | none: dkify did not launch the session | unmeasured |

  An unmeasured run exits 2 and says why, and every count is `null`, never 0. That
  includes a Claude run whose session log Claude Code has since deleted
  (`cleanupPeriodDays`). Nothing is copied: the score keeps counts, and the readers keep
  only tool names, read paths and line ranges.

  A file read through a shell command (`cat`, `sed -n` in `Bash`, dkd's `run_bash`) is
  not counted, because its path is inside a command line. The score counts those
  commands as `shell_calls`, and while there are any it is a lower bound
  (`lower_bound: true`, and a line saying so). A breach is still a breach. A clean score
  means only that the run stayed under the budget with its `Read` calls.

You cannot hard-block a model mid-turn from a config file. Claiming otherwise would repeat
exactly the mistake the old Enforcement column made.
