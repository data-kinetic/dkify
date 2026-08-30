# Process — `/ops.facts` (emit the ops ledger)

Rebuild `.dk/packs/ops/facts.json` from the curated CSVs and commit it. This is the pack's published
feed: the figures any other report in this repo may quote.

## Prerequisites

- The three ledgers exist and parse: `ops vendors`, `ops insurance`, `ops entities` all
  return 0. An unreadable ledger stops the build — that is deliberate, and the message names
  the file, the row and the cell.

## Steps

1. `PYTHONPATH=.dk/packs/ops/runtime:.dk/runtime-base:.dk/shared \`
   `  .dk/.venv/bin/python -m ops facts`
2. Read the warnings it prints. Each one is something the ledger could not say:
   - a register with no rows (no figures were emitted for it);
   - a register still holding example rows (its figures went out as `ASSUMPTION`);
   - active vendors with no `annual_cost_usd` (the spend figure is a floor, not a total);
   - active policies with no `annual_premium_usd` (likewise for the premium figure);
   - no active row priced at all (the total was not emitted — a `$0` there would say the
     active vendors or policies cost nothing, and nothing was skipped to arrive at it);
   - active policies with no `expiry_date` (they can never appear in the renewal window);
   - active policies with no `required_by` (nobody can say what obliges us to carry them).
3. `ops show` — reads the file back through `dk_runtime.facts`, which is the same call
   another pack would make. If the envelope is wrong, it fails here rather than in somebody
   else's report.
4. Commit `.dk/packs/ops/facts.json` alongside whatever ledger edit produced it. The two belong in
   one commit: a ledger change without the regenerated feed leaves the published figures
   describing the previous state of the register.

## Guardrails

- **Never hand-edit `facts.json`.** It is whole-file overwritten from the ledgers, so an edit
  survives exactly until the next run and disagrees with its own source in the meantime.
- **Do not "fix" a warning by making the ledger say something you have not checked.** An
  unpriced vendor is unpriced; a policy whose expiry nobody knows has no expiry date. Both
  are more useful in the report than a plausible number.
- `--today YYYY-MM-DD` pins both the renewal windows and the `generated` stamp, for
  reproducing a dated report. Do not use it to make a stale ledger look fresh — the reader
  warns past `facts.max_age_days` (30) precisely so that cannot be done quietly.
