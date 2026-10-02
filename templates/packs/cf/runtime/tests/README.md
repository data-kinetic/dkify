# cf — test suite

What ships here is the part of the deployment's suite that this runtime can actually run:
categorization precedence, the config blocks every module reads, a smoke run of every
offline command, and the no-silent-success gate over the package's error handlers.

The deployment this pack was ported out of has **42 test modules** for `cf` against this
runtime's 18 modules and its 49. Most of the rest do not fail here — they do not *collect*
here, because their subject is not in this pack. Four were ported, thirty-eight were not,
and this file is the record of which and why. Porting a runtime module to make a suite green
was explicitly out of scope: the pack that moves money is not a good place to acquire
thirty-one modules nobody reviewed.

## What is covered

| File | Holds in place |
|---|---|
| `test_categorize.py` | Rules beat Plaid's category, Plaid beats the fallback; transfers are excluded in both directions; the rules file resolves on either pack layout |
| `test_commands_run.py` | Every command that does not need the network runs end to end against a seeded store, with every output directory redirected into `tmp_path` |
| `test_config.py` | The blocks other code indexes are present; every practice the code writes to is configured; every budgeted category is reachable from categorization |
| `test_no_silent_success.py` | No error handler returns a value a caller cannot tell from success |

`conftest.py` gives every test a temporary SQLite store and a temporary token store. Nothing
in this suite reads the pack's real `data/` or `secrets/`.

Two habits worth keeping when you add to it.

**Nothing counts directory levels.** A pack resolves from `.dk/packs/cf/` or `.dk-cf/`, so
the repo root is found by walking up for `.dk/config.yaml`, the pack root comes from
`cf._ctx.cf_root()` (which wraps `dk_runtime.config.find_pack_root`, and knows both layouts),
and the package under test is located from its own `__file__`. The deployment hard-coded one
layout in several places and every path built on it landed inside the tree it was meant to be
above the day the pack moved.

**A check that cannot fail is worse than no check.** Two tests here exist only to keep another
one honest: `test_there_is_something_to_run` (an empty parametrize list is a green suite) and
`test_the_scanner_recognises_the_shapes_it_claims_to` (a scanner that sees nothing looks
exactly like a clean package). The smoke fixture seeds rows for the same reason — with an
empty store the loop bodies never execute, and the deployment has a recorded case of a smoke
test passing against the very import bug it was written to catch.

## Not ported — the subject is not in this pack

Thirty-two modules test code this runtime does not have. They are worth having; they are not
worth thirty-one runtime modules arriving unreviewed to host them. Written down so that
whoever ports one of those modules knows a suite is already waiting for it.

| Missing module | Suites waiting on it |
|---|---|
| the QuickBooks connector family (`qbo_client`, `qbo_sync`, `qbo_tokens`, `qbo_apply`, `qbo_memory`, `qbo_validate`) | `test_qbo_client`, `test_qbo_sync_flags`, `test_qbo_token_race`, `test_qbo_apply_guard`, `test_qbo_memory`, `test_qbo_validate`, `test_cash_match`, `test_pnl` |
| `books` (the ledger roll-forward) | `test_falsifiability`, `test_internal_transfers`, `test_pnl` |
| `revenue`, `invoices`, `parties`, `match`, `apmatch` (the AR side) | `test_revenue`, `test_register_migration`, `test_csv_comments`, `test_parties`, `test_match`, `test_apmatch` |
| `accounts_registry`, `exclusions`, `interco`, `attribution` | `test_accounts_registry`, `test_exclusions`, `test_interco`, `test_payee_attribution`, `test_internal_transfers` |
| `freshness`, `audit`, `fullaudit`, `verify`, `anomaly` | `test_freshness`, `test_zval`, `test_file_inputs`, `test_verify` |
| `db` + `publish` (the published dashboard tables) | `test_publish`, `test_publish_provenance`, `test_store_migrations` |
| the HubSpot sync (`hs_schema`, `hs_sync`, `hs_status`) | `test_hs_schema`, `test_hs_sweep`, `test_hs_transport` |
| `constants` (the shared-tuning loader) | `test_constants` |
| `scripts/bash/qbo-mcp-launch.sh` | `test_write_gating` |

`test_write_gating` deserves a name of its own. It runs the real launcher script and proves
no single mistyped environment variable can enable a write to a production general ledger —
the original defect assigned an ALLOW flag straight into a DISABLE flag, so the value a
careful person sets *to block writes* turned them on. If a QuickBooks write path is ever
added to this pack, port that file with it, on the same day.

## Not ported — the fix is not in this runtime

Five modules are regressions for defects this runtime still has. They collect, they run, and
they fail — correctly. They are listed rather than shipped because a suite that ships red is
a suite somebody deletes, and because each one is a to-do with a test already written for it.

* **`test_close_tie.py`** — `close.compute` derives `opening` as `closing - net`, so the
  tie-out it reports is `abs(x - x) < 0.01`: a ✓ printed unconditionally, in the one artifact
  whose entire purpose is the tie. The deployment replaced it with a check that can fail — a
  depository account rolling below zero when the month is rolled back, which means missing
  history — and returns `negative_accounts` alongside it. Until that lands here, `/cf-close`
  prints a tick it has not earned.
* **`test_falsifiability.py`** — the machine that finds checks like the one above, by
  perturbing inputs and flagging any `tie_*` / `*_ok` verdict that never changes. It needs
  `books`, and it would fail on `close.tie_out` the moment it had it. Both are the point.
* **`test_reconcile_status.py`** — a human's `status: not_received` must outrank the
  matcher's inference. Here, passes 2 and 3 can still claim such a tranche on a
  name-with-a-different-amount or a bare amount-and-date coincidence, and the report then
  states both that the money arrived and that it did not.
* **`test_report_windows.py`** — `runway.compute` builds its trailing window from the last
  transaction date, so the current, partial month is averaged in as though it were a whole
  one. A few days of spend drags the mean down and inflates runway. The deployment added
  `_last_complete_month_end`; this runtime has no equivalent. The same file also covers a
  `spend` that excludes transfers and reports what it excluded, which this `spend` does not.
* **`test_sync.py`** / **`test_sync_result.py`** — `sync` advances the Plaid cursor to
  whatever `next_cursor` came back, including an empty one, which restarts the item and
  re-fetches its entire history as "new". The shared `SyncResult` contract that makes an
  unreadable page different from an empty one already exists in the vendored base
  (`dk_runtime.connectors`); this connector does not use it yet.

## Not ported — an audit of one company's books

* **`test_report_links.py`** — asserted that a particular repo's generated audit report still
  linked to that repo's open-items register. A real invariant, and a good one; it is about a
  set of books rather than about this engine, and both files it names are that project's.

Write your own version against your own reports. Everything it needs is here: `report.render`
does the substitution, and `cf_root()/templates/` is where the templates live.

## Scrubbed on the way in

This pack was ported out of a real company's finance harness, so the fixtures came carrying
real records. Removed rather than adapted: a block of live bank memo strings in `conftest.py`
(vendor names, an investor's wire descriptor, an internal-transfer memo naming the company),
the categorization table's real vendor-to-category cases, and the ledger figures the smoke
fixture used. What replaced them are neutral descriptors in the same *shape* — all-caps,
vendor code, trailing reference — because shape is the only thing the substring matcher cares
about, and round numbers, because the assertions derive from them.

`tests/test_pack_templates_are_clean.py` in the generator is the gate that keeps it that way.
