# Scope — what belongs in .dk/packs/ops, and what belongs to another pack

Written down because the boundary is the reason this pack exists separately, and a boundary
nobody can read is a boundary that moves. When a new record type turns up, this is the page
that decides where it goes.

## In scope

| Domain | What we hold | Where |
|---|---|---|
| Corporate | Entities, jurisdictions, formation documents, registered agents, annual reports, franchise tax | `ledgers/entities.csv` |
| Insurance | Policies, carriers, limits, deductibles, premiums, effective and expiry dates, what obliges us to carry each one | `ledgers/insurance.csv` |
| Vendors | Contracted suppliers, annual cost, term, renewal notice, auto-renew, DPA status | `ledgers/vendors.csv` |
| HR | Offer letters, contractor agreements, handbook and policy acknowledgements | not yet curated — see below |

## Not in scope

**Board governance → `.dk/packs/board`.** The operating review, the deck, resolutions, minutes,
OKRs. The test is whether the board *decided* it: a decision is board, an obligation is ops.

The one case that reads like an exception and is not: **D&O insurance**. The policy is an
insurance record — it has a carrier, a limit, a premium and an expiry date, exactly like the
general liability line beside it — and it lives in `ledgers/insurance.csv`. What the board
does while covered by it is `.dk/packs/board`'s.

**Equity → `.dk/packs/cap`.** Cap table, SAFEs, option grants, the pool. An option grant is an
equity instrument even though it arrives as an HR document; the signed paper may be tracked
here one day, the shares never.

**Money → `.dk/packs/cf`.** Bank activity, spend, burn, runway, and payroll cost. This matters most
for HR, which is why `config.yaml` says it explicitly: the ops pack tracks the *documents*,
not the dollars. `.dk/packs/cf` reconciles payroll against the bank, and a second annual-comp
number sitting in an ops ledger would be a second source of truth for the same money — which
is exactly how three reports came to disagree about the same month before `.dk/packs/cf/exclusions`
existed.

**Vendor invoices and payments → `.dk/packs/cf`.** The vendor *contract* is ops; what was actually
paid against it is bank data. `vendors.csv` carries an annualised contract cost, which is a
term of the agreement and not a statement about cash out the door. If the two ever need to be
reconciled — contracted spend against paid spend — that reconciliation is a report joining
the two packs, not a column in either.

## HR: why there is no ledger yet

HR is in scope and has no CSV. That is a gap, not a decision, and it is recorded here rather
than papered over with an empty file — an empty `hr.csv` would be read by `ops facts` as a
register with no rows, and the pack would then have to warn about a file nobody asked for.

The shape it will take when it is curated: one row per *document*, not per person —
`person_ref, document_type, signed_on, countersigned, location, note` — with no compensation,
no personal contact details and no identifiers. The register answers "is this document signed
and where is it", which is the diligence question. Anything more is PII in a committed file.
