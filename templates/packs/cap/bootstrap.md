# .dk/packs/cap — bootstrap

A cap-table engine and a scenario store. Read this once before running anything.

## What it is

Dependency-free arithmetic over JSON scenarios: SAFE and note conversion (pre/post-money, cap
and discount), the option-pool shuffle, priced-round pricing, secondary transfers, and the
ownership and dilution tables that fall out. No network, no database.

## Getting started

```bash
/cap-setup                 # build the runtime, fill in config.yaml
/cap-scenarios             # what is modelled
/cap-run baseline          # build one and see the table
/cap-reconcile             # check it against the paperwork
```

`scenarios/baseline.json` ships as a worked example — a founder, a pool and two SAFEs, with
round numbers so the arithmetic is checkable by hand. It is nobody's cap table. Replace it.

## What you must fill in

`config.yaml` → `system_of_record.name`, and `reconciles_against.expected_safe_total` /
`expected_safe_instruments`. Those last two come from your executed documents, typed in. Until
they are set, `/cap-reconcile` refuses — see principle 4.

## Where things live

```
scenarios/          one JSON per modelled state; `canonical` is the one others quote
ledgers/evidence.csv  a sha256 per executed document
data/               the executed originals themselves — GITIGNORED
runtime/cap/        the engine
```
