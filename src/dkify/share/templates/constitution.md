# Constitution

schema: dk.constitution.v1
version: 1

The principles every task is held to. Each one is bound to a dictionary tag (a check dkify ships and has tested,
`dkify tag list`) or to a named gate. Edit this file for your machine (`~/.dk/constitution.md`, installed once by
`dkify setup` and never overwritten) or for one repo (`.dk/memory/constitution.md`, which wins). Impact Scores are
computed by `dkify constitution show --scores` from your run records, never written here.

## Principles

### C-01 — Memory and context files tell the truth
Memory stays within budget, holds no resolved blocker, repeats no heading and names no path that is gone, so the
next session starts from fact.
**Tag**: MEMHY
**Scope**: any stack

### C-02 — Secrets never reach a log
No token, password or auth header is passed to a logger, print or console call.
**Tag**: NOLOG
**Scope**: Python, JavaScript, TypeScript

### C-03 — No credential in source
No private key, cloud key, provider token or JWT is committed; credentials come from the environment or a secret store.
**Tag**: SECRT
**Scope**: any stack

### C-04 — No shell string execution
Children start from an argument list, so no input is parsed by a shell.
**Tag**: NSHLL
**Scope**: Python, JavaScript, TypeScript

### C-05 — Public functions are typed
Public module-level Python functions carry a return annotation.
**Tag**: TYPED
**Scope**: Python

### C-06 — Handlers validate input
Route handlers parse their input through a schema before using it.
**Tag**: ZVAL
**Scope**: web services in Python, JavaScript, TypeScript

### C-07 — Mutations are idempotent
Mutating handlers carry an idempotency key or an ON CONFLICT clause, so a retry changes nothing.
**Tag**: IDMPT
**Scope**: web services and SQL

### C-08 — History is append-only
Ledger and audit tables are never updated or deleted from; a correction is a new row.
**Tag**: IMMUT
**Scope**: SQL, Python, JavaScript, TypeScript

### C-09 — Plan before code
An edit without a plan for its task is blocked; a change of three or more steps is planned first.
**Gate**: plan-gate
**Scope**: any stack

### C-10 — Verify before done
A task is done when its gates pass, not when the agent says so; red is rolled back, never ticked.
**Gate**: task verify
**Scope**: any stack
