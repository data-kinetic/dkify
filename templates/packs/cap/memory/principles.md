# cap — principles

**Simple, complete, senior.** Plus four this pack lives or dies by.

## 1. The registrar is the system of record; this pack is not

Eqvista, Carta, or your counsel's spreadsheet holds the authoritative record. This pack models
and reconciles against it, and never writes to it. When the two disagree, the registrar is
right and the model has a bug — say so in that order.

## 2. Every figure re-derivable from committed inputs

The engine is dependency-free arithmetic over the JSON in `scenarios/`. No network, no
database, no hidden state. Anyone — including a reviewer who does not trust the tool — can
re-run a scenario and get the same table. That property is the whole reason the engine has no
dependencies; do not add one for convenience.

## 3. Name what bound a conversion

"Converted at the cap" and "converted at the discount" are different facts about the same
instrument, and only one is true. A SAFE table that reports shares without saying which term
bound them cannot be checked by the person who negotiated it.

## 4. A reconciliation with nothing to reconcile against is not a pass

`reconciles_against.expected_*` is typed in from the executed paperwork, deliberately, rather
than computed from the same instruments it checks. A total derived from its own inputs agrees
with them every time. If the targets are not set, `/cap-reconcile` refuses rather than
reporting green.
