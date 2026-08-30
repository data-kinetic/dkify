# Decisions

<!-- Next ID: R001 -->

> Durable record of reconciliation decisions — where the bank disagreed with the
> documents/engine, and how it was resolved. Written by `/cf.reconcile` and `/cf.validate`.
> One entry per decision; cite the Plaid `transaction_id` for every bank-derived figure.

<!--
Template for a decision entry:

## R0xx — <one-line conclusion> (YYYY-MM-DD)

**Source:** <which bank statements / Plaid items / accounts this rests on>.

**Findings:**
- <bank-confirmed fact, citing the Plaid transaction_id or statement TRN>
- <conflict between the documents/roster and the bank, and the evidence>

**Conclusion:** <what is now true>. **Proposed upstream correction (not yet applied):**
<the change to suggest to the source-of-truth artifacts>. Confirm with <party> before relying on it.
-->

_None yet — `/cf.reconcile` and `/cf.validate` append entries here._
