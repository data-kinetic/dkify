# .dk/packs/ops — bootstrap

The corporate paperwork, as three committed CSVs and a runtime that reads them.

## What it is

The entity register and its filings, the insurance programme, the vendor and contract book, and
the renewal windows across all three. Human-curated in, aggregated out.

## Getting started

```bash
/ops.setup                 # build the runtime, read the ledger headers
/ops.entities              # the register
/ops.insurance             # the programme
/ops.vendors               # the contract book
/ops.renewals              # what needs a decision, and by when
/ops.facts                 # emit the cross-pack feed
```

## Before you fill anything in

Read the comment block at the top of each ledger. They state which columns mean what, and which
are deliberately absent. **No EIN, no policy numbers, no account numbers, nothing personal about
an employee beyond the fact a document exists.** These files are committed.

## The window

`windows.expiring_days` defaults to 90. It must be longer than your longest contractual notice
period, or `/ops.renewals` will surface a renewal only after the chance to cancel it has passed.

## Scope

Not board governance (`board`), not equity (`cap`), not money (`cf`). A D&O *policy* is an
insurance record and belongs here; what the board decides while covered by it does not.
