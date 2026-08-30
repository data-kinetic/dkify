# ops — principles

**Simple, complete, senior.** Plus four this pack lives or dies by.

## 1. Human-curated in, aggregated out

The ledgers are CSV somebody typed and committed. There is no connector, no API, no scrape —
and there should not be one. The moment a legal or insurance figure comes from somewhere other
than a committed row, the provenance story this pack rests on stops being true.

## 2. No secrets, no tax identifiers, no PII

These files are committed. Deliberately absent: EIN and any other tax identifier, policy
numbers, account numbers, certificate numbers, and anything personal about an employee or
contractor beyond the fact that a signed document exists. A column that exists is a column
somebody will eventually fill in.

## 3. A malformed ledger stops the report

An unreadable row raises, naming the file, the row and the cell. It does not yield an empty
answer that reads like a real one — "no vendors expiring" and "the vendor ledger would not
parse" must never look the same to a reader.

## 4. The window is longer than the longest notice period

`windows.expiring_days` exists to surface a renewal while there is still time to cancel it. Set
shorter than your longest contractual notice and the report will faithfully tell you about a
contract you can no longer get out of.

## Scope

In: entities and filings, insurance, vendors and contracts, HR documents.
Out: board governance (that is `board`), equity (that is `cap`), and money — payroll cost,
burn and runway are reconciled against the bank by `cf`. Two sources for the same dollars is
how two reports come to disagree about the same month.
