# gtm — test suite

What ships here is the **ledger's** suite: that `gtm validate` emits both renderings of the
canonical figures, that a section it cannot derive is omitted rather than published empty, that a
confidence tag describes the basis the figure actually rests on, and — the one worth having above
the rest — that an input the config DECLARES stops the run when it is absent instead of quietly
moving five published numbers.

## What the port brought with it

`test_facts_ledger.py` and `test_required_inputs.py` were written against a `validate.py` this
template did not have. The template's copy was a snapshot taken before the JSON emitter, the
declared-input refusal and the tag corrections landed: no `write_facts_json`, no `MissingInput`,
no `canonical_series` / `canonical_tables`, `win_rate` still tagged `CONFIRMED` against a runtime
path it has never travelled, and an absent declared input still a WARN.

So `validate.py` was brought forward with the suite rather than the suite being cut down to fit
it. That is not "changing the runtime to satisfy a test": every other module in this runtime is
byte-identical to the deployment's apart from path strings, and shipping the one stale module
would have meant shipping the incidents these tests exist to pin, with the tests deleted so
nobody could see them. `__main__.py`'s `cmd_validate` gained the one line that calls the JSON
emitter, for the same reason — an emitter no command runs is an emitter that does not exist.

## Suites from the deployment that are deliberately **not** here

* `test_facts_ledger.py::test_every_figure_cf_fullaudit_reads_is_produced` — asserted that every
  figure key one specific audit module looks up is produced by this ledger, by reading the keys
  out of `cf/runtime/cf/fullaudit.py`. That module is not in this template's `cf` pack; a test
  that reads an absent file and finds an empty key set passes for the wrong reason, which is
  worse than not having it. Write your own against whatever consumes your feed — the shape is
  the surviving `test_every_section_the_pitch_builders_read_is_produced`, which reads the
  consumer's source rather than restating its list.
* Anything touching `ci_enhanced.py` — the deployment's `gtm` had a module that read the `ci`
  pack's on-disk analysis artifacts. Neither the module nor the artifacts are in this template,
  and coupling gtm's suite to another pack's generated data would make it pass or fail on which
  commands somebody last ran.

## Two things about running it

**It runs against your project's real `config.yaml` and your real model.** Only the *writes* are
diverted, by the `sandboxed` fixture, into a temp directory — `FACTS.md` and `facts.json` are
committed files and a suite that regenerates them from fixture data is a suite that edits your
ledger. If you change the shape of your config (drop the `market:` block, remove
`use_of_funds.hires`), the sections those blocks feed stop being derived and
`test_each_table_section_is_omitted_when_its_producer_yields_nothing` will tell you so in its
premise assertion rather than somewhere confusing.

**The cross-pack tests skip when `pitch` is not installed.** They resolve the pitch pack through
`dk_runtime.config.find_pack_root`, which handles both the nested (`.dk/packs/<slug>/`) and the
sibling (`.dk-<slug>/`) layout — not by joining a hardcoded `.dk/packs/pitch` onto the repo root,
which reads nothing at all in the other layout and reports it as agreement.
