
## Overview

You are performing the pack's **one-time setup**. Build the runtime and get the three ledgers
ready to be filled in by a human.

Read `.dk/packs/ops/memory/principles.md`. **Simple, complete, senior.**

## Process

1. `bash .dk/scripts/bash/setup-runtime.sh` — builds `.dk/.venv` and installs the runtime.
2. Confirm it imports: `.dk/.venv/bin/python -m ops entities`. Empty ledgers are the expected
   state on a new project.
3. Read the comment block at the top of each file in `.dk/packs/ops/ledgers/`. They state which
   columns mean what, and — importantly — which columns are deliberately absent.
4. Fill in `config.yaml`: `company.legal_names`, and `windows.expiring_days` if 90 is wrong for
   you (it must be longer than your longest contractual notice period, or `/ops-renewals` will
   surface a renewal only after the chance to cancel it has passed).

## Output

```
ops ready — entities <n>, insurance <n>, vendors <n>
Expiring window: <d> days
```

## Rules

**Never put a secret or a tax identifier in a ledger.** These files are committed. No EIN, no
policy numbers, no account numbers, nothing personal about an employee beyond the fact that a
document exists. A column that exists is a column somebody will eventually fill in.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input

$ARGUMENTS

Ignored — setup takes no arguments.
