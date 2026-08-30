# pitch — test suite

What ships here is the **bridge's** suite. `bridge.py` is the only read of upstream truth in this
pack — no builder recomputes a figure — so everything the deck claims passes through it, and every
case in `test_bridge.py` is about one rule: a fact this feed does not carry must be impossible to
render as a blank. A stamp the guard cannot parse warns instead of going quiet; a section the feed
omits raises instead of answering `[]`; a section the upstream model legitimately does not carry
says so, rather than sending the reader to the command that produced the very feed they are
holding.

## `config.py` vs `_ctx.py`

The deployment this was ported from has `pitch/config.py`; the template has `pitch/_ctx.py`. They
are the same concern, and **`_ctx.py` is the template's name** — the tests were adapted to it, not
the other way round.

It is not a coin flip. `_ctx.py` is a nine-function shim over `dk_runtime.PackContext`, which owns
the path and config plumbing every pack needs; the deployment's `config.py` is the hand-rolled
version that predates the shared base. `gtm` in this template uses `_ctx.py` too — and so does the
deployment's own `gtm`, which imports `from ._ctx import config, repo_root, ctx`. So the template
is on the newer name in both packs, the older name survives in one deployment pack only, and
`_ctx.py`'s own docstring says out loud "do not reintroduce a local config.py; import from here".
Renaming the template's module to match a test fixture would have been reverting a refactor to
make a string match.

Two consequences for anyone reading the tests: fixtures monkeypatch `pitch._ctx.resolve` (and the
`resolve` name `bridge` already bound from it — patching only the module leaves the bound name
pointing at your real feed), and there is no `.dk/shared` on the path. The template's packs get
`dk_runtime` from `.dk/runtime-base`, put there by `setup-runtime.sh`.

## What the port brought with it

`test_bridge.py` was written against a `bridge.py` this template did not have. The template's copy
was the pre-fix snapshot — the staleness guard swallowing its own `ValueError`, `series()`
answering `[]` and `tbl()` answering `None`, no `missing_sections()`, no REQUIRED/CONDITIONAL
split. Every defect the suite pins was present and shipping.

So `bridge.py` was brought forward with the suite, rebound from `dk_shared.facts_ledger` onto
`dk_runtime.facts` (the READER for `facts.json` — not `dk_runtime.verify.facts_ledger_md`, which
is the writer for the human `FACTS.md`). Cutting the suite down to what the stale module passes
would have left about four cases and shipped the rest of the defects with no test to name them.

One consequence, and it is the deployment's too: `deck.py` and `docs.py` still write
`b.tbl(...) or []` at a dozen places, and the `or` is now dead code because the raise happens
first. A builder whose section is absent refuses to render rather than rendering a hole, which is
the intended behaviour; converting those call sites to `has_table()` guards so the deck *degrades*
is a separate change in files this port did not own.

## Suites from the deployment that are deliberately **not** here

* `test_the_live_gtm_ledger_satisfies_the_bridge` and
  `test_the_live_gtm_ledger_carries_every_section_the_builders_render` — integration cases against
  one company's committed `facts.json`: that it is fresh, that it names an entity, that its ARR
  ramp has more than one point. Those are an audit of a particular set of books, and a fresh
  project has no such file. Worth having against your own feed once you have one — the shape is
  `bridge.missing_sections() == []` plus a check that the ramp is a curve rather than a point.
* `test_the_shipped_cli_runs_end_to_end` — ran `python -m pitch facts` as a subprocess against the
  repo's real ledger. Same reason, plus it needs the pack's optional PPTX dependency installed to
  import at all.
* `test_the_bridge_puts_shared_on_the_path_itself` — asserted that `bridge.py` bootstraps
  `.dk/shared` onto `sys.path` for itself. That tree does not exist in a project scaffolded from
  this template, and the bootstrap it guards is not in the template's bridge: `dk_runtime` comes
  from `.dk/runtime-base` via the shared venv. A test asserting a path is present would pass by
  accident or fail for a reason that is not a defect.
