# Decisions — 012-one-routing-decision

| ID | Decision | Status |
|---|---|---|
| D401 | There is **one decision function** already: `routing.py:328 project_decision()`. This spec consolidates onto it; it does not introduce a router. The earlier "three routers" reading was wrong and is corrected in [context](context.md). | locked |
| D402 | `distributor.py` stays a control surface. Bootstrap, price staleness and `run --estimate` are not routing and are not in scope. | locked |
| D403 | **The `[model:alias]` marker stops being a transport.** `allocate` writes a routing *recommendation* to the store, keyed by `(feature, task_id)`. The marker survives in `tasks.md` as a **human override** — an input read once, exactly like a hand-ticked checkbox in 009's model. | locked |
| D404 | **One ranker.** `allocator.rules` becomes candidate *constraints* fed to `select()`, not a pre-baked alias. `resolve()`, `build_table()`, `budget.py` and `escalation.py` fold into `routing.py`, which already has shadow mode, hashed evidence and a reason string. | locked |
| D405 | The two `_MODEL_RE` copies are **duplicated by necessity**, not by accident: the scaffold does not declare dkify and defers every dkify import so it runs standalone. They are pinned together by test until D403 removes the second reader. Do not "fix" this by adding a hard dependency. | locked |
| D406 | `dk.review` is **not renamed in this spec.** It is an internal pseudo-command, consistently dotted, and `pipeline/reviewer.py:232` compares it against persisted ledger rows — a rename changes how historical runs read. It is recorded as a hazard for [010](../../010-runtime-split/)'s A-INV, which must not normalize that path without handling it. | locked |
| D407 | Sequenced **after [009](../../009-config-state-authority/) Phase 5**. D403 is the same write-through mechanism; building it twice is the mistake. | locked |
| D408 | The vendored runtime is reconsidered only **after** D404 lands. If dkd no longer owns ranking, scoring, budget or escalation, what remains is provider clients and the agent loop — a much smaller thing to vendor. Deciding that now would be deciding it blind. | locked |
| D409 | No behaviour change ships in shadow mode's default. `routing.py` defaults to `shadow` today and keeps doing so; consolidation must not quietly promote routing to `active`. | locked |
