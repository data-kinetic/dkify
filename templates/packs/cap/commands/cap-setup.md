
## Overview

You are performing the pack's **one-time setup**. Build the shared runtime, confirm the engine
imports, and check that the scenario store has something in it.

Read `.dk/packs/cap/memory/principles.md`. **Simple, complete, senior.**

## Process

1. Build the one interpreter every pack runs under:
   `bash .dk/scripts/bash/setup-runtime.sh`
   It creates `.dk/.venv` and installs `dk_runtime` plus every pack runtime found on disk.
   Re-running it is safe.
2. Confirm the engine imports: `.dk/.venv/bin/python -m cap scenarios`.
   An empty list is fine on a new project — the shipped `baseline.json` is a worked example,
   not anybody's cap table.
3. Open `.dk/packs/cap/config.yaml` and fill in:
   - `company.raise_entity` — the entity that issues the shares
   - `system_of_record.name` — Eqvista, Carta, or wherever the authoritative record lives
   - `reconciles_against.expected_safe_total` / `expected_safe_instruments` — what your executed
     documents actually add up to. Type these in from the paperwork; do NOT compute them from
     the scenario, or the reconciliation is checking the arithmetic against itself.
4. Replace `scenarios/baseline.json` with your real opening position.

## Output

```
cap ready — <n> scenario(s), canonical = <id>
System of record: <name> (read-only)
Reconciliation targets: <set | NOT SET — cap-reconcile will refuse>
```

Stop and say so if the runtime does not import. Do not proceed to `/cap-run` on a broken
install — a cap table computed by an interpreter that is missing part of the engine is worse
than no cap table.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input

$ARGUMENTS

Ignored — setup takes no arguments.
