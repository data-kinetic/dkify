# Decisions — 012-one-routing-decision

| ID | Decision | Status |
|---|---|---|
| D401 | There is **one decision function** already: `routing.py:328 project_decision()`. This spec consolidates onto it; it does not introduce a router. The earlier "three routers" reading was wrong and is corrected in [context](context.md). | locked |
| D402 | `distributor.py` stays a control surface. Bootstrap, price staleness and `run --estimate` are not routing and are not in scope. | locked |
| D403 | **The `[model:alias]` marker stops being a transport.** `allocate` writes a routing *recommendation* to the store, keyed by `(feature, task_id)`. The marker survives in `tasks.md` as a **human override** — an input read once, exactly like a hand-ticked checkbox in 009's model. | locked |
| D404 | **One ranker.** `allocator.rules` becomes candidate *constraints* fed to `select()`, not a pre-baked alias. `resolve()`, `build_table()`, `budget.py` and `escalation.py` fold into `routing.py`, which already has shadow mode, hashed evidence and a reason string. | locked |
| D405 | The two `_MODEL_RE` copies are **duplicated by necessity**, not by accident: the scaffold does not declare dkify and defers every dkify import so it runs standalone. They are pinned together by test until D403 removes the second reader. Do not "fix" this by adding a hard dependency. | locked |
| D406 | `dk.review` is **not renamed in this spec** — and it did not need to be. The hazard was fixed at the comparison instead: `routing.py` now normalizes the incoming command once and writes every membership test in the canonical dashed form, so both spellings classify identically and the persisted id is untouched. Fixing it also exposed a live bug beside it — `removeprefix("dk.")` stripped only the dotted prefix, so after 2.5.1 every dashed command produced `kind="dk-plan"` rather than `"plan"`, and only `dk.review` came out right, for the same accidental reason. See the note below. | **resolved** |
| D407 | Sequenced **after [009](../../009-config-state-authority/) Phase 5**. D403 is the same write-through mechanism; building it twice is the mistake. | locked |
| D408 | The vendored runtime is reconsidered only **after** D404 lands. If dkd no longer owns ranking, scoring, budget or escalation, what remains is provider clients and the agent loop — a much smaller thing to vendor. Deciding that now would be deciding it blind. | locked |
| D409 | No behaviour change ships in shadow mode's default. `routing.py` defaults to `shadow` today and keeps doing so; consolidation must not quietly promote routing to `active`. | locked |


---

## D406, resolved 2026-09-19

`routing.py:134-135` read:

```python
complex_work = high_risk or command in {"dk-plan", "dk-analyze", "dk-specify", "dk.review"} or len(paths) > 5
kind = "docs" if "[docs]" in arguments else ("code" if command == "dk-implement" else command.removeprefix("dk."))
```

Two defects, one cause.

**The hazard.** Three dashed catalog ids and one dotted pseudo-command in one membership
test. It worked only because `dk.review` is dotted everywhere. Normalizing ids upstream —
what [010](../../010-runtime-split/)'s A-INV proposes for the executor — would have
silently classified every review as not-complex, and complexity sets the tier floor at
`select()` (`routing.py:189`).

**The live bug beside it.** `removeprefix("dk.")` strips only the *dotted* prefix. After
the 2.5.1 rename every catalog command is dashed, so `dk-plan` produced `kind="dk-plan"`
instead of `"plan"`, `dk-tasks` gave `"dk-tasks"`, and so on. `dk.review` was the only id
that still came out right — for the same accidental reason the hazard worked.

**Fixed at the comparison, not the identifier.** `_canonical()` normalizes the incoming
command once, non-raising, and every set below is written in canonical dashed form. Both
spellings now classify identically. `dk.review` stays dotted on the wire and in the
ledger, so `pipeline/reviewer.py:232` keeps matching persisted rows — which is why D406
said not to rename it, and why renaming was never the fix.

**Deliberately not changed:** the evidence digest still hashes the command as given, so
`dk.plan` and `dk-plan` produce different digests for the same work. That digest keys the
evidence cache and is recorded on decisions; canonicalizing it would give the same work a
different evidence id than its own history. It belongs with
[009](../../009-config-state-authority/)'s config work, not a spelling fix.
