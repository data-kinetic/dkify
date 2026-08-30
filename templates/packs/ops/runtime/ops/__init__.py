"""ops — the corporate-records runtime: legal entities, insurance, vendors, HR.

The pack aggregates hand-curated CSV ledgers under `.dk/packs/ops/ledgers/` into `.dk/packs/ops/facts.json`
on the envelope every other pack emits, and reads that ledger back through
`dk_runtime.facts` like any other feed. There is no connector and no API: a legal or
insurance record's only honest provenance is that somebody wrote it down and committed it, so
the ledgers are the input and the runtime never invents a row.

Board governance is `.dk/packs/board`; equity is `.dk/packs/cap`; money is `.dk/packs/cf`. See `config.yaml`
`scope` for the boundary, which is the reason this pack is separate at all.
"""
