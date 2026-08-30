
## Overview

You are emitting the pack's **cross-pack feed**. Other harnesses read `facts.json` rather than
importing this pack; this command is what keeps it current.

Read `.dk/packs/ops/memory/principles.md`. **Simple, complete, senior.**

## Process

1. Run `.dk/.venv/bin/python -m ops facts`. It writes `.dk/packs/ops/facts.json` on the same
   envelope every pack uses — a `generated` stamp and a `figures` table.
2. Report what changed since the previous emission, if anything.
3. Do not hand-edit `facts.json`. It is derived; the ledgers are the source.

## Output

```
facts.json written — <n> figures, generated <timestamp>
Changed since last: <list, or "nothing">
```

## Rules

Every figure must trace to a committed ledger row. If a figure cannot be derived, omit it — a
reader can tell an absent figure from a wrong one, and `dk_runtime.facts` refuses a ledger that
is present but empty precisely so a missing feed cannot read as a fresh one.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input

$ARGUMENTS

Ignored.
