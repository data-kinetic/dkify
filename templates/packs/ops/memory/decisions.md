# Decisions — .dk/packs/ops

The choices behind the schema and the runtime, with the reasoning, so the next person to
disagree with one is disagreeing with an argument rather than with a habit.

## D001 · The pack is named `dk-ops-corp`, not `dk-ops`

The repo is `dk-ops` (`.dk/config.yaml` `name: dk-ops`). The `dk-<slug>` convention every
other pack follows would give this one the repo's own name, in a registry that keys on it.
`.dk/packs/cf` hit the same collision first and resolved it as `dk-ops-cf`. `-corp` rather than
`-ops` because "dk-ops-ops" says nothing and corporate records is what the pack holds. The
directory stays `.dk/packs/ops` and the slug stays `ops`; only the display name moves.

## D002 · `record_status` on every row, and it is load-bearing

The pack ships with example rows so a curator can see the shape of a vendor register before
writing one. That is only safe if an example can never be published as a fact, so the column
is read by the runtime rather than by a human: any ledger containing an `example` row has all
of its figures emitted as `ASSUMPTION`, sourced `EXAMPLE ROWS in …`, and displayed with an
`(example data)` suffix. The `EXAMPLE — ` prefix in the name column is defence in depth for
the case where a row is pasted somewhere the column does not travel with it, and a test holds
the two in agreement in both directions.

## D003 · Provenance is a property of the ledger, not of the rows behind a figure

Scoping it per figure was the first implementation and it is wrong: a register consisting
entirely of examples would publish a `CONFIRMED 0` the moment none of them happened to be
active — the most confident possible statement made out of the least real data. One example
row taints the register until it is curated.

## D004 · An empty register publishes no figures at all

`vendor_count: 0` out of a file nobody has written yet is a claim that the company has no
vendors. `ops facts` omits the figures, omits the table, and warns naming the file. This is
the same distinction `dk_runtime.facts` draws between an absent ledger and an empty one;
it has to be redrawn here because a CSV has no way to say "not yet curated".

## D005 · A blank number is `None`, never `0`

`0` is a claim that a contract is free. An active vendor with no `annual_cost_usd` is left out
of the spend sum, the figure's label says `(active, priced only)`, and a warning names the
rows. The alternative — summing what is priced and calling it the total — understates the
number by exactly the contracts nobody got round to filling in, silently.

The rule is the reader's (`_number` returns `None`, never `0`), so it holds for every money
column, and every total spending one owes the same three things: skip the row, say so in the
label, warn with the row named. `insurance_annual_premium_usd` did not, and read a blank
premium as free cover — a total is not the sum of what happens to be filled in. A curated
`0` is a different matter and is kept: a contract genuinely at no cost, or a notice period of
zero days, is an answer somebody checked, and `renewals` prints it rather than folding it in
with the blanks.

And a total over NO priced row is not a `0` either. `sum([])` is zero, so a register whose
active rows are none of them priced published `$0` at CONFIRMED with the caveat in `label` —
the one field nothing renders. A total that skipped some rows is a floor and says so; a total
that skipped every one of them is an absence, so the figure is omitted exactly as D004 omits an
empty register's, and a warning names the rows. Omitted, `dk_runtime.facts` raises for
anyone who quotes the key. A register with no ACTIVE rows at all is the other side of the line
and still publishes `$0`: nothing was skipped, and the `vendor_count: 0` beside it says what
the zero is standing on.

Non-finite is not a number either. `float()` accepts `nan` and `inf`; `json.dumps` writes
them back out as bare `NaN` / `Infinity` tokens, so one such cell makes `.dk/packs/ops/facts.json`
unparseable to any strict reader — in somebody else's report, not here. The reader refuses
them at the row.

## D006 · Only the columns the runtime branches on are enumerated

`status`, `record_status`, `auto_renew` and `good_standing` are validated against a fixed set,
because a typo in one silently subtracts a row from every count that reads it. `category`,
`policy_type` and `entity_type` are not, because rejecting a legitimate new vendor category
would be the reader inventing a policy it has no standing to have. Case and surrounding
whitespace are forgiven everywhere — a spreadsheet adds both — but `activ` is a real
ambiguity and is refused.

## D007 · No secrets and no PII in the ledgers

These files are committed. There is no column for an EIN, a state file number, a policy
number, an account number, or anything personal beyond the existence of a signed document.
A policy number plus a carrier name is enough to phone a broker with, and the ledger does not
need it: the certificate is what a counterparty asks for, and that lives with the broker. A
test asserts the banned column names never appear in a shipped header, because the failure
mode is not someone deciding to add one — it is someone adding a column that looks harmless
and then filling it in six months later.

## D008 · `quoted` is an insurance status, distinct from `pending`

A quote is a real thing to track and emphatically not cover. Folding it into `pending` would
let an unbound quote be counted as a policy — and a quote row with an effective date in it
reads, at a glance, as cover that exists. Quoted rows therefore carry no dates.

## D009 · The renewal window includes dates already past

A term that ended last month on a contract still marked active is the most urgent row in the
book. A window that only looks forward is exactly how it stays invisible; `ops renewals`
prints it first and labels it `OVERDUE`.

## D010 · No `bridge.py`

`.dk/packs/board` and `.dk/packs/pitch` each have one because they read two ledgers with a precedence
order. This pack emits one feed and reads one feed, so `facts.ledger()` is four lines over
`dk_runtime.facts.load`. When ops figures are read alongside cf's or board's, that
chain belongs in the report that needs it, built from `Ledgers(...)` — a per-pack copy of the
chaining logic is the thing `dk_runtime` was extracted to stop.

## D011 · `config.settings()`, not `config.config()`

`facts.py` and `__main__.py` import the config MODULE rather than names out of it, so a test
can redirect `ledgers_dir()` and `facts_path()` in one place. That makes the YAML accessor a
`config.config()` call site, which reads like a typo, so the function is renamed. The module
keeps the name the other six packs share.

## D012 · The comment marker is `#` followed by a space, not `#`

`#` is ambiguous in a CSV: it opens every comment in these ledgers and it also opens a vendor
called `#1 Supplier Ltd`, which `csv.DictWriter` and Excel write bare because the cell needs no
quoting. Asking the raw line whether it starts with `#` therefore deleted that vendor from the
register in silence — the subtraction the reader exists to refuse, performed by the reader —
and the only test on it used the quoted form, which no writer emits.

So a line is a comment when `#` is followed by whitespace, or ends the line, or when the `#`
line parses to a single field. Every comment in the committed ledgers is one of those (prose
after a space, commas and all) and every data row carries the full column count. The residue
resolves loudly rather than quietly: `#TODO chase Acme, Beta` is read as a record and fails as
a short row naming the line, while a vendor whose name genuinely begins `# ` has to be quoted.
A comment can be reported as a bad row; a row can no longer vanish as a comment.

## D013 · No `outputs:` block and no `env()` — this pack writes one file

Both were carried over from the packs this one mirrors and neither had a caller.
`config.env()` cannot get one: the inputs are committed CSVs and there are no secrets, which
is the provenance story the whole pack rests on. `config.outputs_dir()` resolved
`outputs.practices.ops`, a path that has never existed, and created it on demand — the exact
behaviour `ledgers_dir()` refuses eight lines above, for the reason that silently making an
empty directory turns "not set up" into "set up and empty". The pack publishes `facts.json`
and prints to the terminal; `facts_path()` resolves the one output there is. Both accessors and
the config keys behind them are deleted rather than kept for parity, because an accessor with
no caller is a claim about what the pack does, and both were making a false one. The block
comes back in the commit that adds the first report, not before.
