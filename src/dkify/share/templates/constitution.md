# Data Kinetic Constitution

schema: dk.constitution.v1
version: 2026.10.1

The engineering law every task is held to. A principle without a mechanical check is advice: each one here is
bound to Consolidated Tag Dictionary tags (checks dkify ships with tested `control/` and `violation/` fixtures,
`dkify tag check --self-test`) or to the gate that enforces it. Edit this file for your machine
(`~/.dk/constitution.md`, installed once by `dkify setup` and never overwritten) or for one repo
(`.dk/memory/constitution.md`, which wins). Impact Scores (0–100) are computed by `dkify constitution show
--scores` from run records — prevention 40%, detection 25%, first-pass and token lift 20%, low bypass and friction
15% — and from DK-OS fleet scores when the repo is connected; they are never written here.

## Principles

### C-01 — Plan and scope before code
Every multi-step change has a plan and declares the files it touches in tasks.md; an undeclared write is blocked
before it reaches disk.
**Gate**: plan-gate and the task scope check
**Scope**: all

### C-02 — Self-cleaning memory hygiene
Agent memory stays within its line budgets and holds no resolved blocker, no repeated heading and no path that is
gone, so the next session starts from fact.
**Tag**: MEMHY
**Scope**: all

### C-03 — No secrets in code, logs or telemetry
No API key, bearer token or private key enters a tracked file, a logger call, a run bundle or a feedback draft.
**Tag**: NOLOG, SECRT
**Gate**: gate output redaction
**Scope**: all

### C-04 — Fail-closed verification and bounded rollback
A task is done only when every configured gate exits 0 on the committed tree; a red attempt rolls back to where it
began and keeps its attempt ref.
**Gate**: task verify and dkify check
**Scope**: all

### C-05 — Bounded subprocesses and fair gate budgets
Every child runs in its own session with a watchdog and takes a bounded share of the machine's gate slots; a nested
verify runs inside its parent's grant; no input is parsed by a shell.
**Tag**: NSHLL
**Gate**: process groups and the gate budget
**Scope**: all

### C-06 — Sub-80 ms hooks and quiet self-observation
Agent hooks finish inside their 80 ms budget, and dkify's own telemetry never becomes advice to the agent.
**Gate**: the hook budget and the nudge filter
**Scope**: all

### C-07 — Idempotent mutations and store-verified receipts
Every state-mutating operation carries an idempotency key and checks the store, not the receipt, before it reports
success; append-only records are never updated or deleted.
**Tag**: IDMPT, IMMUT
**Scope**: api

### C-08 — Strict boundary schema and type validation
External input, config layers and CLI contracts fail closed on unknown keys, wrong types and invalid values.
**Tag**: TYPED, ZVAL
**Gate**: typed config reads
**Scope**: python, typescript

### C-09 — Conflict-free parallelism
Parallel branches and swarm worktrees never collide on sequential counters or shared mutable state: decisions and
lessons take date-slug ids, feature numbers are checked against every ref.
**Gate**: graph check and collision-free ids
**Scope**: all

### C-10 — Aggressive version hygiene
A superseded subsystem or schema leaves core at the next minor release, with a one-command purge for what it left
on machines.
**Gate**: the core line budget and dkify clean --legacy
**Scope**: all
