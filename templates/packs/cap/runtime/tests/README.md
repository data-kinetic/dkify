# cap — test suite

What ships here is the **engine's** suite: SAFE and note conversion, the option-pool shuffle,
priced-round pricing, secondary transfers, and the coverage gaps a mutation sweep found in the
original TypeScript tests.

Two suites from the deployment this was ported out of are deliberately **not** here:

* `test_safe_reconciliation.py` — asserted that one company's SAFE principal agreed across its
  scenario, its financing register and its investor roster. That is an audit of a particular
  set of books, and it names the investors in them.
* `test_scenarios.py` — built all ten of that company's committed scenarios and checked the
  ownership its memos quote.

Both are worth having; both belong to the project, not the template. Write your own versions
against your own scenarios — `/cap.reconcile` describes the shape, and it refuses rather than
passing when the reconciliation targets in `config.yaml` are unset.
